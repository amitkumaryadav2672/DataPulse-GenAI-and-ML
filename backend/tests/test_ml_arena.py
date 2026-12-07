import numpy as np
from tests.conftest import register_and_login


def _make_regression_csv() -> bytes:
    rng = np.random.default_rng(42)
    lines = ["region,units,marketing_spend,revenue"]
    regions = ["North", "South", "East"]
    for i in range(60):
        reg = regions[i % 3]
        units = int(10 + (i % 20))
        spend = round(float(50 + units * 2.5 + rng.normal(0, 1.5)), 2)
        rev = round(float(20 * units + 3 * spend + (15 if reg == "North" else 0)), 2)
        lines.append(f"{reg},{units},{spend},{rev}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _make_classification_csv() -> bytes:
    lines = ["tenure,monthly_bill,plan,churn"]
    for i in range(60):
        tenure = (i % 24) + 1
        bill = round(30 + (i % 15) * 5.0, 2)
        plan = "Basic" if i % 2 == 0 else "Pro"
        churn = "Yes" if (tenure < 8 and bill > 60) else "No"
        lines.append(f"{tenure},{bill},{plan},{churn}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_ml_regression_leaderboard_reproducibility_and_feature_importance(client):
    auth = register_and_login(client, email="ml_reg@example.com")
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("reg.csv", _make_regression_csv(), "text/csv")},
    )
    ds_id = up.json()["id"]

    sugg = client.get(f"/api/v1/models/suggest/{ds_id}", headers=auth["headers"])
    assert sugg.status_code == 200
    assert "regression" in [t["task_type"] for t in sugg.json()["tasks"]]

    train_resp = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={
            "dataset_id": ds_id,
            "task_type": "regression",
            "target_column": "revenue",
            "selection_metric": "r2",
            "random_seed": 42,
        },
    )
    assert train_resp.status_code == 200, train_resp.text
    lb = train_resp.json()
    assert lb["status"] == "completed"
    assert len(lb["metrics"]) == 4  # Baseline + 3 regressors
    assert len(lb["artifacts"]) == 1
    assert "causation" in lb["causation_note"].lower()

    best = [m for m in lb["metrics"] if m["is_best"]][0]
    assert best["test_metrics_json"]["r2"] > 0.85
    assert len(best["feature_importance_json"]) >= 2

    # Reproducibility: same seed yields identical test R2
    train_resp_2 = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={
            "dataset_id": ds_id,
            "task_type": "regression",
            "target_column": "revenue",
            "selection_metric": "r2",
            "random_seed": 42,
        },
    )
    best_2 = [m for m in train_resp_2.json()["metrics"] if m["is_best"]][0]
    assert best["test_metrics_json"]["r2"] == best_2["test_metrics_json"]["r2"]


def test_ml_classification_confusion_matrix_and_clustering(client):
    auth = register_and_login(client, email="ml_clf@example.com")
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("clf.csv", _make_classification_csv(), "text/csv")},
    )
    ds_id = up.json()["id"]

    clf_resp = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={
            "dataset_id": ds_id,
            "task_type": "classification",
            "target_column": "churn",
            "selection_metric": "f1",
        },
    )
    assert clf_resp.status_code == 200, clf_resp.text
    clf_lb = clf_resp.json()
    assert len(clf_lb["metrics"]) == 4
    best_clf = [m for m in clf_lb["metrics"] if m["is_best"]][0]
    assert best_clf["confusion_matrix_json"] is not None
    assert best_clf["test_metrics_json"]["f1"] > 0.7

    # Clustering
    clu_resp = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={
            "dataset_id": ds_id,
            "task_type": "clustering",
            "feature_columns": ["tenure", "monthly_bill"],
            "n_clusters": 3,
        },
    )
    assert clu_resp.status_code == 200, clu_resp.text
    clu_lb = clu_resp.json()
    assert clu_lb["best_model_name"] == "K-Means (k=3)"
    assert len(clu_lb["metrics"][0]["cluster_summary_json"]["segments"]) == 3


def test_ml_cross_user_isolation(client):
    alice = register_and_login(client, email="ml_alice@example.com")
    bob = register_and_login(client, email="ml_bob@example.com")
    up = client.post(
        "/api/v1/datasets/upload",
        headers=alice["headers"],
        files={"file": ("reg.csv", _make_regression_csv(), "text/csv")},
    )
    ds_id = up.json()["id"]

    train_resp = client.post(
        "/api/v1/models/train",
        headers=alice["headers"],
        json={"dataset_id": ds_id, "task_type": "regression", "target_column": "revenue"},
    )
    run_id = train_resp.json()["id"]

    assert (
        client.get(f"/api/v1/models/suggest/{ds_id}", headers=bob["headers"]).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/models/runs/{run_id}/leaderboard", headers=bob["headers"]
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/models/runs/{run_id}/predict",
            headers=bob["headers"],
            json={"records": [{"region": "North", "units": 15, "marketing_spend": 80}]},
        ).status_code
        == 404
    )


def test_ml_artifact_prediction_and_imbalanced_classification(client):
    auth = register_and_login(client, email="ml_pred@example.com")

    # 1. Regression train -> load saved artifact & predict
    up_reg = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("reg.csv", _make_regression_csv(), "text/csv")},
    )
    reg_run = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={
            "dataset_id": up_reg.json()["id"],
            "task_type": "regression",
            "target_column": "revenue",
            "feature_columns": ["region", "units", "marketing_spend"],
        },
    ).json()

    pred_resp = client.post(
        f"/api/v1/models/runs/{reg_run['id']}/predict",
        headers=auth["headers"],
        json={"records": [{"region": "North", "units": 20, "marketing_spend": 100.0}]},
    )
    assert pred_resp.status_code == 200, pred_resp.text
    pred_data = pred_resp.json()
    assert len(pred_data["predictions"]) == 1
    assert 600.0 < float(pred_data["predictions"][0]) < 850.0

    # Invalid prediction payload with zero recognized features rejected cleanly
    bad_pred = client.post(
        f"/api/v1/models/runs/{reg_run['id']}/predict",
        headers=auth["headers"],
        json={"records": [{"unknown_col": 123}]},
    )
    assert bad_pred.status_code == 400

    # Unexpected extra column alongside valid columns also rejected (400)
    extra_pred = client.post(
        f"/api/v1/models/runs/{reg_run['id']}/predict",
        headers=auth["headers"],
        json={"records": [{"region": "North", "units": 20, "marketing_spend": 100.0, "typo_col": 1}]},
    )
    assert extra_pred.status_code == 400

    # Non-numeric string for numeric feature rejected cleanly (400)
    bad_type_pred = client.post(
        f"/api/v1/models/runs/{reg_run['id']}/predict",
        headers=auth["headers"],
        json={"records": [{"region": "North", "units": "not_a_number", "marketing_spend": 100.0}]},
    )
    assert bad_type_pred.status_code == 400

    # 2. Imbalanced classification (85% No, 15% Yes) -> predicts probabilities
    lines = ["score,flag"]
    for i in range(60):
        flag = "Yes" if i % 7 == 0 else "No"
        score = 90 + i if flag == "Yes" else 10 + (i % 30)
        lines.append(f"{score},{flag}")
    up_imb = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("imb.csv", ("\n".join(lines) + "\n").encode("utf-8"), "text/csv")},
    )
    clf_run = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={"dataset_id": up_imb.json()["id"], "task_type": "classification", "target_column": "flag"},
    ).json()
    clf_pred = client.post(
        f"/api/v1/models/runs/{clf_run['id']}/predict",
        headers=auth["headers"],
        json={"records": [{"score": 95}, {"score": 15}]},
    )
    assert clf_pred.status_code == 200, clf_pred.text
    assert clf_pred.json()["probabilities"] is not None
    assert len(clf_pred.json()["predictions"]) == 2


def test_ml_corrupted_or_missing_artifact_handled_safely(client, db_session):
    from app.models.ml import ModelArtifact
    from app.services.storage_service import StorageService

    auth = register_and_login(client, email="ml_corrupt@example.com")
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("reg.csv", _make_regression_csv(), "text/csv")},
    )
    run = client.post(
        "/api/v1/models/train",
        headers=auth["headers"],
        json={"dataset_id": up.json()["id"], "task_type": "regression", "target_column": "revenue"},
    ).json()

    # Corrupt stored joblib bytes on disk
    art = db_session.query(ModelArtifact).first()
    target_path = StorageService()._resolve_key(art.storage_key)
    target_path.write_bytes(b"corrupted-not-joblib")

    r_corrupt = client.post(
        f"/api/v1/models/runs/{run['id']}/predict",
        headers=auth["headers"],
        json={"records": [{"region": "North", "units": 10, "marketing_spend": 50}]},
    )
    assert r_corrupt.status_code == 500
    assert r_corrupt.json()["detail"] == "Saved model artifact could not be loaded."

    # Missing artifact record returns 404
    db_session.delete(art)
    db_session.commit()
    r_missing = client.post(
        f"/api/v1/models/runs/{run['id']}/predict",
        headers=auth["headers"],
        json={"records": [{"region": "North", "units": 10, "marketing_spend": 50}]},
    )
    assert r_missing.status_code == 404
