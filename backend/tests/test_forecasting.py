from tests.conftest import register_and_login


def test_forecasting_chronological_backtest_duplicate_and_missing_dates(client):
    auth = register_and_login(client, email="fc_user@example.com")
    # Monthly series from 2024-01 to 2025-12 with a missing month (2024-06) and a duplicate date
    rows = ["order_date,sales"]
    for i in range(24):
        year = 2024 + (i // 12)
        month = (i % 12) + 1
        if year == 2024 and month == 6:
            continue  # missing date gap
        val = 100 + i * 10 + (15 if month in (11, 12) else 0)
        rows.append(f"{year}-{month:02d}-01,{val}")
    rows.append("2024-01-01,25")  # duplicate timestamp

    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("monthly_sales.csv", ("\n".join(rows) + "\n").encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    fc_resp = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={
            "dataset_id": ds_id,
            "date_column": "order_date",
            "target_column": "sales",
            "horizon": 4,
            "frequency": "M",
            "aggregation": "sum",
        },
    )
    assert fc_resp.status_code == 200, fc_resp.text
    fc = fc_resp.json()
    assert fc["detected_frequency"] == "M"
    assert fc["horizon"] == 4
    assert fc["diagnostics_json"]["trend_direction"] == "increasing"
    assert len(fc["diagnostics_json"]["warnings"]) >= 2
    assert len([p for p in fc["series_json"] if p["kind"] == "forecast"]) == 4
    assert len([p for p in fc["series_json"] if p["kind"] == "backtest"]) == fc["diagnostics_json"]["backtest_periods"]
    assert fc["backtest_metrics_json"]["winner_metrics"]["rmse"] >= 0


def test_forecasting_rejects_insufficient_observations_and_zero_target_safe_smape(client):
    auth = register_and_login(client, email="fc_short@example.com")

    # 1. Short dataset (< 12 periods) must be rejected cleanly
    short_csv = b"dt,val\n2025-01-01,10\n2025-02-01,20\n2025-03-01,30\n"
    up1 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("short.csv", short_csv, "text/csv")},
    )
    r_short = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={"dataset_id": up1.json()["id"], "date_column": "dt", "target_column": "val"},
    )
    assert r_short.status_code == 400

    # 2. Zero targets in held-out period -> MAPE is None, sMAPE still computed safely
    rows = ["dt,val"]
    for m in range(1, 16):
        year = 2024 + (m - 1) // 12
        month = ((m - 1) % 12) + 1
        val = 0 if m >= 13 else m * 10
        rows.append(f"{year}-{month:02d}-01,{val}")
    up2 = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("zeros.csv", ("\n".join(rows) + "\n").encode("utf-8"), "text/csv")},
    )
    r_zero = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={"dataset_id": up2.json()["id"], "date_column": "dt", "target_column": "val", "frequency": "M"},
    )
    assert r_zero.status_code == 200, r_zero.text
    wm = r_zero.json()["backtest_metrics_json"]["winner_metrics"]
    assert wm["mape_pct"] is None
    assert wm["smape_pct"] >= 0


def test_forecast_cross_user_isolation(client):
    alice = register_and_login(client, email="fc_a@example.com")
    bob = register_and_login(client, email="fc_b@example.com")

    rows = ["dt,val"] + [f"2025-01-{d:02d},{10 + d}" for d in range(1, 20)]
    up = client.post(
        "/api/v1/datasets/upload",
        headers=alice["headers"],
        files={"file": ("daily.csv", ("\n".join(rows) + "\n").encode("utf-8"), "text/csv")},
    )
    ds_id = up.json()["id"]
    fc = client.post(
        "/api/v1/forecasts/train",
        headers=alice["headers"],
        json={"dataset_id": ds_id, "date_column": "dt", "target_column": "val"},
    ).json()

    assert (
        client.get(f"/api/v1/forecasts/{fc['id']}", headers=bob["headers"]).status_code
        == 404
    )


def test_forecasting_declining_linear_constant_and_reproducibility(client):
    import math
    auth = register_and_login(client, email="fc_patterns@example.com")

    # 1. Constant series must be rejected
    const_rows = ["dt,val"] + [f"2025-01-{d:02d},50" for d in range(1, 20)]
    up_const = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("const.csv", ("\n".join(const_rows) + "\n").encode("utf-8"), "text/csv")},
    )
    r_const = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={"dataset_id": up_const.json()["id"], "date_column": "dt", "target_column": "val"},
    )
    assert r_const.status_code == 400

    # 2. Perfectly collinear declining series -> no NaN/Inf in JSON, decreasing trend, reproducible
    dec_rows = ["dt,val"] + [f"2025-02-{d:02d},{500 - d * 10}" for d in range(1, 21)]
    up_dec = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("dec.csv", ("\n".join(dec_rows) + "\n").encode("utf-8"), "text/csv")},
    )
    ds_id = up_dec.json()["id"]

    fc1 = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "date_column": "dt", "target_column": "val", "horizon": 3},
    )
    fc2 = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "date_column": "dt", "target_column": "val", "horizon": 3},
    )
    assert fc1.status_code == 200, fc1.text
    d1, d2 = fc1.json(), fc2.json()
    assert d1["diagnostics_json"]["trend_direction"] == "decreasing"
    assert d1["series_json"] == d2["series_json"]
    for pt in d1["series_json"]:
        for key in ("actual", "predicted", "lower_ci", "upper_ci"):
            if pt[key] is not None:
                assert math.isfinite(pt[key])


def test_forecasting_seasonal_data_and_model_failure_or_nan_fallback(client, monkeypatch):
    import json
    import numpy as np
    from app.services import forecast_service

    auth = register_and_login(client, email="fc_fallback@example.com")

    # 1. Strong 12-month seasonal pattern (36 months)
    rows = ["dt,val"]
    for i in range(36):
        year = 2023 + (i // 12)
        month = (i % 12) + 1
        seasonal = 80.0 * np.sin(2.0 * np.pi * (month - 1) / 12.0)
        val = round(200.0 + seasonal + i * 2.0, 2)
        rows.append(f"{year}-{month:02d}-01,{val}")

    up_seas = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("seasonal.csv", ("\n".join(rows) + "\n").encode("utf-8"), "text/csv")},
    )
    ds_id = up_seas.json()["id"]

    fc_seas = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "date_column": "dt", "target_column": "val", "horizon": 6, "frequency": "M"},
    )
    assert fc_seas.status_code == 200, fc_seas.text
    seas_data = fc_seas.json()
    assert seas_data["diagnostics_json"]["seasonality_strength"] > 0.5
    json.dumps(seas_data, allow_nan=False)

    # 2. Simulate full-history model refit failure -> safe fallback to Naive Baseline (no HTTP 500)
    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated solver divergence")

    monkeypatch.setattr(forecast_service, "_fit_and_predict_exp_smoothing", _boom)
    monkeypatch.setattr(forecast_service, "_fit_and_predict_autoreg", _boom)
    monkeypatch.setattr(forecast_service, "_fit_and_predict_sarimax", _boom)

    fc_err = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "date_column": "dt", "target_column": "val", "horizon": 4, "frequency": "M"},
    )
    assert fc_err.status_code == 200, fc_err.text
    assert "Naive Baseline" in fc_err.json()["model_used"]

    # 3. Simulate non-finite predictions (NaN/Inf) during refit -> sanitized fallback without NaN
    call_count = {"n": 0}

    def _nan_on_refit(train, steps):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return np.full(steps, 250.0), np.full(steps, 200.0), np.full(steps, 300.0)
        return np.array([np.nan] * steps), np.array([np.nan] * steps), np.array([np.inf] * steps)

    monkeypatch.setattr(forecast_service, "_fit_and_predict_autoreg", _nan_on_refit)
    fc_nan = client.post(
        "/api/v1/forecasts/train",
        headers=auth["headers"],
        json={"dataset_id": ds_id, "date_column": "dt", "target_column": "val", "horizon": 3, "frequency": "M"},
    )
    assert fc_nan.status_code == 200
    json.dumps(fc_nan.json(), allow_nan=False)
