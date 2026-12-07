import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_owned_dataset
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_user
from app.models.dataset import Dataset, DatasetVersion
from app.schemas.profiling import (
    CleaningApplyResponse,
    CleaningPreviewResponse,
    CleaningRequest,
    ColumnProfileResponse,
    DatasetProfileResponse,
    DatasetQualityResponse,
    DatasetVersionResponse,
    QualityDeduction,
    WorkbenchAnalyzeRequest,
)
from app.services.cleaning_service import (
    apply_cleaning_and_save_version,
    preview_cleaning,
)
from app.services.dataset_service import (
    load_dataset_dataframe,
    resolve_dataset_version,
    sync_dataset_columns,
)
from app.services.profiling_service import get_or_compute_profile
from app.services.workbench_service import run_groupby_analysis, run_trend_analysis

router = APIRouter(prefix="/datasets", tags=["Profiling & Quality"])

_compute_limit = Depends(
    rate_limit_user("compute", lambda: get_settings().COMPUTE_RATE_LIMIT_PER_MINUTE)
)


@router.get("/{dataset_id}/versions", response_model=List[DatasetVersionResponse])
def list_dataset_versions(
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> List[DatasetVersionResponse]:
    resolve_dataset_version(db, dataset)
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.version_number.asc())
        .all()
    )
    return [DatasetVersionResponse.model_validate(v) for v in versions]


@router.post(
    "/{dataset_id}/versions/{version_id}/activate",
    response_model=DatasetVersionResponse,
)
def activate_dataset_version(
    version_id: uuid.UUID,
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> DatasetVersionResponse:
    target = resolve_dataset_version(db, dataset, version_id=version_id)
    db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset.id).update(
        {"is_active": False}
    )
    target.is_active = True

    df = load_dataset_dataframe(dataset, version=target)
    dataset.row_count = target.row_count
    dataset.column_count = target.column_count
    sync_dataset_columns(db, dataset, df)
    db.commit()
    db.refresh(target)
    return DatasetVersionResponse.model_validate(target)


@router.get(
    "/{dataset_id}/profile",
    response_model=DatasetProfileResponse,
    dependencies=[_compute_limit],
)
def get_dataset_profile(
    version_id: Optional[uuid.UUID] = Query(default=None),
    refresh: bool = Query(default=False),
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> DatasetProfileResponse:
    version, quality_res, columns = get_or_compute_profile(
        db=db, dataset=dataset, version_id=version_id, refresh=refresh
    )
    versions = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.version_number.asc())
        .all()
    )
    return DatasetProfileResponse(
        dataset_id=dataset.id,
        dataset_name=dataset.name,
        version=DatasetVersionResponse.model_validate(version),
        versions=[DatasetVersionResponse.model_validate(v) for v in versions],
        summary=quality_res.profile_summary_json,
        quality_score=quality_res.quality_score,
        columns=[ColumnProfileResponse(**col) for col in columns],
        correlations=quality_res.correlation_json,
        recommendations=quality_res.recommendations_json,
    )


@router.get(
    "/{dataset_id}/quality",
    response_model=DatasetQualityResponse,
    dependencies=[_compute_limit],
)
def get_dataset_quality(
    version_id: Optional[uuid.UUID] = Query(default=None),
    refresh: bool = Query(default=False),
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> DatasetQualityResponse:
    version, quality_res, _ = get_or_compute_profile(
        db=db, dataset=dataset, version_id=version_id, refresh=refresh
    )
    return DatasetQualityResponse(
        dataset_id=dataset.id,
        dataset_name=dataset.name,
        version=DatasetVersionResponse.model_validate(version),
        quality_score=quality_res.quality_score,
        duplicate_row_count=quality_res.duplicate_row_count,
        deductions=[QualityDeduction(**d) for d in quality_res.deductions_json],
        summary=quality_res.profile_summary_json,
    )


@router.post(
    "/{dataset_id}/clean/preview",
    response_model=CleaningPreviewResponse,
    dependencies=[_compute_limit],
)
def clean_dataset_preview(
    payload: CleaningRequest,
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> CleaningPreviewResponse:
    ops = [op.model_dump(exclude_none=True) for op in payload.operations]
    res = preview_cleaning(
        db=db,
        dataset=dataset,
        operations=ops,
        version_id=payload.version_id,
    )
    return CleaningPreviewResponse(**res)


@router.post(
    "/{dataset_id}/clean/apply",
    response_model=CleaningApplyResponse,
    dependencies=[_compute_limit],
)
def clean_dataset_apply(
    payload: CleaningRequest,
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> CleaningApplyResponse:
    ops = [op.model_dump(exclude_none=True) for op in payload.operations]
    res = apply_cleaning_and_save_version(
        db=db,
        dataset=dataset,
        operations=ops,
        version_id=payload.version_id,
    )
    return CleaningApplyResponse(
        new_version=DatasetVersionResponse.model_validate(res["new_version"]),
        quality_score=res["quality_score"],
        duplicates_removed=res["duplicates_removed"],
        dropped_columns=res["dropped_columns"],
        outliers_clipped=res["outliers_clipped"],
    )


@router.post("/{dataset_id}/workbench/analyze", dependencies=[_compute_limit])
def analyze_dataset_workbench(
    payload: WorkbenchAnalyzeRequest,
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    version = resolve_dataset_version(db, dataset, version_id=payload.version_id)
    df = load_dataset_dataframe(dataset, version=version)

    if payload.analysis_type == "groupby":
        if not payload.group_by:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="group_by column is required for group-wise comparison.",
            )
        return run_groupby_analysis(
            df=df,
            group_by=payload.group_by,
            metric=payload.metric,
            agg=payload.aggregation,
            limit=payload.limit,
        )

    if not payload.date_column:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_column is required for time-trend analysis.",
        )
    return run_trend_analysis(
        df=df,
        date_column=payload.date_column,
        metric=payload.metric,
        freq=payload.frequency,
        agg=payload.aggregation,
    )
