import json
import re
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.api.deps import get_owned_record
from app.models.dataset import Dataset
from app.models.forecast import Forecast
from app.models.ml import ModelMetric, ModelRun
from app.models.report import Report
from app.models.user import User
from app.services.ml_service import CAUSATION_NOTE
from app.services.pdf_service import render_markdown_to_pdf
from app.services.profiling_service import get_or_compute_profile
from app.services.storage_service import StorageService

_RULE_LABELS = {
    "missing_values": "Empty / missing cells",
    "severe_column_missingness": "Columns with heavy missing data",
    "duplicate_rows": "Repeated (duplicate) rows",
    "constant_columns": "Unchanging (single-value) columns",
    "statistical_outliers": "Unusual extreme values (spikes or dips)",
    "invalid_dates": "Unreadable date entries",
    "inconsistent_categories": "Inconsistent spelling, capitalization, or spacing",
    "non_finite_numeric_values": "Invalid infinite numbers",
}

_RULE_IMPROVEMENT_STEPS = {
    "missing_values": "On the Data Quality page, fill empty number and category cells (e.g., median or most common value).",
    "severe_column_missingness": "On the Data Quality page, fill missing cells or remove columns that are mostly empty.",
    "duplicate_rows": "On the Data Quality page, turn on 'Remove duplicate rows' so repeated records are not double-counted.",
    "constant_columns": "On the Data Quality page, turn on 'Drop constant columns' to remove columns with only one repeated value.",
    "statistical_outliers": "On the Data Quality page, turn on 'Clip numeric outliers' if extreme spikes/dips are data entry errors rather than real events.",
    "invalid_dates": "Fix or remove unreadable date values before running time-based trends or forecasts.",
    "inconsistent_categories": "On the Data Quality page, turn on 'Normalize category casing & whitespace' so variants like 'North' and 'north ' match cleanly.",
    "non_finite_numeric_values": "Replace or remove invalid (+/- infinity) numbers so charts and models stay accurate.",
}

_METRIC_LABELS = {
    "r2": "Pattern fit accuracy (R^2)",
    "mae": "Average mistake (MAE)",
    "rmse": "Typical error margin (RMSE)",
    "accuracy": "Correct prediction rate (Accuracy)",
    "f1": "Balanced accuracy (F1 score)",
    "precision": "Precision",
    "recall": "Recall",
    "silhouette": "Cluster separation (Silhouette)",
    "inertia": "Compactness (Inertia)",
    "smape_pct": "Percent error (sMAPE %)",
    "mape_pct": "Percent error (MAPE %)",
}

_FREQ_WORDS = {
    "D": "daily",
    "W": "weekly",
    "M": "monthly",
    "Q": "quarterly",
    "Y": "yearly",
}

_TYPE_WORDS = {
    "numeric": "Number",
    "categorical": "Category",
    "boolean": "Yes/No",
    "datetime": "Date/Time",
    "text": "Text",
}


def _quality_label(score: float) -> str:
    if score >= 90:
        return "Excellent data health"
    if score >= 75:
        return "Good data health with minor issues"
    if score >= 55:
        return "Fair data health — cleaning recommended"
    return "Needs attention before relying on results"


def _format_metric_plain(key: str, val: Any) -> str:
    label = _METRIC_LABELS.get(key, key)
    if key == "r2" and isinstance(val, (int, float)):
        pct = round(val * 100.0, 1)
        if val >= 0:
            return f"{label}: {val} (explains ~{pct}% of pattern)"
        return f"{label}: {val} (weaker than average guess)"
    if key == "accuracy" and isinstance(val, (int, float)) and 0.0 <= val <= 1.0:
        return f"{label}: {val} ({round(val * 100.0, 1)}%)"
    return f"{label}: {val}"


def _format_metrics_plain(metrics: Optional[Dict[str, Any]]) -> str:
    if not metrics:
        return "Not available"
    parts: List[str] = []
    for k, v in metrics.items():
        if v is None:
            continue
        parts.append(_format_metric_plain(k, v))
    return " | ".join(parts) if parts else "Not available"


def _friendly_deduction_reason(d: Dict[str, Any]) -> str:
    rule = d.get("rule", "")
    reason = str(d.get("reason", ""))
    target = str(d.get("target", ""))
    if rule == "statistical_outliers":
        return f"Some number columns have unusually high or low values ({reason})"
    if rule == "missing_values":
        return reason.replace("cell(s)", "empty cell(s)")
    if rule == "severe_column_missingness":
        return f"Columns missing over 30% of data: {target}."
    if rule == "duplicate_rows":
        return reason
    if rule == "constant_columns":
        return f"Columns with only one unchanging value: {target}."
    if rule == "inconsistent_categories":
        return f"Columns with inconsistent capitalization or spacing: {target}."
    if rule == "invalid_dates":
        return f"Date columns with unreadable entries: {target}."
    if rule == "non_finite_numeric_values":
        return f"Number columns containing infinite values: {target}."
    return reason


def verify_report_factuality(
    report_text: str,
    expected_metrics: Dict[str, Any],
) -> Dict[str, Any]:
    """Deterministic numerical factuality check comparing generated report against backend DB values."""
    checks: List[Dict[str, Any]] = []
    all_passed = True

    for metric_name, expected_val in expected_metrics.items():
        if expected_val is None:
            continue
        if isinstance(expected_val, float):
            candidates = [f"{expected_val}", f"{expected_val:.2f}"]
        else:
            candidates = [str(expected_val), f"{expected_val:,}"]
        matched = any(
            re.search(rf"(?<![\d.]){re.escape(cand)}(?![\d.])", report_text) is not None
            for cand in candidates
        )

        if not matched:
            all_passed = False
        checks.append(
            {
                "metric": metric_name,
                "expected": expected_val,
                "matched": matched,
            }
        )

    return {
        "passed": all_passed,
        "total_checked": len(checks),
        "matched_count": sum(1 for c in checks if c["matched"]),
        "checks": checks,
    }


def _render_markdown(payload: Dict[str, Any]) -> str:
    ov = payload["dataset_overview"]
    dq = payload["data_quality"]
    imp = payload["improvement_plan"]
    stats = payload["descriptive_statistics"]
    trends = payload["trends_and_correlations"]
    ml = payload["ml_comparison"]
    best = payload["best_model"]
    fc = payload["forecast_results"]
    fi = payload["feature_importance"]
    recs = payload["business_recommendations"]
    lims = payload["limitations_and_assumptions"]

    lines = [
        f"# {payload['title']}",
        "",
        "## 1. Executive Summary",
        payload["executive_summary"],
        "",
        "## 2. Dataset Overview",
        f"- **Dataset Name:** {ov['name']} (uploaded from `{ov['original_filename']}`)",
        f"- **Active Data Version:** Version {ov['version_number']} ({ov['version_type']})",
        f"- **Dataset Size:** {ov['row_count']} rows and {ov['column_count']} columns",
        (
            f"- **Column Breakdown:** {ov['numeric_columns']} number, "
            f"{ov['categorical_columns']} category/yes-no, {ov['datetime_columns']} date/time, "
            f"{ov['text_columns']} free-text, and {ov['constant_columns']} unchanging column(s)."
        ),
        "",
        "## 3. Data Quality & How Much You Can Improve This File",
        f"- **Current Health Score:** {dq['quality_score']} / 100 ({_quality_label(dq['quality_score'])})",
        (
            f"- **How Much Can Be Improved:** Up to +{imp['potential_gain']} points "
            f"(cleaning the flagged issues can raise this file from {dq['quality_score']} to {imp['target_score']} / 100)."
            if imp["potential_gain"] > 0
            else "- **How Much Can Be Improved:** +0 points needed — this file is already at 100 / 100."
        ),
        (
            f"- **Repeated Rows:** {dq['duplicate_row_count']} (no repeated rows found)"
            if dq["duplicate_row_count"] == 0
            else f"- **Repeated Rows:** {dq['duplicate_row_count']} repeated row(s) found"
        ),
        f"- **Empty / Missing Cells:** {dq['overall_missing_pct']}% of all cells are empty",
    ]
    if dq["deductions"]:
        lines.append("- **Why Points Were Deducted & How To Fix Each Issue:**")
        for d in dq["deductions"]:
            friendly_rule = _RULE_LABELS.get(d["rule"], d["rule"])
            friendly_reason = _friendly_deduction_reason(d)
            fix_tip = _RULE_IMPROVEMENT_STEPS.get(
                d["rule"], "Review this column on the Data Quality page."
            )
            lines.append(
                f"  - **{friendly_rule}:** (-{d['penalty']} pts) {friendly_reason} "
                f"Fix recovers up to +{d['penalty']} pts -- {fix_tip}"
            )
    else:
        lines.append("- **Why Points Were Deducted:** None — your data passed every quality check (100/100).")

    lines.extend(["", f"## 4. Complete Data Summary (All {len(stats)} Columns)"])
    lines.append(f"Simple-English summary of every column in your dataset ({len(stats)} total):")
    for col in stats:
        s = col.get("stats") or {}
        type_word = _TYPE_WORDS.get(col["inferred_type"], col["inferred_type"].capitalize())
        if col["inferred_type"] == "numeric" and "mean" in s:
            outliers = s.get("outlier_count", 0)
            outlier_phrase = (
                "no unusual high/low spikes"
                if outliers == 0
                else f"{outliers} unusual high or low value(s)"
            )
            lines.append(
                f"- **{col['column_name']}** ({type_word}): Middle value {s['median']} "
                f"(average {s['mean']}), range {s['min']} to {s['max']}, spread {s['std']}, "
                f"{outlier_phrase}, {col['missing_pct']}% empty."
            )
        elif col["inferred_type"] == "datetime" and "min_date" in s:
            lines.append(
                f"- **{col['column_name']}** ({type_word}): Covers dates from {s['min_date']} to {s['max_date']} "
                f"({col['missing_pct']}% empty)."
            )
        else:
            top_vals = s.get("top_values") or []
            top_phrase = ""
            if top_vals:
                sample_top = ", ".join(f"'{tv['value']}' ({tv['count']})" for tv in top_vals[:2])
                top_phrase = f", most common: {sample_top}"
            lines.append(
                f"- **{col['column_name']}** ({type_word}): "
                f"{col['unique_count']} distinct value(s){top_phrase}, {col['missing_pct']}% empty."
            )

    lines.extend(["", "## 5. Important Trends & Correlations"])
    if trends["top_correlations"]:
        lines.append("Pairs of number columns that move most closely together:")
        for pair in trends["top_correlations"]:
            corr = pair["correlation"]
            abs_c = abs(corr)
            strength = "very strong" if abs_c >= 0.8 else "moderate" if abs_c >= 0.5 else "mild"
            direction = "the same direction" if corr >= 0 else "opposite directions"
            lines.append(
                f"- **{pair['column_a']}** and **{pair['column_b']}** move in {direction} "
                f"with a {strength} link (correlation: {corr})."
            )
    else:
        lines.append("- Not enough number columns with variation to measure relationships.")

    lines.extend(["", "## 6. Machine-Learning Model Comparison"])
    if ml["available"]:
        target_text = ml["target_column"] or "cluster segmentation"
        lines.append(
            f"We tested {len(ml['leaderboard'])} {ml['task_type']} model(s) to predict **{target_text}** "
            f"(ranked by **{_METRIC_LABELS.get(ml['selection_metric'], ml['selection_metric'])}**):"
        )
        for m in ml["leaderboard"]:
            test_str = _format_metrics_plain(m["test_metrics"])
            cv_str = (
                f" | Cross-validation: {_format_metrics_plain(m['cv_metrics'])}"
                if m["cv_metrics"]
                else ""
            )
            sec = round(float(m["training_time_ms"]) / 1000.0, 2)
            lines.append(
                f"  - **{m['model_name']}:** Test results -- {test_str}{cv_str} "
                f"(trained in {sec}s / {m['training_time_ms']} ms)."
            )
    else:
        lines.append("- Unavailable — no completed machine-learning model run exists for this dataset yet.")

    lines.extend(["", "## 7. Best Model & Evaluation Metrics"])
    if best["available"]:
        lines.append(f"- **Recommended Model:** {best['model_name']}")
        lines.append(f"- **Test Performance:** {_format_metrics_plain(best['test_metrics'])}")
        lines.append(f"- **What to Keep in Mind:** {best['limitations']}")
    else:
        lines.append("- Unavailable — run ML Model Arena to compare and select a best model.")

    lines.extend(["", "## 8. Forecast Results"])
    if fc["available"]:
        freq_word = _FREQ_WORDS.get(fc["detected_frequency"], fc["detected_frequency"])
        lines.append(
            f"- **Forecast Model Selected:** {fc['model_used']} projecting {fc['horizon']} {freq_word} period(s) ahead."
        )
        lines.append(f"- **Overall Direction:** Historical values show a **{fc['trend_direction']}** trend.")
        lines.append(f"- **Backtest Accuracy:** {_format_metrics_plain(fc['backtest_metrics'])}")
        if fc["future_points"]:
            preview_pts = ", ".join(
                f"{pt['period']}: {pt['predicted']}" for pt in fc["future_points"]
            )
            lines.append(f"- **Upcoming Projections:** {preview_pts}")
    else:
        lines.append("- Unavailable — no forecast has been run for this dataset yet.")

    lines.extend(["", "## 9. Feature Importance"])
    if fi["available"]:
        lines.append(f"- *{fi['causation_note']}*")
        lines.append("- **Inputs That Influenced Predictions Most:**")
        for item in fi["items"]:
            lines.append(
                f"  - **{item['feature']}:** accounted for {item['importance_pct']}% of the model's decision weight."
            )
    else:
        lines.append("- Unavailable — feature importance applies after training a supervised ML model.")

    lines.extend(["", "## 10. Action Plan & Business Recommendations"])
    for rec in recs:
        lines.append(f"- {rec}")

    lines.extend(["", "## 11. Limitations & Assumptions"])
    for lim in lims:
        lines.append(f"- {lim}")

    return "\n".join(lines) + "\n"


def generate_and_save_report(
    db: Session,
    user: User,
    dataset: Dataset,
    title: Optional[str] = None,
    report_format: str = "markdown",
    version_id: Optional[uuid.UUID] = None,
    model_run_id: Optional[uuid.UUID] = None,
    forecast_id: Optional[uuid.UUID] = None,
    storage: Optional[StorageService] = None,
) -> Report:
    storage_svc = storage or StorageService()
    version, quality_res, col_profiles = get_or_compute_profile(
        db, dataset, version_id=version_id
    )

    run: Optional[ModelRun] = None
    if model_run_id is not None:
        run = get_owned_record(
            db=db,
            model_cls=ModelRun,
            record_id=model_run_id,
            user_id=user.id,
            dataset_id=dataset.id,
            detail="Model run not found.",
        )
    else:
        run = (
            db.query(ModelRun)
            .filter(
                ModelRun.user_id == user.id,
                ModelRun.dataset_id == dataset.id,
                ModelRun.status == "completed",
            )
            .order_by(ModelRun.created_at.desc())
            .first()
        )

    forecast: Optional[Forecast] = None
    if forecast_id is not None:
        forecast = get_owned_record(
            db=db,
            model_cls=Forecast,
            record_id=forecast_id,
            user_id=user.id,
            dataset_id=dataset.id,
            detail="Forecast not found.",
        )
    else:
        forecast = (
            db.query(Forecast)
            .filter(Forecast.user_id == user.id, Forecast.dataset_id == dataset.id)
            .order_by(Forecast.created_at.desc())
            .first()
        )

    metrics_rows: List[ModelMetric] = []
    best_metric_row: Optional[ModelMetric] = None
    if run is not None:
        metrics_rows = (
            db.query(ModelMetric)
            .filter(ModelMetric.model_run_id == run.id)
            .order_by(ModelMetric.is_best.desc(), ModelMetric.is_baseline.asc())
            .all()
        )
        best_metric_row = next((m for m in metrics_rows if m.is_best), None)

    summary = quality_res.profile_summary_json
    report_title = (title or "").strip() or f"DataPulse Analytics Report — {dataset.name}"
    potential_gain = round(max(0.0, 100.0 - float(quality_res.quality_score)), 2)
    target_score = round(
        min(
            100.0,
            float(quality_res.quality_score)
            + sum(float(d.get("penalty", 0.0)) for d in (quality_res.deductions_json or [])),
        ),
        2,
    )

    exec_parts = [
        f"Your dataset '{dataset.name}' contains {summary['row_count']} rows and {summary['column_count']} columns, "
        f"with a Data Quality Score of {quality_res.quality_score}/100 ({_quality_label(quality_res.quality_score).lower()})."
    ]
    if potential_gain > 0:
        exec_parts.append(
            f"Cleaning the flagged issues on the Data Quality page can improve this file by up to +{potential_gain} points (to {target_score}/100)."
        )
    if run is not None and best_metric_row is not None:
        metric_name = _METRIC_LABELS.get(run.selection_metric, run.selection_metric)
        best_val = best_metric_row.test_metrics_json.get(run.selection_metric)
        exec_parts.append(
            f"When predicting '{run.target_column or 'segments'}', {best_metric_row.model_name} achieved the strongest results "
            f"({metric_name}: {best_val})."
        )
    if forecast is not None:
        wm = forecast.backtest_metrics_json.get("winner_metrics", {})
        exec_parts.append(
            f"For '{forecast.target_column}', historical values show a {forecast.diagnostics_json.get('trend_direction')} trend; "
            f"the {forecast.model_used} forecast model achieved a typical backtest error (RMSE) of {wm.get('rmse')}."
        )

    recommendations: List[str] = []
    if potential_gain > 0:
        action_list = [
            f"{_RULE_LABELS.get(d['rule'], d['rule'])} (+{d['penalty']} pts): {_RULE_IMPROVEMENT_STEPS.get(d['rule'], '')}"
            for d in (quality_res.deductions_json or [])
        ]
        recommendations.append(
            f"To improve your data score by up to +{potential_gain} points (from {quality_res.quality_score} to {target_score}/100): "
            + " ".join(action_list)
        )
    if best_metric_row is not None and best_metric_row.feature_importance_json:
        top_feat = best_metric_row.feature_importance_json[0]
        recommendations.append(
            f"Pay close attention to '{top_feat['feature']}', which carried {top_feat['importance_pct']}% of the predictive weight in {best_metric_row.model_name}; "
            "test changes carefully to confirm whether it directly causes the outcome."
        )
    if forecast is not None:
        recommendations.append(
            f"Prepare staffing, budget, or inventory for a {forecast.diagnostics_json.get('trend_direction')} trend in '{forecast.target_column}', "
            "keeping backtest error margins in mind."
        )
    if not recommendations:
        recommendations.append(
            "Your dataset is already clean (100/100). Run ML Model Arena or Forecasting on your key business metric to generate predictions and future projections."
        )

    limitations = [
        "All findings reflect only the currently active dataset version and cannot capture unrecorded business factors.",
        "Correlations and feature importance show which inputs move together or help predict outcomes — they do not prove cause and effect.",
        "Forecasts assume future business behavior stays broadly consistent with historical trends.",
    ]

    structured_payload = {
        "title": report_title,
        "executive_summary": " ".join(exec_parts),
        "dataset_overview": {
            "name": dataset.name,
            "original_filename": dataset.original_filename,
            "version_number": version.version_number,
            "version_type": version.version_type,
            "row_count": summary["row_count"],
            "column_count": summary["column_count"],
            "numeric_columns": summary.get("numeric_columns", 0),
            "categorical_columns": summary.get("categorical_columns", 0),
            "datetime_columns": summary.get("datetime_columns", 0),
            "text_columns": summary.get("text_columns", 0),
            "constant_columns": summary.get("constant_columns", 0),
        },
        "data_quality": {
            "quality_score": quality_res.quality_score,
            "duplicate_row_count": quality_res.duplicate_row_count,
            "overall_missing_pct": summary["overall_missing_pct"],
            "deductions": quality_res.deductions_json,
        },
        "improvement_plan": {
            "current_score": quality_res.quality_score,
            "potential_gain": potential_gain,
            "target_score": target_score,
        },
        "descriptive_statistics": col_profiles,
        "trends_and_correlations": {
            "top_correlations": quality_res.correlation_json.get("top_pairs", []),
        },
        "ml_comparison": {
            "available": run is not None,
            "task_type": run.task_type if run else None,
            "target_column": run.target_column if run else None,
            "selection_metric": run.selection_metric if run else None,
            "leaderboard": [
                {
                    "model_name": m.model_name,
                    "test_metrics": m.test_metrics_json,
                    "cv_metrics": m.cv_metrics_json,
                    "training_time_ms": m.training_time_ms,
                }
                for m in metrics_rows
            ],
        },
        "best_model": {
            "available": best_metric_row is not None,
            "model_name": best_metric_row.model_name if best_metric_row else None,
            "test_metrics": best_metric_row.test_metrics_json if best_metric_row else None,
            "limitations": best_metric_row.limitations_text if best_metric_row else None,
        },
        "forecast_results": {
            "available": forecast is not None,
            "model_used": forecast.model_used if forecast else None,
            "detected_frequency": forecast.detected_frequency if forecast else None,
            "horizon": forecast.horizon if forecast else None,
            "trend_direction": forecast.diagnostics_json.get("trend_direction") if forecast else None,
            "backtest_metrics": forecast.backtest_metrics_json.get("winner_metrics") if forecast else None,
            "future_points": [p for p in forecast.series_json if p["kind"] == "forecast"] if forecast else [],
        },
        "feature_importance": {
            "available": bool(best_metric_row and best_metric_row.feature_importance_json),
            "causation_note": CAUSATION_NOTE,
            "items": best_metric_row.feature_importance_json if best_metric_row else [],
        },
        "business_recommendations": recommendations,
        "limitations_and_assumptions": limitations,
    }

    plain_english_md = _render_markdown(structured_payload)
    if report_format == "json":
        rendered_for_factuality = json.dumps(structured_payload, indent=2)
        file_bytes = rendered_for_factuality.encode("utf-8")
        ext = "json"
    elif report_format == "pdf":
        rendered_for_factuality = plain_english_md
        file_bytes = render_markdown_to_pdf(report_title, plain_english_md)
        ext = "pdf"
    else:
        rendered_for_factuality = plain_english_md
        file_bytes = plain_english_md.encode("utf-8")
        ext = "md"

    expected_numbers: Dict[str, Any] = {
        "row_count": summary["row_count"],
        "column_count": summary["column_count"],
        "quality_score": quality_res.quality_score,
        "duplicate_row_count": quality_res.duplicate_row_count,
    }
    if run is not None and best_metric_row is not None:
        expected_numbers["best_model_metric"] = best_metric_row.test_metrics_json.get(run.selection_metric)
    if forecast is not None:
        expected_numbers["forecast_rmse"] = forecast.backtest_metrics_json.get("winner_metrics", {}).get("rmse")

    factuality = verify_report_factuality(rendered_for_factuality, expected_numbers)
    storage_key = storage_svc.save_bytes(
        user.id, ext, file_bytes, category="reports"
    )

    report = Report(
        user_id=user.id,
        dataset_id=dataset.id,
        model_run_id=run.id if run else None,
        forecast_id=forecast.id if forecast else None,
        title=report_title[:255],
        factuality_passed=factuality["passed"],
        factuality_report_json=factuality,
        storage_key=storage_key,
        format=report_format,
    )
    db.add(report)
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage_svc.delete_file(storage_key)
        raise
    db.refresh(report)
    return report
