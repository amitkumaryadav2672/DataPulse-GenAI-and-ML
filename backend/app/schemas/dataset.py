import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class DatasetColumnResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    column_index: int
    column_name: str
    inferred_type: str
    missing_count: int
    missing_pct: float
    unique_count: int
    is_constant: bool
    is_potential_id: bool


class DatasetSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_dataset_id: Optional[uuid.UUID] = None
    name: str
    original_filename: str
    file_format: str
    file_size_bytes: int
    row_count: int
    column_count: int
    status: str
    created_at: datetime


class DatasetDetailResponse(DatasetSummaryResponse):
    columns: List[DatasetColumnResponse]
    preview_rows: List[Dict[str, Any]]


class DatasetListResponse(BaseModel):
    items: List[DatasetSummaryResponse]
    total: int
    limit: int
    offset: int


class MessageResponse(BaseModel):
    message: str
