import os
import uuid
import pytest

from app.services.storage_service import StorageService
from tests.conftest import register_and_login


def test_storage_atomic_write_cleanup_on_failure_and_path_traversal(tmp_path, monkeypatch):
    storage = StorageService(base_dir=tmp_path)
    uid = uuid.uuid4()

    # 1. Path traversal blocked
    with pytest.raises(ValueError):
        storage._resolve_key("../../etc/passwd")

    # 2. Failed write cleans up temporary file cleanly
    def _fail_replace(src, dst):
        raise OSError("Simulated disk failure during replace")

    monkeypatch.setattr(os, "replace", _fail_replace)
    with pytest.raises(OSError):
        storage.save_bytes(uid, "csv", b"a,b\n1,2\n")

    user_dir = tmp_path / str(uid) / "datasets"
    leftover = list(user_dir.glob("*")) if user_dir.exists() else []
    assert leftover == []


def test_dataset_deletion_removes_uploaded_cleaned_artifacts_and_reports(client, tmp_path):
    auth = register_and_login(client, email="stor_del@example.com")
    rows = ["region,const_col,units,revenue"]
    for i in range(25):
        rows.append(f"North,SAME,{10 + i},{100 + i * 10}")
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("store.csv", ("\n".join(rows) + "\n").encode("utf-8"), "text/csv")},
    )
    ds_id = up.json()["id"]

    # Create cleaned version, ML model artifact, and report
    client.post(
        f"/api/v1/datasets/{ds_id}/clean/apply",
        headers=auth["headers"],
        json={"operations": [{"operation": "drop_constant_columns"}]},
    )
    client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "task_type": "regression", "target_column": "revenue"},
    )
    client.post(
        "/api/v1/reports/generate",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "format": "markdown"},
    )

    storage = StorageService()
    files_before = [p for p in storage.base_dir.rglob("*") if p.is_file()]
    assert len(files_before) >= 4

    # Delete dataset -> removes original, cleaned, joblib artifact, and report file
    del_resp = client.delete(f"/api/v1/datasets/{ds_id}", headers=auth["headers"])
    assert del_resp.status_code == 200

    files_after = [p for p in storage.base_dir.rglob("*") if p.is_file()]
    assert files_after == []


def test_historical_version_dataframe_keeps_original_columns(db_session):
    from app.models.dataset import DatasetColumn, DatasetVersion
    from app.models.user import User
    from app.services.dataset_service import create_dataset_from_upload, load_dataset_dataframe

    user = User(email="hist_ver@example.com", full_name="Hist User", hashed_password="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    dataset = create_dataset_from_upload(
        db=db_session,
        user=user,
        filename="hist.csv",
        raw_bytes=b"col_a,col_b\n1,2\n3,4\n",
    )
    v1 = (
        db_session.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset.id, DatasetVersion.version_number == 1)
        .one()
    )
    v1.is_active = False
    first_col = (
        db_session.query(DatasetColumn)
        .filter(DatasetColumn.dataset_id == dataset.id, DatasetColumn.column_index == 0)
        .one()
    )
    first_col.column_name = "renamed_active_col"
    db_session.commit()
    db_session.refresh(dataset)

    df_hist = load_dataset_dataframe(dataset, version=v1)
    assert list(df_hist.columns) == ["col_a", "col_b"]


def test_report_commit_failure_cleans_up_storage_file(db_session, monkeypatch):
    from app.models.user import User
    from app.services.dataset_service import create_dataset_from_upload
    from app.services.profiling_service import get_or_compute_profile
    from app.services.report_service import generate_and_save_report

    user = User(email="rep_fail@example.com", full_name="Fail User", hashed_password="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    dataset = create_dataset_from_upload(
        db=db_session,
        user=user,
        filename="rep.csv",
        raw_bytes=b"units,revenue\n10,100\n20,200\n",
    )
    get_or_compute_profile(db_session, dataset)

    storage = StorageService()

    def _fail_commit():
        raise RuntimeError("Simulated DB commit failure")

    monkeypatch.setattr(db_session, "commit", _fail_commit)
    with pytest.raises(RuntimeError, match="Simulated DB commit failure"):
        generate_and_save_report(
            db=db_session,
            user=user,
            dataset=dataset,
            report_format="pdf",
            storage=storage,
        )

    reports_dir = storage.base_dir / str(user.id) / "reports"
    leftover = list(reports_dir.glob("*")) if reports_dir.exists() else []
    assert leftover == []
