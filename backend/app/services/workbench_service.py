from typing import Any, Dict, List

import pandas as pd
from fastapi import HTTPException, status

from app.core.time_utils import RESAMPLE_FREQ_MAP, format_period_label

ALLOWED_AGGS = {"sum", "mean", "median", "count", "min", "max"}


def run_groupby_analysis(
    df: pd.DataFrame,
    group_by: str,
    metric: str,
    agg: str = "sum",
    limit: int = 20,
) -> Dict[str, Any]:
    """Compute a real group-wise aggregation using Pandas."""
    if group_by not in df.columns:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Group-by column '{group_by}' does not exist in dataset.",
        )
    if metric not in df.columns:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Metric column '{metric}' does not exist in dataset.",
        )
    if agg not in ALLOWED_AGGS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported aggregation '{agg}'. Allowed: {', '.join(sorted(ALLOWED_AGGS))}.",
        )

    working = df[[group_by, metric]].copy()
    working[group_by] = working[group_by].fillna("Missing").astype(str)

    if agg != "count":
        working[metric] = pd.to_numeric(working[metric], errors="coerce")
        working = working.dropna(subset=[metric])
        if working.empty:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Metric column '{metric}' has no valid numeric values for '{agg}'.",
            )

    grouped = (
        working.groupby(group_by, as_index=False)[metric]
        .agg(agg)
        .sort_values(by=metric, ascending=False)
        .head(limit)
    )

    records: List[Dict[str, Any]] = []
    for _, row in grouped.iterrows():
        val = row[metric]
        records.append(
            {
                "label": str(row[group_by]),
                "value": round(float(val), 4) if pd.notna(val) else 0.0,
            }
        )

    return {
        "analysis_type": "groupby",
        "group_by": group_by,
        "metric": metric,
        "aggregation": agg,
        "series": records,
    }


def run_trend_analysis(
    df: pd.DataFrame,
    date_column: str,
    metric: str,
    freq: str = "M",
    agg: str = "sum",
) -> Dict[str, Any]:
    """Compute chronological time-trend aggregation using Pandas."""
    if date_column not in df.columns:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Date column '{date_column}' does not exist in dataset.",
        )
    if metric not in df.columns:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Metric column '{metric}' does not exist in dataset.",
        )
    if freq not in RESAMPLE_FREQ_MAP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Frequency must be one of D, W, M, Q, Y.",
        )
    if agg not in ALLOWED_AGGS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported aggregation '{agg}'.",
        )

    working = df[[date_column, metric]].copy()
    working["_dt"] = pd.to_datetime(working[date_column], errors="coerce", format="mixed")
    working = working.dropna(subset=["_dt"])
    if working.empty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Column '{date_column}' contains no valid parseable dates.",
        )

    if agg != "count":
        working[metric] = pd.to_numeric(working[metric], errors="coerce")
        working = working.dropna(subset=[metric])
        if working.empty:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Metric column '{metric}' has no valid numeric values.",
            )

    working = working.sort_values("_dt").set_index("_dt")
    resampler = working[metric].resample(RESAMPLE_FREQ_MAP[freq])
    resampled = (
        resampler.sum(min_count=1) if agg == "sum" else resampler.agg(agg)
    ).dropna()

    series: List[Dict[str, Any]] = [
        {
            "label": format_period_label(dt_idx, freq),
            "value": round(float(val), 4),
        }
        for dt_idx, val in resampled.items()
    ]

    return {
        "analysis_type": "trend",
        "date_column": date_column,
        "metric": metric,
        "frequency": freq,
        "aggregation": agg,
        "series": series,
    }
