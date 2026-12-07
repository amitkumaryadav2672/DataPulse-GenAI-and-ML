from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.dataset import Dataset, DatasetVersion
from app.services.dataset_service import (
    dataframe_preview_rows,
    load_dataset_dataframe,
    resolve_dataset_version,
    sync_dataset_columns,
)
from app.services.profiling_service import (
    analyze_dataframe_profile,
    get_or_compute_profile,
)
from app.services.storage_service import StorageService


def apply_cleaning_operations(
    df: pd.DataFrame, operations: List[Dict[str, Any]]
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Apply validated cleaning steps to a copy of the DataFrame without mutating the original."""
    cleaned = df.copy()
    dropped_columns: List[str] = []
    duplicates_removed = 0
    outliers_clipped = 0

    for op in operations:
        op_type = op.get("operation")
        target_cols: Optional[List[str]] = op.get("columns")

        if target_cols:
            missing_targets = [c for c in target_cols if c not in cleaned.columns]
            if missing_targets:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown column(s) in cleaning operation: {', '.join(missing_targets)}",
                )

        if op_type == "drop_duplicates":
            before = len(cleaned)
            cleaned = cleaned.drop_duplicates()
            duplicates_removed += before - len(cleaned)

        elif op_type == "drop_constant_columns":
            const_cols = [
                c
                for c in cleaned.columns
                if cleaned[c].nunique(dropna=True) <= 1
                and (not target_cols or c in target_cols)
            ]
            if const_cols:
                cleaned = cleaned.drop(columns=const_cols)
                dropped_columns.extend([str(c) for c in const_cols])

        elif op_type == "fill_numeric_missing":
            strategy = op.get("strategy", "median")
            candidate_cols = target_cols or list(cleaned.columns)
            for col in candidate_cols:
                if col in cleaned.columns and pd.api.types.is_numeric_dtype(cleaned[col]):
                    if cleaned[col].isna().any():
                        if strategy == "mean":
                            fill_val = cleaned[col].mean()
                        elif strategy == "zero":
                            fill_val = 0
                        else:
                            fill_val = cleaned[col].median()
                        if pd.notna(fill_val):
                            cleaned[col] = cleaned[col].fillna(fill_val)

        elif op_type == "fill_categorical_missing":
            strategy = op.get("strategy", "mode")
            candidate_cols = target_cols or list(cleaned.columns)
            for col in candidate_cols:
                if col in cleaned.columns and not pd.api.types.is_numeric_dtype(cleaned[col]):
                    if cleaned[col].isna().any():
                        if strategy == "unknown":
                            cleaned[col] = cleaned[col].fillna("Unknown")
                        else:
                            modes = cleaned[col].mode(dropna=True)
                            fill_val = modes.iloc[0] if not modes.empty else "Unknown"
                            cleaned[col] = cleaned[col].fillna(fill_val)

        elif op_type == "normalize_categories":
            candidate_cols = target_cols or list(cleaned.columns)
            for col in candidate_cols:
                if col in cleaned.columns and (
                    pd.api.types.is_object_dtype(cleaned[col])
                    or pd.api.types.is_string_dtype(cleaned[col])
                ):
                    non_null_mask = cleaned[col].notna()
                    cleaned.loc[non_null_mask, col] = (
                        cleaned.loc[non_null_mask, col].astype(str).str.strip().str.title()
                    )

        elif op_type == "drop_rows_with_missing":
            subset = target_cols if target_cols else None
            cleaned = cleaned.dropna(subset=subset)

        elif op_type == "clip_outliers_iqr":
            candidate_cols = target_cols or list(cleaned.columns)
            for col in candidate_cols:
                if col in cleaned.columns and pd.api.types.is_numeric_dtype(cleaned[col]):
                    non_null = cleaned[col].dropna()
                    if len(non_null) < 4:
                        continue
                    q1 = float(non_null.quantile(0.25))
                    q3 = float(non_null.quantile(0.75))
                    iqr = q3 - q1
                    if iqr > 0:
                        low = q1 - 1.5 * iqr
                        high = q3 + 1.5 * iqr
                        clipped_mask = (cleaned[col] < low) | (cleaned[col] > high)
                        outliers_clipped += int(clipped_mask.sum())
                        cleaned[col] = cleaned[col].clip(lower=low, upper=high)

        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported cleaning operation: '{op_type}'.",
            )

    if cleaned.empty or len(cleaned.columns) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected cleaning operations would result in an empty dataset.",
        )

    cleaned = cleaned.reset_index(drop=True)
    meta = {
        "duplicates_removed": duplicates_removed,
        "dropped_columns": dropped_columns,
        "outliers_clipped": outliers_clipped,
    }
    return cleaned, meta


def preview_cleaning(
    db: Session,
    dataset: Dataset,
    operations: List[Dict[str, Any]],
    version_id: Any = None,
    storage: StorageService | None = None,
) -> Dict[str, Any]:
    """Preview the impact of cleaning operations without modifying stored files or DB state."""
    version = resolve_dataset_version(db, dataset, version_id=version_id)
    original_df = load_dataset_dataframe(dataset, storage=storage, version=version)

    before_profile = analyze_dataframe_profile(original_df)
    cleaned_df, meta = apply_cleaning_operations(original_df, operations)
    after_profile = analyze_dataframe_profile(cleaned_df)

    warnings: List[str] = []
    rows_removed = len(original_df) - len(cleaned_df)
    if len(original_df) > 0 and (rows_removed / len(original_df)) > 0.5:
        warnings.append(
            f"Selected operations remove {rows_removed} of {len(original_df)} rows (>50%). Review carefully before applying."
        )
    if after_profile["quality_score"] < 100.0 and after_profile["deductions"]:
        warnings.append(
            f"Projected quality score is {after_profile['quality_score']}/100; remaining issues: "
            + ", ".join(d["rule"] for d in after_profile["deductions"][:3])
        )

    return {
        "source_version_id": version.id,
        "source_version_number": version.version_number,
        "rows_before": int(len(original_df)),
        "rows_after": int(len(cleaned_df)),
        "cols_before": int(len(original_df.columns)),
        "cols_after": int(len(cleaned_df.columns)),
        "missing_cells_before": before_profile["summary"]["total_missing_cells"],
        "missing_cells_after": after_profile["summary"]["total_missing_cells"],
        "quality_score_before": before_profile["quality_score"],
        "quality_score_after": after_profile["quality_score"],
        "duplicates_removed": meta["duplicates_removed"],
        "dropped_columns": meta["dropped_columns"],
        "outliers_clipped": meta["outliers_clipped"],
        "warnings": warnings,
        "preview_rows": dataframe_preview_rows(cleaned_df, limit=10),
    }


def apply_cleaning_and_save_version(
    db: Session,
    dataset: Dataset,
    operations: List[Dict[str, Any]],
    version_id: Any = None,
    storage: StorageService | None = None,
) -> Dict[str, Any]:
    """Apply cleaning operations, store a new cleaned DatasetVersion, and re-profile it."""
    storage_svc = storage or StorageService()
    source_version = resolve_dataset_version(db, dataset, version_id=version_id)
    original_df = load_dataset_dataframe(dataset, storage=storage_svc, version=source_version)

    cleaned_df, meta = apply_cleaning_operations(original_df, operations)
    csv_bytes = cleaned_df.to_csv(index=False).encode("utf-8")
    new_key = storage_svc.save_bytes(dataset.user_id, "csv", csv_bytes)

    max_version = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.version_number.desc())
        .first()
    )
    next_num = (max_version.version_number + 1) if max_version else 1

    # Deactivate old active version(s) while preserving original file intact
    db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset.id).update(
        {"is_active": False}
    )

    new_version = DatasetVersion(
        dataset_id=dataset.id,
        version_number=next_num,
        version_type="cleaned",
        storage_key=new_key,
        file_format="csv",
        row_count=int(len(cleaned_df)),
        column_count=int(len(cleaned_df.columns)),
        operations_json=operations,
        is_active=True,
    )
    db.add(new_version)
    dataset.row_count = int(len(cleaned_df))
    dataset.column_count = int(len(cleaned_df.columns))
    dataset.status = "cleaned"
    sync_dataset_columns(db, dataset, cleaned_df)

    try:
        db.commit()
    except Exception:
        db.rollback()
        storage_svc.delete_file(new_key)
        raise

    db.refresh(new_version)
    _, quality_res, _ = get_or_compute_profile(
        db, dataset, version_id=new_version.id, refresh=True, storage=storage_svc
    )

    return {
        "new_version": new_version,
        "quality_score": quality_res.quality_score,
        "duplicates_removed": meta["duplicates_removed"],
        "dropped_columns": meta["dropped_columns"],
        "outliers_clipped": meta["outliers_clipped"],
    }
