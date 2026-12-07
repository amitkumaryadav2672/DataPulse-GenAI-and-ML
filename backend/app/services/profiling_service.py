import gc
import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.models.dataset import (
    DataQualityResult,
    Dataset,
    DatasetColumn,
    DatasetVersion,
)
from app.services.dataset_service import (
    compute_column_basics,
    load_dataset_dataframe,
    resolve_dataset_version,
)
from app.services.storage_service import StorageService


def _safe_round(value: Any, decimals: int = 4) -> Optional[float]:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, decimals)


def _compute_column_profile(series: pd.Series, col_name: str, total_rows: int) -> Dict[str, Any]:
    basics = compute_column_basics(series, col_name, total_rows)
    inferred_type = basics["inferred_type"]
    unique_count = basics["unique_count"]

    stats: Dict[str, Any] = {}
    non_null = series.dropna()

    if inferred_type == "numeric" and not non_null.empty:
        if pd.api.types.is_numeric_dtype(non_null):
            numeric_raw = non_null
        else:
            numeric_raw = pd.to_numeric(non_null, errors="coerce").dropna()
        inf_mask = np.isinf(numeric_raw) if not numeric_raw.empty else None
        inf_count = int(inf_mask.sum()) if inf_mask is not None else 0
        numeric_vals = (
            numeric_raw[~inf_mask] if inf_count > 0 and inf_mask is not None else numeric_raw
        )
        if not numeric_vals.empty:
            q1 = float(numeric_vals.quantile(0.25))
            q3 = float(numeric_vals.quantile(0.75))
            iqr = q3 - q1
            if iqr > 0:
                lower_fence = q1 - 1.5 * iqr
                upper_fence = q3 + 1.5 * iqr
                outlier_mask = (numeric_vals < lower_fence) | (numeric_vals > upper_fence)
                outlier_count = int(outlier_mask.sum())
            else:
                lower_fence = q1
                upper_fence = q3
                outlier_count = 0

            negative_count = int((numeric_vals < 0).sum())
            hist_bins: List[Dict[str, Any]] = []
            try:
                counts, edges = np.histogram(
                    numeric_vals.to_numpy(dtype=float),
                    bins=min(8, max(1, min(int(unique_count), len(numeric_vals)))),
                )
                for idx in range(len(counts)):
                    lo = _safe_round(edges[idx], 2)
                    hi = _safe_round(edges[idx + 1], 2)
                    hist_bins.append({"range": f"{lo} to {hi}", "count": int(counts[idx])})
            except Exception:
                hist_bins = []
            skew_val = (
                _safe_round(numeric_vals.skew()) if len(numeric_vals) >= 3 else None
            )
            stats = {
                "min": _safe_round(numeric_vals.min()),
                "max": _safe_round(numeric_vals.max()),
                "mean": _safe_round(numeric_vals.mean()),
                "median": _safe_round(numeric_vals.median()),
                "std": _safe_round(numeric_vals.std(ddof=1)) if len(numeric_vals) > 1 else 0.0,
                "q1": _safe_round(q1),
                "q3": _safe_round(q3),
                "iqr": _safe_round(iqr),
                "lower_fence": _safe_round(lower_fence),
                "upper_fence": _safe_round(upper_fence),
                "outlier_count": outlier_count,
                "outlier_pct": round((outlier_count / max(len(numeric_vals), 1)) * 100.0, 2),
                "infinite_count": inf_count,
                "negative_count": negative_count,
                "skew": skew_val,
                "histogram": hist_bins,
            }
        elif inf_count > 0:
            stats = {"infinite_count": inf_count}

    elif inferred_type == "datetime" and not non_null.empty:
        parsed_all = pd.to_datetime(non_null, errors="coerce", format="mixed")
        invalid_date_count = int(parsed_all.isna().sum())
        parsed = parsed_all.dropna()
        if not parsed.empty:
            min_dt = parsed.min()
            max_dt = parsed.max()
            stats = {
                "min_date": min_dt.isoformat(),
                "max_date": max_dt.isoformat(),
                "span_days": int((max_dt - min_dt).days),
                "invalid_date_count": invalid_date_count,
            }

    else:
        if not non_null.empty:
            vc_all = non_null.astype(str).value_counts()
            vc = vc_all.head(5)
            raw_unique = int(len(vc_all))
            norm_unique = (
                int(vc_all.index.to_series().str.strip().str.lower().nunique())
                if raw_unique > 0
                else 0
            )
            inconsistent_variants = max(0, raw_unique - norm_unique)
            high_cardinality = (
                inferred_type == "categorical"
                and unique_count > 50
                and (unique_count / max(len(non_null), 1)) > 0.5
            )
            stats = {
                "top_values": [
                    {"value": str(k), "count": int(v)} for k, v in vc.items()
                ],
                "inconsistent_variants": inconsistent_variants,
                "is_high_cardinality": high_cardinality,
            }

    return {
        **basics,
        "stats": stats,
    }


def _compute_correlations(
    df: pd.DataFrame, column_profiles: List[Dict[str, Any]]
) -> Dict[str, Any]:
    numeric_cols = [
        c["column_name"]
        for c in column_profiles
        if c["inferred_type"] == "numeric"
        and not c["is_constant"]
        and not c["is_potential_id"]
    ][:15]

    if len(numeric_cols) < 2:
        return {"columns": numeric_cols, "matrix": {}, "top_pairs": []}

    num_frame = df[numeric_cols]
    non_num = [c for c in numeric_cols if not pd.api.types.is_numeric_dtype(num_frame[c])]
    if non_num:
        num_frame = num_frame.copy()
        for c in non_num:
            num_frame[c] = pd.to_numeric(num_frame[c], errors="coerce")
    corr_df = num_frame.corr(method="pearson")
    matrix: Dict[str, Dict[str, Optional[float]]] = {}
    top_pairs: List[Dict[str, Any]] = []

    for i, col_a in enumerate(numeric_cols):
        matrix[col_a] = {}
        for j, col_b in enumerate(numeric_cols):
            val = _safe_round(corr_df.loc[col_a, col_b], 4)
            matrix[col_a][col_b] = val
            if j > i and val is not None:
                top_pairs.append(
                    {
                        "column_a": col_a,
                        "column_b": col_b,
                        "correlation": val,
                        "abs_correlation": round(abs(val), 4),
                    }
                )

    top_pairs.sort(key=lambda item: item["abs_correlation"], reverse=True)
    return {
        "columns": numeric_cols,
        "matrix": matrix,
        "top_pairs": top_pairs[:10],
    }


def compute_quality_score(
    df: pd.DataFrame, column_profiles: List[Dict[str, Any]]
) -> Tuple[float, int, List[Dict[str, Any]]]:
    """Calculate a deterministic 0-100 Data Quality Score with rule-by-rule deductions.

    Documented scoring rules (starting from 100.0):
    1. Overall missing cells: -0.8 pts per 1% overall missingness (max -35.0).
    2. Severe column missingness (>30% missing): -5.0 pts per column (max -15.0).
    3. Duplicate rows: -0.8 pts per 1% duplicate rows (max -20.0).
    4. Constant (zero-variance) columns: -3.0 pts per constant column (max -15.0).
    5. Statistical outliers (IQR method across numeric cols): -0.5 pts per 1% avg outlier rate (max -15.0).
    """
    total_rows = max(int(len(df)), 1)
    total_cols = max(int(len(df.columns)), 1)
    total_cells = total_rows * total_cols

    deductions: List[Dict[str, Any]] = []
    score = 100.0

    # 1. Missing values
    total_missing = (
        sum(int(c.get("missing_count", 0)) for c in column_profiles)
        if column_profiles
        else int(df.isna().sum().sum())
    )
    overall_missing_pct = (total_missing / total_cells) * 100.0
    if overall_missing_pct > 0:
        penalty = round(min(35.0, overall_missing_pct * 0.8), 2)
        if penalty > 0:
            score -= penalty
            deductions.append(
                {
                    "rule": "missing_values",
                    "target": "dataset",
                    "penalty": penalty,
                    "reason": (
                        f"{total_missing} missing cell(s) ({overall_missing_pct:.2f}% of dataset) "
                        "deducted 0.8 pts per 1% missingness (max 35 pts)."
                    ),
                }
            )

    # 2. Severe column missingness (>30%)
    severe_cols = [c["column_name"] for c in column_profiles if c["missing_pct"] > 30.0]
    if severe_cols:
        penalty = round(min(15.0, len(severe_cols) * 5.0), 2)
        score -= penalty
        deductions.append(
            {
                "rule": "severe_column_missingness",
                "target": ", ".join(severe_cols[:5]),
                "penalty": penalty,
                "reason": (
                    f"{len(severe_cols)} column(s) have >30% missing values "
                    "(-5 pts each, max 15 pts)."
                ),
            }
        )

    # 3. Duplicate rows
    duplicate_count = int(df.duplicated().sum())
    duplicate_pct = (duplicate_count / total_rows) * 100.0
    if duplicate_count > 0:
        penalty = round(min(20.0, max(0.5, duplicate_pct * 0.8)), 2)
        score -= penalty
        deductions.append(
            {
                "rule": "duplicate_rows",
                "target": "rows",
                "penalty": penalty,
                "reason": (
                    f"{duplicate_count} duplicate row(s) ({duplicate_pct:.2f}% of rows) "
                    "deducted 0.8 pts per 1% duplicates (max 20 pts)."
                ),
            }
        )

    # 4. Constant columns
    constant_cols = [c["column_name"] for c in column_profiles if c["is_constant"]]
    if constant_cols:
        penalty = round(min(15.0, len(constant_cols) * 3.0), 2)
        score -= penalty
        deductions.append(
            {
                "rule": "constant_columns",
                "target": ", ".join(constant_cols[:5]),
                "penalty": penalty,
                "reason": (
                    f"{len(constant_cols)} constant/zero-variance column(s) add no predictive signal "
                    "(-3 pts each, max 15 pts)."
                ),
            }
        )

    # 5. Statistical outliers
    outlier_rates = [
        c["stats"]["outlier_pct"]
        for c in column_profiles
        if c["inferred_type"] == "numeric"
        and not c["is_potential_id"]
        and "outlier_pct" in c["stats"]
    ]
    if outlier_rates:
        avg_outlier_pct = float(np.mean(outlier_rates))
        if avg_outlier_pct > 0:
            penalty = round(min(15.0, avg_outlier_pct * 0.5), 2)
            if penalty > 0:
                score -= penalty
                deductions.append(
                    {
                        "rule": "statistical_outliers",
                        "target": "numeric_columns",
                        "penalty": penalty,
                    "reason": (
                        f"Average IQR outlier rate across numeric columns is {avg_outlier_pct:.2f}% "
                        "(-0.5 pts per 1%, max 15 pts)."
                    ),
                }
            )

    # 6. Invalid dates inside datetime columns
    invalid_date_cols = [
        c["column_name"]
        for c in column_profiles
        if c["stats"].get("invalid_date_count", 0) > 0
    ]
    if invalid_date_cols:
        penalty = round(min(10.0, len(invalid_date_cols) * 3.0), 2)
        score -= penalty
        deductions.append(
            {
                "rule": "invalid_dates",
                "target": ", ".join(invalid_date_cols[:5]),
                "penalty": penalty,
                "reason": (
                    f"{len(invalid_date_cols)} date column(s) contain unparseable date strings "
                    "(-3 pts per column, max 10 pts)."
                ),
            }
        )

    # 7. Inconsistent categorical casing / whitespace variants
    inconsistent_cat_cols = [
        c["column_name"]
        for c in column_profiles
        if c["stats"].get("inconsistent_variants", 0) > 0
    ]
    if inconsistent_cat_cols:
        penalty = round(min(10.0, len(inconsistent_cat_cols) * 2.5), 2)
        score -= penalty
        deductions.append(
            {
                "rule": "inconsistent_categories",
                "target": ", ".join(inconsistent_cat_cols[:5]),
                "penalty": penalty,
                "reason": (
                    f"{len(inconsistent_cat_cols)} categorical column(s) contain case/whitespace "
                    "inconsistencies (e.g., 'North' vs 'north ') (-2.5 pts per column, max 10 pts)."
                ),
            }
        )

    # 8. Non-finite (+/-inf) numeric anomalies
    inf_cols = [
        c["column_name"]
        for c in column_profiles
        if c["stats"].get("infinite_count", 0) > 0
    ]
    if inf_cols:
        penalty = round(min(10.0, len(inf_cols) * 5.0), 2)
        score -= penalty
        deductions.append(
            {
                "rule": "non_finite_numeric_values",
                "target": ", ".join(inf_cols[:5]),
                "penalty": penalty,
                "reason": (
                    f"{len(inf_cols)} numeric column(s) contain +/-Inf values (-5 pts each, max 10 pts)."
                ),
            }
        )

    final_score = round(max(0.0, min(100.0, score)), 2)
    return final_score, duplicate_count, deductions


def _build_recommendations(
    total_rows: int, column_profiles: List[Dict[str, Any]]
) -> Dict[str, Any]:
    numeric_cols = [
        c
        for c in column_profiles
        if c["inferred_type"] == "numeric"
        and not c["is_constant"]
        and not c["is_potential_id"]
    ]
    categorical_cols = [
        c
        for c in column_profiles
        if c["inferred_type"] in {"categorical", "boolean"}
        and not c["is_constant"]
        and not c["is_potential_id"]
        and 2 <= c["unique_count"] <= 20
    ]
    date_cols = [
        c
        for c in column_profiles
        if c["inferred_type"] == "datetime" and not c["is_constant"]
    ]

    ml_tasks: List[Dict[str, Any]] = []

    # Regression candidates
    continuous_targets = [c for c in numeric_cols if c["unique_count"] > 10]
    if continuous_targets and total_rows >= 20:
        ml_tasks.append(
            {
                "task_type": "regression",
                "recommended_target": continuous_targets[-1]["column_name"],
                "candidate_targets": [c["column_name"] for c in continuous_targets],
                "reason": (
                    f"Continuous numeric column(s) available ({', '.join(c['column_name'] for c in continuous_targets[:3])})."
                ),
            }
        )

    # Classification candidates
    binary_numeric_targets = [c for c in numeric_cols if c["unique_count"] == 2]
    class_targets = categorical_cols + binary_numeric_targets
    if class_targets and total_rows >= 20:
        ml_tasks.append(
            {
                "task_type": "classification",
                "recommended_target": class_targets[-1]["column_name"],
                "candidate_targets": [c["column_name"] for c in class_targets[:5]],
                "reason": (
                    f"Discrete class column(s) with 2–20 categories detected ({', '.join(c['column_name'] for c in class_targets[:3])})."
                ),
            }
        )

    # Clustering candidate
    if len(numeric_cols) >= 2 and total_rows >= 10:
        ml_tasks.append(
            {
                "task_type": "clustering",
                "recommended_target": None,
                "candidate_targets": [],
                "reason": (
                    f"{len(numeric_cols)} numeric feature columns are suitable for K-Means segmentation."
                ),
            }
        )

    # Forecasting candidate
    forecasting_ready = bool(date_cols and numeric_cols and total_rows >= 12)
    forecast_recommendation = None
    if forecasting_ready:
        forecast_recommendation = {
            "ready": True,
            "date_column": date_cols[0]["column_name"],
            "target_column": numeric_cols[0]["column_name"],
            "reason": (
                f"Date column '{date_cols[0]['column_name']}' and numeric target "
                f"'{numeric_cols[0]['column_name']}' can be used for time-series forecasting."
            ),
        }
    else:
        forecast_recommendation = {
            "ready": False,
            "date_column": date_cols[0]["column_name"] if date_cols else None,
            "target_column": numeric_cols[0]["column_name"] if numeric_cols else None,
            "reason": (
                "Forecasting requires at least one valid date column, one numeric target column, "
                "and at least 12 observations."
            ),
        }

    # Suggested business questions generated strictly from detected columns
    suggested_questions: List[str] = []
    if categorical_cols and numeric_cols:
        cat_name = categorical_cols[0]["column_name"]
        num_name = numeric_cols[0]["column_name"]
        suggested_questions.append(
            f"Which {cat_name} generated the highest total {num_name}?"
        )
        suggested_questions.append(
            f"Which {cat_name} has the lowest average {num_name}?"
        )
    if date_cols and numeric_cols:
        num_name = numeric_cols[0]["column_name"]
        suggested_questions.append(
            f"What is the trend of {num_name} over time based on {date_cols[0]['column_name']}?"
        )
    if len(numeric_cols) >= 2:
        suggested_questions.append(
            f"How strongly correlated are {numeric_cols[0]['column_name']} and {numeric_cols[1]['column_name']}?"
        )
    if not suggested_questions:
        suggested_questions.append("What are the key summary statistics and data quality issues in this dataset?")

    return {
        "ml_tasks": ml_tasks,
        "forecasting": forecast_recommendation,
        "suggested_questions": suggested_questions[:5],
    }


def analyze_dataframe_profile(df: pd.DataFrame) -> Dict[str, Any]:
    """Run full statistical profiling, quality scoring, correlations, and recommendations on a DataFrame."""
    total_rows = int(len(df))
    total_cols = int(len(df.columns))
    column_profiles = [
        _compute_column_profile(df[col], str(col), total_rows) for col in df.columns
    ]
    quality_score, duplicate_count, deductions = compute_quality_score(
        df, column_profiles
    )
    correlations = _compute_correlations(df, column_profiles)
    if total_rows >= 50_000:
        gc.collect()
    recommendations = _build_recommendations(total_rows, column_profiles)

    total_missing = sum(int(c.get("missing_count", 0)) for c in column_profiles)
    overall_missing_pct = round(
        (total_missing / max(total_rows * max(total_cols, 1), 1)) * 100.0, 2
    )

    column_issues: List[Dict[str, Any]] = []
    if duplicate_count > 0:
        column_issues.append(
            {
                "column": "Dataset Rows",
                "issue_type": "Duplicate Rows",
                "severity": "high",
                "count": duplicate_count,
                "detail": f"{duplicate_count:,} duplicate row(s) detected",
            }
        )
    for col_prof in column_profiles:
        c_name = col_prof["column_name"]
        c_stats = col_prof.get("stats") or {}
        if col_prof["missing_count"] > 0:
            column_issues.append(
                {
                    "column": c_name,
                    "issue_type": "Missing Values",
                    "severity": "high" if col_prof["missing_pct"] > 30.0 else "medium",
                    "count": col_prof["missing_count"],
                    "detail": f"{col_prof['missing_count']:,} empty value(s) ({col_prof['missing_pct']}%)",
                }
            )
        if c_stats.get("outlier_count", 0) > 0:
            column_issues.append(
                {
                    "column": c_name,
                    "issue_type": "Extreme Outliers",
                    "severity": "medium",
                    "count": int(c_stats["outlier_count"]),
                    "detail": f"{c_stats['outlier_count']:,} extreme value(s) ({c_stats.get('outlier_pct', 0)}%)",
                }
            )
        if c_stats.get("inconsistent_variants", 0) > 0:
            column_issues.append(
                {
                    "column": c_name,
                    "issue_type": "Inconsistent Casing",
                    "severity": "medium",
                    "count": int(c_stats["inconsistent_variants"]),
                    "detail": f"{c_stats['inconsistent_variants']} casing/spacing variant(s)",
                }
            )
        if c_stats.get("invalid_date_count", 0) > 0:
            column_issues.append(
                {
                    "column": c_name,
                    "issue_type": "Invalid Dates",
                    "severity": "high",
                    "count": int(c_stats["invalid_date_count"]),
                    "detail": f"{c_stats['invalid_date_count']:,} unreadable date(s)",
                }
            )
        if col_prof["is_constant"]:
            column_issues.append(
                {
                    "column": c_name,
                    "issue_type": "Constant Column",
                    "severity": "low",
                    "count": total_rows,
                    "detail": "Same value in every row",
                }
            )

    summary = {
        "row_count": total_rows,
        "column_count": total_cols,
        "total_missing_cells": total_missing,
        "overall_missing_pct": overall_missing_pct,
        "duplicate_row_count": duplicate_count,
        "duplicate_row_pct": round((duplicate_count / max(total_rows, 1)) * 100.0, 2),
        "numeric_columns": sum(1 for c in column_profiles if c["inferred_type"] == "numeric"),
        "categorical_columns": sum(1 for c in column_profiles if c["inferred_type"] in {"categorical", "boolean"}),
        "datetime_columns": sum(1 for c in column_profiles if c["inferred_type"] == "datetime"),
        "text_columns": sum(1 for c in column_profiles if c["inferred_type"] == "text"),
        "constant_columns": sum(1 for c in column_profiles if c["is_constant"]),
        "column_issues": column_issues[:24],
    }

    return {
        "summary": summary,
        "columns": column_profiles,
        "quality_score": quality_score,
        "duplicate_row_count": duplicate_count,
        "deductions": deductions,
        "correlations": correlations,
        "recommendations": recommendations,
    }


def get_or_compute_profile(
    db: Session,
    dataset: Dataset,
    version_id: Any = None,
    refresh: bool = False,
    storage: StorageService | None = None,
) -> Tuple[DatasetVersion, DataQualityResult, List[Dict[str, Any]]]:
    """Return stored or freshly computed profile & quality results for a dataset version."""
    version = resolve_dataset_version(db, dataset, version_id=version_id)

    existing = None
    if not refresh:
        existing = (
            db.query(DataQualityResult)
            .filter(
                DataQualityResult.dataset_id == dataset.id,
                DataQualityResult.version_id == version.id,
            )
            .order_by(DataQualityResult.created_at.desc())
            .first()
        )

    if existing is not None:
        if existing.columns_profile_json is not None:
            return version, existing, existing.columns_profile_json
        df = load_dataset_dataframe(dataset, storage=storage, version=version)
        cols = [
            _compute_column_profile(df[col], str(col), int(len(df)))
            for col in df.columns
        ]
        existing.columns_profile_json = cols
        db.commit()
        return version, existing, cols

    df = load_dataset_dataframe(dataset, storage=storage, version=version)
    computed = analyze_dataframe_profile(df)

    # Update DatasetColumn stats_json if profiling the active version
    if version.is_active:
        existing_cols = {
            c.column_name: c
            for c in db.query(DatasetColumn)
            .filter(DatasetColumn.dataset_id == dataset.id)
            .all()
        }
        for col_prof in computed["columns"]:
            col_obj = existing_cols.get(col_prof["column_name"])
            if col_obj is not None:
                col_obj.inferred_type = col_prof["inferred_type"]
                col_obj.missing_count = col_prof["missing_count"]
                col_obj.missing_pct = col_prof["missing_pct"]
                col_obj.unique_count = col_prof["unique_count"]
                col_obj.is_constant = col_prof["is_constant"]
                col_obj.is_potential_id = col_prof["is_potential_id"]
                col_obj.stats_json = col_prof["stats"]

        if dataset.status == "uploaded":
            dataset.status = "profiled"

    result = DataQualityResult(
        dataset_id=dataset.id,
        version_id=version.id,
        quality_score=computed["quality_score"],
        duplicate_row_count=computed["duplicate_row_count"],
        deductions_json=computed["deductions"],
        correlation_json=computed["correlations"],
        recommendations_json=computed["recommendations"],
        profile_summary_json=computed["summary"],
        columns_profile_json=computed["columns"],
    )
    db.add(result)
    db.commit()
    db.refresh(result)

    return version, result, computed["columns"]
