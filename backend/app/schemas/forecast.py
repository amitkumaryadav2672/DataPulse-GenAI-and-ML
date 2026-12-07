import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ForecastTrainRequest(BaseModel):
    dataset_id: uuid.UUID
    version_id: Optional[uuid.UUID] = None
    date_column: str
    target_column: str
    horizon: int = Field(default=6, ge=1, le=36)
    frequency: Literal["auto", "D", "W", "M", "Q", "Y"] = "auto"
    aggregation: Literal["sum", "mean"] = "sum"


class ForecastResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    version_id: Optional[uuid.UUID] = None
    date_column: str
    target_column: str
    detected_frequency: str
    horizon: int
    model_used: str
    backtest_metrics_json: Dict[str, Any]
    series_json: List[Dict[str, Any]]
    diagnostics_json: Dict[str, Any]
    training_time_ms: float
    created_at: datetime
