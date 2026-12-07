import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class DatasetVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    version_number: int
    version_type: str
    file_format: str
    row_count: int
    column_count: int
    operations_json: Optional[List[Dict[str, Any]]] = None
    is_active: bool
    created_at: datetime


class ColumnProfileResponse(BaseModel):
    column_name: str
    inferred_type: str
    missing_count: int
    missing_pct: float
    unique_count: int
    is_constant: bool
    is_potential_id: bool
    stats: Dict[str, Any]


class QualityDeduction(BaseModel):
    rule: str
    target: str
    penalty: float
    reason: str


class DatasetProfileResponse(BaseModel):
    dataset_id: uuid.UUID
    dataset_name: str
    version: DatasetVersionResponse
    versions: List[DatasetVersionResponse]
    summary: Dict[str, Any]
    quality_score: float
    columns: List[ColumnProfileResponse]
    correlations: Dict[str, Any]
    recommendations: Dict[str, Any]


class DatasetQualityResponse(BaseModel):
    dataset_id: uuid.UUID
    dataset_name: str
    version: DatasetVersionResponse
    quality_score: float
    duplicate_row_count: int
    deductions: List[QualityDeduction]
    summary: Dict[str, Any]


class CleaningOperation(BaseModel):
    operation: Literal[
        "drop_duplicates",
        "drop_constant_columns",
        "fill_numeric_missing",
        "fill_categorical_missing",
        "normalize_categories",
        "drop_rows_with_missing",
        "clip_outliers_iqr",
    ]
    strategy: Optional[Literal["median", "mean", "zero", "mode", "unknown"]] = None
    columns: Optional[List[str]] = None


class CleaningRequest(BaseModel):
    version_id: Optional[uuid.UUID] = None
    operations: List[CleaningOperation] = Field(..., min_length=1, max_length=15)


class CleaningPreviewResponse(BaseModel):
    source_version_id: uuid.UUID
    source_version_number: int
    rows_before: int
    rows_after: int
    cols_before: int
    cols_after: int
    missing_cells_before: int
    missing_cells_after: int
    quality_score_before: float
    quality_score_after: float
    duplicates_removed: int
    dropped_columns: List[str]
    outliers_clipped: int
    warnings: List[str] = []
    preview_rows: List[Dict[str, Any]]


class CleaningApplyResponse(BaseModel):
    new_version: DatasetVersionResponse
    quality_score: float
    duplicates_removed: int
    dropped_columns: List[str]
    outliers_clipped: int


class WorkbenchAnalyzeRequest(BaseModel):
    version_id: Optional[uuid.UUID] = None
    analysis_type: Literal["groupby", "trend"]
    group_by: Optional[str] = None
    date_column: Optional[str] = None
    metric: str
    aggregation: Literal["sum", "mean", "median", "count", "min", "max"] = "sum"
    frequency: Literal["D", "W", "M", "Q", "Y"] = "M"
    limit: int = Field(default=20, ge=1, le=50)
