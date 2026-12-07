import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class AnalyticsFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str
    operator: Literal["eq", "neq", "gt", "gte", "lt", "lte", "contains"]
    value: Any


class AnalyticalPlan(BaseModel):
    """Strict structured plan produced by Gemini and validated by Python."""

    model_config = ConfigDict(extra="forbid")

    intent: Literal["query", "clarification", "unsupported"]
    operation: Optional[
        Literal[
            "groupby_agg",
            "trend",
            "summary_stats",
            "top_rows",
            "correlation",
            "forecast_hint",
        ]
    ] = None
    metric: Optional[str] = None
    group_by: Optional[str] = None
    date_column: Optional[str] = None
    frequency: Literal["D", "W", "M", "Q", "Y"] = "M"
    aggregation: Literal["sum", "mean", "median", "count", "min", "max"] = "sum"
    filters: List[AnalyticsFilter] = Field(default_factory=list, max_length=5)
    sort_order: Literal["desc", "asc"] = "desc"
    limit: int = Field(default=10, ge=1, le=50)
    clarification_question: Optional[str] = None
    reason: Optional[str] = None


class AnalyticsAskRequest(BaseModel):
    dataset_id: uuid.UUID
    version_id: Optional[uuid.UUID] = None
    question: str = Field(..., min_length=2, max_length=600)
    previous_question: Optional[str] = Field(default=None, max_length=600)


class AnalyticsQueryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    version_id: Optional[uuid.UUID] = None
    question: str
    parsed_intent_json: Optional[Dict[str, Any]] = None
    status: str
    result_json: Optional[Dict[str, Any]] = None
    explanation: str
    response_time_ms: float
    created_at: datetime
