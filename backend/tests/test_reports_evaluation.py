from app.services.report_service import verify_report_factuality
from tests.conftest import register_and_login


def test_report_generation_factuality_and_download(client):
    auth = register_and_login(client, email="rep_user@example.com")
    rows = ["order_date,region,units,revenue"]
    for i in range(30):
        reg = "North" if i % 2 == 0 else "South"
        units = 10 + (i % 10)
        rev = units * 25 + (50 if reg == "South" else 0)
        rows.append(f"2025-{(i % 12) + 1:02d}-{(i % 28) + 1:02d},{reg},{units},{rev}")
    csv_bytes = ("\n".join(rows) + "\n").encode("utf-8")

    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("biz.csv", csv_bytes, "text/csv")},
    )
    ds_id = up.json()["id"]

    # Train ML model so report includes real leaderboard & feature importance
    ml_resp = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "task_type": "regression", "target_column": "revenue"},
    )
    assert ml_resp.status_code == 200

    # Generate markdown report
    rep_resp = client.post(
        "/api/v1/reports/generate",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "format": "markdown"},
    )
    assert rep_resp.status_code == 201, rep_resp.text
    rep = rep_resp.json()
    assert rep["factuality_passed"] is True
    assert rep["factuality_report_json"]["total_checked"] >= 5

    # Download report content and verify required sections & unavailable forecast note
    dl = client.get(
        f"/api/v1/reports/{rep['id']}/download",
        headers=auth["headers"],
    )
    assert dl.status_code == 200
    text = dl.text
    assert "## 1. Executive Summary" in text
    assert "## 6. Machine-Learning Model Comparison" in text
    assert "## 8. Forecast Results" in text
    assert "Unavailable" in text  # No forecast run yet -> honestly states unavailable
    assert "## 11. Limitations & Assumptions" in text


def test_factuality_checker_catches_fabricated_numbers():
    fake_report = "Dataset has 999 rows and Quality Score: 100."
    check = verify_report_factuality(
        fake_report, {"row_count": 30, "quality_score": 82.5}
    )
    assert check["passed"] is False
    assert check["matched_count"] == 0


def test_sanitize_json_value_handles_nested_numpy_and_non_finite():
    import json
    import numpy as np
    from app.core.json_utils import sanitize_json_value

    raw = {
        "a": np.float64("nan"),
        "b": float("inf"),
        "c": float("-inf"),
        "nested": [{"arr": np.array([1.5, np.nan, 3.0]), "flag": np.bool_(True), "cnt": np.int64(7)}],
    }
    clean = sanitize_json_value(raw)
    assert clean == {
        "a": None,
        "b": None,
        "c": None,
        "nested": [{"arr": [1.5, None, 3.0], "flag": True, "cnt": 7}],
    }
    # Must serialize with strict JSON allow_nan=False (PostgreSQL JSONB compatible)
    json.dumps(clean, allow_nan=False)


def test_evaluation_benchmark_and_cross_user_report_isolation(client):
    alice = register_and_login(client, email="ev_alice@example.com")
    bob = register_and_login(client, email="ev_bob@example.com")

    # Run 12-case labelled NL benchmark with 5 evaluation dimensions
    bench = client.post("/api/v1/evaluations/run", headers=alice["headers"])
    assert bench.status_code == 201, bench.text
    b_data = bench.json()
    assert b_data["total_cases"] == 12
    assert b_data["passed_cases"] == 12
    assert b_data["accuracy_pct"] == 100.0

    # Dashboard aggregation includes all 5 dimension scores
    dash = client.get("/api/v1/evaluations/results", headers=alice["headers"])
    assert dash.status_code == 200
    summary = dash.json()["summary"]
    assert summary["interpretation_accuracy_pct"] == 100.0
    assert summary["calculation_accuracy_pct"] == 100.0
    assert summary["displayed_numerical_accuracy_pct"] == 100.0
    assert summary["explanation_factuality_pct"] == 100.0
    assert summary["security_pass_rate_pct"] == 100.0
    assert len(dash.json()["benchmark_runs"]) == 1

    # Cross-user report download isolation
    up = client.post(
        "/api/v1/datasets/upload",
        headers=alice["headers"],
        files={"file": ("a.csv", b"x,y\n1,2\n3,4\n", "text/csv")},
    )
    rep = client.post(
        "/api/v1/reports/generate",
        headers=alice["headers"],
        json={"dataset_id": up.json()["id"], "format": "json"},
    ).json()

    assert (
        client.get(
            f"/api/v1/reports/{rep['id']}/download", headers=bob["headers"]
        ).status_code
        == 404
    )


def test_pdf_report_generation_and_plain_english_output(client):
    from tests.conftest import register_and_login

    auth = register_and_login(client, email="pdf_rep@example.com")
    rows = ["units,spend,revenue"]
    for i in range(60):
        units = 10 + i
        spend = 20 + i * 2
        revenue = units * 5 + spend * 2 + (i % 3)
        rows.append(f"{units},{spend},{revenue}")
    csv_bytes = ("\n".join(rows) + "\n").encode("utf-8")

    up_resp = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("pdf_sales.csv", csv_bytes, "text/csv")},
        data={"name": "pdf_sales"},
    )
    assert up_resp.status_code == 201, up_resp.text
    dataset_id = up_resp.json()["id"]

    ml_resp = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={
            "dataset_id": dataset_id,
            "task_type": "regression",
            "target_column": "revenue",
            "selection_metric": "r2",
            "random_seed": 42,
        },
    )
    assert ml_resp.status_code == 200, ml_resp.text

    md_resp = client.post(
        "/api/v1/reports/generate",
        headers=auth["headers"],
        json={"dataset_id": dataset_id, "format": "markdown"},
    )
    assert md_resp.status_code == 201, md_resp.text
    md_id = md_resp.json()["id"]
    md_dl = client.get(f"/api/v1/reports/{md_id}/download", headers=auth["headers"])
    assert md_dl.status_code == 200
    assert "## 1. Executive Summary" in md_dl.text
    assert "## 3. Data Quality & How Much You Can Improve This File" in md_dl.text
    assert "## 4. Complete Data Summary (All 3 Columns)" in md_dl.text
    assert "{'r2':" not in md_dl.text
    assert "test={" not in md_dl.text

    pdf_resp = client.post(
        "/api/v1/reports/generate",
        headers=auth["headers"],
        json={"dataset_id": dataset_id, "format": "pdf"},
    )
    assert pdf_resp.status_code == 201, pdf_resp.text
    pdf_body = pdf_resp.json()
    assert pdf_body["format"] == "pdf"
    assert pdf_body["factuality_passed"] is True

    pdf_dl = client.get(
        f"/api/v1/reports/{pdf_body['id']}/download",
        headers=auth["headers"],
    )
    assert pdf_dl.status_code == 200
    assert pdf_dl.headers["content-type"].startswith("application/pdf")
    assert ".pdf" in pdf_dl.headers.get("content-disposition", "")
    assert pdf_dl.content.startswith(b"%PDF-1.4")
    assert pdf_dl.content.endswith(b"%%EOF\n")
    assert b"Executive Summary" in pdf_dl.content
    assert b"How Much You Can Improve This File" in pdf_dl.content

    # Wide dataset with quality issues: verify ALL columns (>15) and exact point recovery appear in PDF
    wide_headers = [f"metric_{idx}" for idx in range(18)]
    wide_rows = [",".join(wide_headers)]
    for i in range(20):
        vals = [str(i + idx) for idx in range(18)]
        wide_rows.append(",".join(vals))
    wide_rows.append(wide_rows[1])  # add duplicate row so quality < 100
    wide_up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("wide.csv", ("\n".join(wide_rows) + "\n").encode("utf-8"), "text/csv")},
        data={"name": "wide_sales"},
    )
    assert wide_up.status_code == 201
    wide_pdf = client.post(
        "/api/v1/reports/generate",
        headers=auth["headers"],
        json={"dataset_id": wide_up.json()["id"], "format": "pdf"},
    )
    assert wide_pdf.status_code == 201
    assert wide_pdf.json()["factuality_passed"] is True
    wide_dl = client.get(
        f"/api/v1/reports/{wide_pdf.json()['id']}/download",
        headers=auth["headers"],
    )
    assert wide_dl.status_code == 200
    assert b"metric_17" in wide_dl.content
    assert b"How Much Can Be Improved:" in wide_dl.content
    assert b"Up to +" in wide_dl.content



def test_report_factuality_numeric_boundary_and_ml_feature_types(client):
    from app.services.report_service import verify_report_factuality

    # Substring "10" inside "100" must NOT pass numeric boundary verification
    bad_fact = verify_report_factuality(
        "Dataset summary shows 100 total records.",
        {"row_count": 10},
    )
    assert bad_fact["passed"] is False
    assert bad_fact["checks"][0]["matched"] is False

    good_fact = verify_report_factuality(
        "Dataset summary shows 10 total records.",
        {"row_count": 10},
    )
    assert good_fact["passed"] is True

    # ML ModelRun stores feature_types inside split_config_json
    auth = register_and_login(client, email="ml_ft@example.com")
    rows = ["prod_code,qty,sales"] + [
        f"{'00' + str((i % 3) + 1)},{i + 1},{(i + 1) * 10 + (i % 3) * 5}"
        for i in range(25)
    ]
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("ft.csv", ("\n".join(rows) + "\n").encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    train = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={
            "dataset_id": ds_id,
            "task_type": "regression",
            "target_column": "sales",
            "feature_columns": ["prod_code", "qty"],
        },
    )
    assert train.status_code == 200, train.text
    ft = train.json().get("split_config_json", {}).get("feature_types", {})
    assert ft.get("qty") == "numeric"
    assert "prod_code" in ft
