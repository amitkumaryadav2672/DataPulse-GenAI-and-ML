import uuid
from datetime import datetime
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ReportGenerateRequest(BaseModel):
    dataset_id: uuid.UUID
    version_id: Optional[uuid.UUID] = None
    model_run_id: Optional[uuid.UUID] = None
    forecast_id: Optional[uuid.UUID] = None
    title: Optional[str] = Field(default=None, max_length=255)
    format: Literal["markdown", "json", "pdf"] = "markdown"


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    model_run_id: Optional[uuid.UUID] = None
    forecast_id: Optional[uuid.UUID] = None
    title: str
    factuality_passed: bool
    factuality_report_json: Dict[str, Any]
    format: str
    created_at: datetime
