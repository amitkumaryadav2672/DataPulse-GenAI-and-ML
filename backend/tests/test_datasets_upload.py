import io
import openpyxl

from app.core.config import get_settings
from tests.conftest import register_and_login


def _make_xlsx_bytes(rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_valid_csv_upload_list_detail_and_delete(client):
    auth = register_and_login(client, email="csv@example.com")
    csv_bytes = (
        b"order_id,region,revenue,order_date\n"
        b"1,North,120.50,2026-01-01\n"
        b"2,South,250.00,2026-01-02\n"
        b"3,North,,2026-01-03\n"
    )

    upload_resp = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("sales.csv", csv_bytes, "text/csv")},
        data={"name": "Q1 Sales"},
    )
    assert upload_resp.status_code == 201, upload_resp.text
    ds = upload_resp.json()
    assert ds["name"] == "Q1 Sales"
    assert ds["file_format"] == "csv"
    assert ds["row_count"] == 3
    assert ds["column_count"] == 4

    # List datasets
    list_resp = client.get("/api/v1/datasets", headers=auth["headers"])
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Detail + preview
    detail_resp = client.get(f"/api/v1/datasets/{ds['id']}", headers=auth["headers"])
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["columns"]) == 4
    col_types = {c["column_name"]: c["inferred_type"] for c in detail["columns"]}
    assert col_types["revenue"] == "numeric"
    assert col_types["region"] == "categorical"
    assert col_types["order_date"] == "datetime"
    assert len(detail["preview_rows"]) == 3

    # Delete
    del_resp = client.delete(f"/api/v1/datasets/{ds['id']}", headers=auth["headers"])
    assert del_resp.status_code == 200
    assert (
        client.get(f"/api/v1/datasets/{ds['id']}", headers=auth["headers"]).status_code
        == 404
    )


def test_valid_excel_upload(client):
    auth = register_and_login(client, email="xlsx@example.com")
    xlsx_bytes = _make_xlsx_bytes(
        [
            ["product", "units", "price"],
            ["Widget A", 10, 19.99],
            ["Widget B", 5, 49.50],
        ]
    )

    resp = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={
            "file": (
                "products.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["file_format"] == "xlsx"
    assert body["row_count"] == 2
    assert body["column_count"] == 3


def test_upload_validation_rejects_bad_files(client, monkeypatch):
    auth = register_and_login(client, email="badfiles@example.com")

    # 1. Unsupported extension
    r1 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("notes.txt", b"a,b\n1,2\n", "text/plain")},
    )
    assert r1.status_code == 400

    # 2. Empty file (0 bytes)
    r2 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert r2.status_code == 400

    # 3. Binary file disguised as .csv
    r3 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("fake.csv", b"\x00\x01\x02\x03binary", "text/csv")},
    )
    assert r3.status_code == 400

    # 4. Fake .xlsx
    r4 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("fake.xlsx", b"not a zip archive", "application/octet-stream")},
    )
    assert r4.status_code == 400

    # 5. Headers only (0 rows)
    r5 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("headers_only.csv", b"col1,col2\n", "text/csv")},
    )
    assert r5.status_code == 400

    # 6. Duplicate column names
    r6 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("dup_cols.csv", b"sales,sales\n10,20\n", "text/csv")},
    )
    assert r6.status_code == 400

    # 7. Missing column name
    r7 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("missing_col.csv", b"region,,sales\nNorth,x,10\n", "text/csv")},
    )
    assert r7.status_code == 400

    # 8. Excessively large dataset row limit
    monkeypatch.setenv("MAX_ROWS", "2")
    get_settings.cache_clear()
    r8 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("too_many.csv", b"a,b\n1,2\n3,4\n5,6\n", "text/csv")},
    )
    assert r8.status_code == 400

    # 9. Invalid byte encoding (unmappable cp1252/utf-8 bytes)
    monkeypatch.delenv("MAX_ROWS", raising=False)
    get_settings.cache_clear()
    r9 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("bad_enc.csv", b"a,b\n\x81,\x8d\n", "text/csv")},
    )
    assert r9.status_code == 400

    # 10. File size exceeds limit
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "0")
    get_settings.cache_clear()
    r10 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("over_limit.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert r10.status_code == 400


def test_cross_user_dataset_isolation(client):
    alice = register_and_login(client, email="alice1@example.com")
    bob = register_and_login(client, email="bob1@example.com")

    up = client.post(
        "/api/v1/datasets/upload",
        headers=alice["headers"],
        files={"file": ("alice.csv", b"x,y\n1,2\n3,4\n", "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    # Bob cannot see Alice's dataset in list, detail, or delete
    bob_list = client.get("/api/v1/datasets", headers=bob["headers"])
    assert bob_list.status_code == 200
    assert bob_list.json()["total"] == 0

    assert (
        client.get(f"/api/v1/datasets/{ds_id}", headers=bob["headers"]).status_code == 404
    )
    assert (
        client.delete(f"/api/v1/datasets/{ds_id}", headers=bob["headers"]).status_code
        == 404
    )


def test_csv_formula_sanitization_and_active_version_detail(client):
    import pandas as pd
    from app.services.dataset_service import sanitize_dataframe_for_csv_export

    df = pd.DataFrame({"note": ["=SUM(A1:A2)", "+100", "-cmd", "@at", "safe"], "val": [1, 2, 3, 4, 5]})
    sanitized = sanitize_dataframe_for_csv_export(df)
    assert sanitized["note"].tolist() == ["'=SUM(A1:A2)", "'+100", "'-cmd", "'@at", "safe"]

    # Active cleaned version preview returned by GET /datasets/{id}
    auth = register_and_login(client, email="verdetail@example.com")
    csv_bytes = b"region,const_col,sales\nNorth,X,10\nNorth,X,10\nSouth,X,20\n"
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("ver.csv", csv_bytes, "text/csv")},
    )
    ds_id = up.json()["id"]

    apply_resp = client.post(
        f"/api/v1/datasets/{ds_id}/clean/apply",
        headers=auth["headers"],
        json={"operations": [{"operation": "drop_duplicates"}, {"operation": "drop_constant_columns"}]},
    )
    assert apply_resp.status_code == 200

    detail = client.get(f"/api/v1/datasets/{ds_id}", headers=auth["headers"]).json()
    assert detail["row_count"] == 2
    assert detail["column_count"] == 2
    assert len(detail["preview_rows"]) == 2
    assert "const_col" not in detail["preview_rows"][0]


def test_upload_rate_limiting_per_user(client, monkeypatch):
    from app.core.config import get_settings
    from app.core.rate_limit import rate_limiter

    monkeypatch.setenv("UPLOAD_RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()
    rate_limiter.reset()

    alice = register_and_login(client, email="rl_alice@example.com")
    bob = register_and_login(client, email="rl_bob@example.com")

    for i in range(2):
        r = client.post(
            "/api/v1/datasets/upload",
            headers=alice["headers"],
            files={"file": (f"a{i}.csv", b"a,b\n1,2\n", "text/csv")},
        )
        assert r.status_code == 201

    # Alice's 3rd upload in same window is rate-limited
    r_blocked = client.post(
        "/api/v1/datasets/upload",
        headers=alice["headers"],
        files={"file": ("a3.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert r_blocked.status_code == 429

    # Bob is unaffected because rate limit is scoped per user_id
    r_bob = client.post(
        "/api/v1/datasets/upload",
        headers=bob["headers"],
        files={"file": ("b1.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert r_bob.status_code == 201



def test_download_dataset_csv_sanitized(client):
    alice = register_and_login(client, email="dl_alice@example.com")
    bob = register_and_login(client, email="dl_bob@example.com")

    csv_bytes = b"label,amount\n=1+1,10\n+CMD,20\n@SUM,30\nnormal,40\n"
    up = client.post(
        "/api/v1/datasets/upload",
        headers=alice["headers"],
        files={"file": ("formula.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    dl = client.get(f"/api/v1/datasets/{ds_id}/download", headers=alice["headers"])
    assert dl.status_code == 200
    assert "text/csv" in dl.headers.get("content-type", "")
    assert b"'=1+1" in dl.content
    assert b"'+CMD" in dl.content
    assert b"'@SUM" in dl.content

    assert (
        client.get(f"/api/v1/datasets/{ds_id}/download", headers=bob["headers"]).status_code
        == 404
    )


def test_xlsx_creates_fast_csv_cache_and_cleans_up_on_delete(client):
    from app.services.storage_service import StorageService

    auth = register_and_login(client, email="xlsx_cache@example.com")
    rows = [["item", "qty", "price"]] + [[f"Item {i}", i, i * 1.5] for i in range(1, 26)]
    xlsx_bytes = _make_xlsx_bytes(rows)

    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={
            "file": (
                "big.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    storage = StorageService()
    stored_files = [p.name for p in storage.base_dir.rglob("*") if p.is_file()]
    assert any(name.endswith(".xlsx") for name in stored_files)
    assert any(name.endswith(".xlsx.fast.csv") for name in stored_files)

    # Preview returns 10 rows quickly from cache
    detail = client.get(f"/api/v1/datasets/{ds_id}", headers=auth["headers"])
    assert detail.status_code == 200
    assert len(detail.json()["preview_rows"]) == 10

    # Fallback streaming head reader when fast cache is missing
    for p in storage.base_dir.rglob("*.fast.csv"):
        p.unlink()
    detail_fallback = client.get(f"/api/v1/datasets/{ds_id}", headers=auth["headers"])
    assert detail_fallback.status_code == 200
    assert len(detail_fallback.json()["preview_rows"]) == 10
    assert detail_fallback.json()["preview_rows"][0]["item"] == "Item 1"

    # Deleting dataset removes both .xlsx and any .fast.csv cache
    assert client.delete(f"/api/v1/datasets/{ds_id}", headers=auth["headers"]).status_code == 200
    remaining = [p for p in storage.base_dir.rglob("*") if p.is_file()]
    assert remaining == []


def test_missing_storage_file_returns_clear_404_on_profile(client):
    from app.services.storage_service import StorageService

    auth = register_and_login(client, email="missing_disk@example.com")
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("gone.csv", b"a,b\n1,2\n3,4\n", "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    # Simulate ephemeral container disk reset wiping stored files while DB metadata remains
    storage = StorageService()
    for p in storage.base_dir.rglob("*"):
        if p.is_file():
            p.unlink()

    prof = client.get(f"/api/v1/datasets/{ds_id}/profile", headers=auth["headers"])
    assert prof.status_code == 404
    assert "re-upload" in prof.json()["detail"].lower()
