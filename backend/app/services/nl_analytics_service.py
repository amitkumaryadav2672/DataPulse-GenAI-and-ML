import json
import re
import time
import uuid
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.analytics import AnalyticsQuery
from app.models.dataset import Dataset
from app.models.user import User
from app.schemas.analytics import AnalyticalPlan
from app.services import gemini_service
from app.services.dataset_service import (
    dataframe_preview_rows,
    load_dataset_dataframe,
)
from app.services.profiling_service import get_or_compute_profile
from app.services.workbench_service import run_groupby_analysis, run_trend_analysis

_UNSAFE_PATTERNS = ("__import__", "exec(", "eval(", "os.system", "subprocess", "drop table", "select * from")


def contains_unsafe_text(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    low = value.lower()
    return any(pat in low for pat in _UNSAFE_PATTERNS)


def apply_filters(df: pd.DataFrame, filters: List[Any], valid_columns: set[str]) -> pd.DataFrame:
    working = df.copy()
    for f in filters:
        if f.column not in valid_columns:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Filter column '{f.column}' does not exist in this dataset.",
            )
        col = working[f.column]
        val = f.value
        if f.operator == "eq":
            working = working[col.astype(str) == str(val)] if not pd.api.types.is_numeric_dtype(col) else working[col == float(val)]
        elif f.operator == "neq":
            working = working[col.astype(str) != str(val)] if not pd.api.types.is_numeric_dtype(col) else working[col != float(val)]
        elif f.operator in {"gt", "gte", "lt", "lte"}:
            num_col = pd.to_numeric(col, errors="coerce")
            try:
                num_val = float(val)
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Numeric comparison filter requires a numeric value for '{f.column}'.",
                ) from exc
            if f.operator == "gt":
                working = working[num_col > num_val]
            elif f.operator == "gte":
                working = working[num_col >= num_val]
            elif f.operator == "lt":
                working = working[num_col < num_val]
            else:
                working = working[num_col <= num_val]
        elif f.operator == "contains":
            working = working[col.astype(str).str.contains(str(val), case=False, na=False, regex=False)]
    return working


def verify_explanation_numbers(explanation: str, result_payload: Dict[str, Any]) -> bool:
    """Verify AI explanation does not introduce unverified numbers absent from Python results."""
    serialized = json.dumps(result_payload, default=str)
    allowed_nums = {
        float(tok.replace(",", ""))
        for tok in re.findall(r"-?\d+(?:,\d{3})*(?:\.\d+)?", serialized)
    }
    allowed_nums.add(float(len(result_payload.get("rows", []))))

    # Check numeric tokens in explanation (ignore standalone small 1-digit prose counts like '2 groups')
    for tok in re.findall(r"-?\d+(?:,\d{3})*(?:\.\d+)?", explanation):
        val = float(tok.replace(",", ""))
        if abs(val) < 10 and "." not in tok:
            continue
        if not any(abs(val - ref) <= max(0.01, abs(ref) * 0.01) for ref in allowed_nums):
            return False
    return True


def build_deterministic_summary(question: str, result_payload: Dict[str, Any]) -> str:
    op = result_payload.get("operation")
    rows = result_payload.get("rows", [])
    if op == "groupby_agg" and rows:
        top = rows[0]
        return (
            f"Based on your dataset, the top group is '{top['label']}' with "
            f"{result_payload.get('metric')} ({result_payload.get('aggregation')}) = {top['value']}."
        )
    if op == "trend" and rows:
        first, last = rows[0], rows[-1]
        return (
            f"Across {len(rows)} periods ({first['label']} to {last['label']}), "
            f"{result_payload.get('metric')} moved from {first['value']} to {last['value']}."
        )
    if op == "summary_stats" and rows:
        return f"Computed summary statistics for {len(rows)} column(s) from the active dataset."
    if op == "forecast_hint":
        return (
            "Your dataset contains suitable date and numeric columns for forecasting. "
            "Open the Forecasting page to run chronological backtesting and Statsmodels projections."
        )
    return f"Calculated {len(rows)} verified result row(s) for: {question}"


def ask_analytics_question(
    db: Session,
    user: User,
    dataset: Dataset,
    question: str,
    previous_question: Optional[str] = None,
    version_id: Optional[uuid.UUID] = None,
) -> AnalyticsQuery:
    t0 = time.perf_counter()
    version, quality_res, col_profiles = get_or_compute_profile(
        db, dataset, version_id=version_id
    )
    valid_columns = {str(c["column_name"]) for c in col_profiles}

    # 1. Ask Gemini for structured analytical request
    try:
        raw_plan = gemini_service.interpret_analytics_question(
            question=question,
            schema_columns=col_profiles,
            previous_question=previous_question,
        )
    except gemini_service.GeminiServiceError as exc:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        record = AnalyticsQuery(
            user_id=user.id,
            dataset_id=dataset.id,
            version_id=version.id,
            question=question,
            parsed_intent_json=None,
            status="error",
            result_json=None,
            explanation=str(exc.detail),
            response_time_ms=elapsed,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        raise

    # 2. Validate structured JSON plan strictly via Pydantic
    try:
        plan = AnalyticalPlan.model_validate(raw_plan)
    except ValidationError as exc:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        msg = "The AI produced an invalid analytical plan structure and it was rejected safely."
        record = AnalyticsQuery(
            user_id=user.id,
            dataset_id=dataset.id,
            version_id=version.id,
            question=question,
            parsed_intent_json=raw_plan,
            status="rejected",
            result_json=None,
            explanation=msg,
            response_time_ms=elapsed,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg) from exc

    # Reject any unsafe code markers echoed into plan fields
    for field_val in (plan.metric, plan.group_by, plan.date_column, plan.reason):
        if contains_unsafe_text(field_val):
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            msg = "Unsafe operation detected in analytical request and blocked."
            record = AnalyticsQuery(
                user_id=user.id,
                dataset_id=dataset.id,
                version_id=version.id,
                question=question,
                parsed_intent_json=plan.model_dump(),
                status="rejected",
                result_json=None,
                explanation=msg,
                response_time_ms=elapsed,
            )
            db.add(record)
            db.commit()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    # 3. Handle clarification or unsupported intents cleanly
    if plan.intent == "clarification":
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        msg = plan.clarification_question or "Could you clarify which column or metric you would like analyzed?"
        record = AnalyticsQuery(
            user_id=user.id,
            dataset_id=dataset.id,
            version_id=version.id,
            question=question,
            parsed_intent_json=plan.model_dump(),
            status="clarification_needed",
            result_json=None,
            explanation=msg,
            response_time_ms=elapsed,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    if plan.intent == "unsupported" or plan.operation is None:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        msg = plan.reason or "This dataset or question is not supported by the available analytical operations."
        record = AnalyticsQuery(
            user_id=user.id,
            dataset_id=dataset.id,
            version_id=version.id,
            question=question,
            parsed_intent_json=plan.model_dump(),
            status="unsupported",
            result_json=None,
            explanation=msg,
            response_time_ms=elapsed,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    # 4. Validate referenced columns exist in dataset before execution
    for col_ref in (plan.metric, plan.group_by, plan.date_column):
        if col_ref is not None and col_ref not in valid_columns:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            msg = (
                f"Column '{col_ref}' does not exist in this dataset. "
                f"Available columns: {', '.join(sorted(valid_columns)[:10])}."
            )
            record = AnalyticsQuery(
                user_id=user.id,
                dataset_id=dataset.id,
                version_id=version.id,
                question=question,
                parsed_intent_json=plan.model_dump(),
                status="rejected",
                result_json=None,
                explanation=msg,
                response_time_ms=elapsed,
            )
            db.add(record)
            db.commit()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    # 5. Execute validated operation strictly in Python / Pandas
    if plan.operation in {"correlation", "forecast_hint"}:
        filtered_df = pd.DataFrame()
    else:
        df = load_dataset_dataframe(dataset, version=version)
        valid_columns = {str(c) for c in df.columns}
        filtered_df = apply_filters(df, plan.filters, valid_columns)

    if plan.operation not in {"correlation", "forecast_hint"} and filtered_df.empty:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        msg = "No rows matched the requested filters in this dataset."
        record = AnalyticsQuery(
            user_id=user.id,
            dataset_id=dataset.id,
            version_id=version.id,
            question=question,
            parsed_intent_json=plan.model_dump(),
            status="completed",
            result_json={"operation": plan.operation, "chart_type": "table", "rows": []},
            explanation=msg,
            response_time_ms=elapsed,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    result_payload: Dict[str, Any]
    if plan.operation == "groupby_agg":
        if not plan.group_by or not plan.metric:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Group-by analysis requires both group_by and metric columns.",
            )
        wb = run_groupby_analysis(
            filtered_df,
            group_by=plan.group_by,
            metric=plan.metric,
            agg=plan.aggregation,
            limit=plan.limit,
        )
        rows = wb["series"]
        if plan.sort_order == "asc":
            rows = list(reversed(rows))
        result_payload = {
            "operation": "groupby_agg",
            "group_by": plan.group_by,
            "metric": plan.metric,
            "aggregation": plan.aggregation,
            "chart_type": "bar",
            "rows": rows,
        }

    elif plan.operation == "trend":
        if not plan.date_column or not plan.metric:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Trend analysis requires both date_column and metric columns.",
            )
        wb = run_trend_analysis(
            filtered_df,
            date_column=plan.date_column,
            metric=plan.metric,
            freq=plan.frequency,
            agg=plan.aggregation,
        )
        result_payload = {
            "operation": "trend",
            "date_column": plan.date_column,
            "metric": plan.metric,
            "frequency": plan.frequency,
            "aggregation": plan.aggregation,
            "chart_type": "line",
            "rows": wb["series"][-plan.limit :] if len(wb["series"]) > plan.limit else wb["series"],
        }

    elif plan.operation == "summary_stats":
        target_cols = [plan.metric] if plan.metric else [
            c["column_name"] for c in col_profiles if c["inferred_type"] == "numeric"
        ][:10]
        rows = []
        for col_name in target_cols:
            s = pd.to_numeric(filtered_df[col_name], errors="coerce").dropna()
            if not s.empty:
                rows.append(
                    {
                        "column": col_name,
                        "count": int(len(s)),
                        "min": round(float(s.min()), 4),
                        "max": round(float(s.max()), 4),
                        "mean": round(float(s.mean()), 4),
                        "median": round(float(s.median()), 4),
                    }
                )
        result_payload = {"operation": "summary_stats", "chart_type": "table", "rows": rows}

    elif plan.operation == "top_rows":
        sort_col = plan.metric or filtered_df.columns[0]
        sorted_df = filtered_df.sort_values(
            by=sort_col, ascending=(plan.sort_order == "asc"), na_position="last"
        )
        result_payload = {
            "operation": "top_rows",
            "chart_type": "table",
            "rows": dataframe_preview_rows(sorted_df, limit=plan.limit),
        }

    elif plan.operation == "correlation":
        top_pairs = quality_res.correlation_json.get("top_pairs", [])
        result_payload = {
            "operation": "correlation",
            "chart_type": "table",
            "rows": top_pairs[: plan.limit],
        }

    else:  # forecast_hint
        fc_rec = quality_res.recommendations_json.get("forecasting", {})
        result_payload = {
            "operation": "forecast_hint",
            "chart_type": "table",
            "rows": [fc_rec] if fc_rec else [],
        }

    # 6. Ask Gemini to explain ONLY the verified Python result (fallback if API fails or hallucinates numbers)
    try:
        candidate_exp = gemini_service.explain_verified_result(question, result_payload)
        if candidate_exp and verify_explanation_numbers(candidate_exp, result_payload):
            explanation = candidate_exp
        else:
            explanation = build_deterministic_summary(question, result_payload)
    except gemini_service.GeminiServiceError:
        explanation = build_deterministic_summary(question, result_payload)

    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    record = AnalyticsQuery(
        user_id=user.id,
        dataset_id=dataset.id,
        version_id=version.id,
        question=question,
        parsed_intent_json=plan.model_dump(),
        status="completed",
        result_json=result_payload,
        explanation=explanation,
        response_time_ms=elapsed,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record
