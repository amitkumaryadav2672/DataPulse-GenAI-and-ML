from tests.conftest import register_and_login


def test_clean_dataset_scores_100_and_computes_correlations(client):
    auth = register_and_login(client, email="clean@example.com")
    csv_bytes = (
        b"x,y,category\n"
        b"1,2,A\n"
        b"2,4,B\n"
        b"3,6,A\n"
        b"4,8,B\n"
        b"5,10,A\n"
    )
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("perfect.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    profile_resp = client.get(
        f"/api/v1/datasets/{ds_id}/profile", headers=auth["headers"]
    )
    assert profile_resp.status_code == 200, profile_resp.text
    profile = profile_resp.json()
    assert profile["quality_score"] == 100.0
    assert profile["summary"]["duplicate_row_count"] == 0

    col_map = {c["column_name"]: c for c in profile["columns"]}
    assert col_map["x"]["stats"]["min"] == 1.0
    assert col_map["x"]["stats"]["max"] == 5.0
    assert col_map["x"]["stats"]["mean"] == 3.0
    assert col_map["x"]["stats"]["median"] == 3.0

    top_pair = profile["correlations"]["top_pairs"][0]
    assert top_pair["correlation"] == 1.0


def test_dirty_dataset_quality_deductions_outliers_and_recommendations(client):
    auth = register_and_login(client, email="dirty@example.com")
    rows = [
        "order_date,region,const_col,revenue",
        "2026-01-01,North,SAME,10",
        "2026-01-02,South,SAME,12",
        "2026-01-03,North,SAME,11",
        "2026-01-04,South,SAME,13",
        "2026-01-05,East,SAME,12",
        "2026-01-06,East,SAME,10",
        "2026-01-07,North,SAME,11",
        "2026-01-08,South,SAME,12",
        "2026-01-09,East,SAME,100",  # IQR outlier
        "2026-01-09,East,SAME,100",  # Duplicate row
        "2026-01-10,North,SAME,",    # Missing value
        "2026-02-01,South,SAME,14",
        "2026-02-02,North,SAME,15",
        "2026-02-03,East,SAME,16",
        "2026-02-04,South,SAME,13",
        "2026-02-05,North,SAME,14",
        "2026-02-06,East,SAME,15",
        "2026-02-07,South,SAME,12",
        "2026-02-08,North,SAME,13",
        "2026-02-09,East,SAME,14",
    ]
    csv_bytes = ("\n".join(rows) + "\n").encode("utf-8")

    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("dirty_sales.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    qual_resp = client.get(
        f"/api/v1/datasets/{ds_id}/quality", headers=auth["headers"]
    )
    assert qual_resp.status_code == 200
    qual = qual_resp.json()
    assert qual["quality_score"] < 100.0
    assert qual["duplicate_row_count"] == 1
    rules = {d["rule"] for d in qual["deductions"]}
    assert "missing_values" in rules
    assert "duplicate_rows" in rules
    assert "constant_columns" in rules
    assert "statistical_outliers" in rules

    prof_resp = client.get(
        f"/api/v1/datasets/{ds_id}/profile", headers=auth["headers"]
    )
    prof = prof_resp.json()
    col_map = {c["column_name"]: c for c in prof["columns"]}
    assert col_map["revenue"]["stats"]["outlier_count"] >= 2
    assert prof["recommendations"]["forecasting"]["ready"] is True
    assert len(prof["recommendations"]["suggested_questions"]) >= 2


def test_non_destructive_cleaning_preview_apply_and_version_switching(client):
    auth = register_and_login(client, email="cleanops@example.com")
    csv_bytes = (
        b"region,const_flag,revenue\n"
        b"North,X,100\n"
        b"North,X,100\n"
        b"South,X,200\n"
        b",X,\n"
        b"East,X,300\n"
    )
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("ops.csv", csv_bytes, "text/csv")},
    )
    ds_id = up.json()["id"]

    ops = [
        {"operation": "drop_duplicates"},
        {"operation": "drop_constant_columns"},
        {"operation": "fill_numeric_missing", "strategy": "median"},
        {"operation": "fill_categorical_missing", "strategy": "unknown"},
    ]

    # Preview does not mutate original dataset
    prev_resp = client.post(
        f"/api/v1/datasets/{ds_id}/clean/preview",
        headers=auth["headers"],
        json={"operations": ops},
    )
    assert prev_resp.status_code == 200, prev_resp.text
    prev = prev_resp.json()
    assert prev["rows_before"] == 5
    assert prev["rows_after"] == 4
    assert prev["cols_before"] == 3
    assert prev["cols_after"] == 2
    assert prev["missing_cells_before"] == 2
    assert prev["missing_cells_after"] == 0
    assert prev["duplicates_removed"] == 1
    assert prev["dropped_columns"] == ["const_flag"]
    assert prev["quality_score_after"] >= prev["quality_score_before"]

    # Confirm original is still intact (5 rows, 3 cols)
    detail_before = client.get(
        f"/api/v1/datasets/{ds_id}", headers=auth["headers"]
    ).json()
    assert detail_before["row_count"] == 5
    assert detail_before["column_count"] == 3

    # Apply cleaning -> creates v2 while preserving v1
    apply_resp = client.post(
        f"/api/v1/datasets/{ds_id}/clean/apply",
        headers=auth["headers"],
        json={"operations": ops},
    )
    assert apply_resp.status_code == 200, apply_resp.text
    applied = apply_resp.json()
    assert applied["new_version"]["version_number"] == 2
    assert applied["new_version"]["version_type"] == "cleaned"
    assert applied["quality_score"] == 100.0

    versions_resp = client.get(
        f"/api/v1/datasets/{ds_id}/versions", headers=auth["headers"]
    )
    versions = versions_resp.json()
    assert len(versions) == 2
    assert versions[0]["version_type"] == "original"
    assert versions[0]["row_count"] == 5
    assert versions[0]["is_active"] is False
    assert versions[1]["version_type"] == "cleaned"
    assert versions[1]["row_count"] == 4
    assert versions[1]["is_active"] is True

    # Can inspect original v1 quality independently
    v1_qual = client.get(
        f"/api/v1/datasets/{ds_id}/quality?version_id={versions[0]['id']}",
        headers=auth["headers"],
    )
    assert v1_qual.status_code == 200
    assert v1_qual.json()["quality_score"] < 100.0


def test_workbench_groupby_trend_and_cross_user_isolation(client):
    alice = register_and_login(client, email="wb_alice@example.com")
    bob = register_and_login(client, email="wb_bob@example.com")

    csv_bytes = (
        b"date,region,sales\n"
        b"2026-01-05,North,100\n"
        b"2026-01-20,North,50\n"
        b"2026-02-10,South,300\n"
    )
    up = client.post(
        "/api/v1/datasets/upload",
        headers=alice["headers"],
        files={"file": ("wb.csv", csv_bytes, "text/csv")},
    )
    ds_id = up.json()["id"]

    # Group-by sum
    gb = client.post(
        f"/api/v1/datasets/{ds_id}/workbench/analyze",
        headers=alice["headers"],
        json={
            "analysis_type": "groupby",
            "group_by": "region",
            "metric": "sales",
            "aggregation": "sum",
        },
    )
    assert gb.status_code == 200
    series = gb.json()["series"]
    assert series[0] == {"label": "South", "value": 300.0}
    assert series[1] == {"label": "North", "value": 150.0}

    # Trend monthly sum
    tr = client.post(
        f"/api/v1/datasets/{ds_id}/workbench/analyze",
        headers=alice["headers"],
        json={
            "analysis_type": "trend",
            "date_column": "date",
            "metric": "sales",
            "frequency": "M",
            "aggregation": "sum",
        },
    )
    assert tr.status_code == 200
    assert tr.json()["series"] == [
        {"label": "2026-01", "value": 150.0},
        {"label": "2026-02", "value": 300.0},
    ]

    # Invalid column returns 400
    bad = client.post(
        f"/api/v1/datasets/{ds_id}/workbench/analyze",
        headers=alice["headers"],
        json={
            "analysis_type": "groupby",
            "group_by": "nonexistent",
            "metric": "sales",
            "aggregation": "sum",
        },
    )
    assert bad.status_code == 400

    # Cross-user isolation on Phase 2 endpoints
    assert (
        client.get(
            f"/api/v1/datasets/{ds_id}/profile", headers=bob["headers"]
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/datasets/{ds_id}/quality", headers=bob["headers"]
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/datasets/{ds_id}/workbench/analyze",
            headers=bob["headers"],
            json={
                "analysis_type": "groupby",
                "group_by": "region",
                "metric": "sales",
            },
        ).status_code
        == 404
    )


def test_inconsistent_categories_invalid_dates_and_normalize_cleaning(client):
    auth = register_and_login(client, email="prof_anom@example.com")
    rows = [
        "order_date,region,amount",
        "2026-01-01,North,10",
        "2026-01-02, north ,20",
        "2026-01-03,NORTH,30",
        "2026-01-04,South,40",
        "2026-01-05,South,50",
        "2026-01-06,South,60",
        "2026-01-07,North,70",
        "2026-01-08,North,80",
        "2026-01-09,South,90",
        "not-a-date,North,100",
    ]
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("anom.csv", ("\n".join(rows) + "\n").encode("utf-8"), "text/csv")},
    )
    ds_id = up.json()["id"]

    qual = client.get(f"/api/v1/datasets/{ds_id}/quality", headers=auth["headers"]).json()
    rules = {d["rule"] for d in qual["deductions"]}
    assert "invalid_dates" in rules
    assert "inconsistent_categories" in rules

    # Preview normalize_categories -> quality score improves
    prev = client.post(
        f"/api/v1/datasets/{ds_id}/clean/preview",
        headers=auth["headers"],
        json={"operations": [{"operation": "normalize_categories"}]},
    )
    assert prev.status_code == 200
    assert prev.json()["quality_score_after"] > prev.json()["quality_score_before"]



def test_profile_histogram_and_column_issues(client):
    auth = register_and_login(client, email="hist_prof@example.com")
    rows = [
        "cat,val",
        "North,10",
        "North,10",
        " north ,20",
        "South,30",
        "South,40",
        "North,",
        "South,55",
        "North,70",
        "South,85",
        "North,100",
    ]
    up = client.post(
        "/api/v1/datasets/upload",
        headers=auth["headers"],
        files={"file": ("hist.csv", ("\n".join(rows) + "\n").encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    prof_resp = client.get(f"/api/v1/datasets/{ds_id}/profile", headers=auth["headers"])
    assert prof_resp.status_code == 200
    prof = prof_resp.json()

    val_col = next(c for c in prof["columns"] if c["column_name"] == "val")
    hist = val_col["stats"].get("histogram")
    assert isinstance(hist, list) and len(hist) >= 1
    assert "range" in hist[0]
    assert "count" in hist[0]
    assert "skew" in val_col["stats"]

    issues = prof["summary"].get("column_issues", [])
    issue_types = {i["issue_type"] for i in issues}
    assert "Missing Values" in issue_types
    assert "Duplicate Rows" in issue_types
