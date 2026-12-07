import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class EvaluationRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: Optional[uuid.UUID] = None
    evaluation_type: str
    total_cases: int
    passed_cases: int
    accuracy_pct: float
    avg_response_time_ms: float
    results_json: List[Dict[str, Any]]
    created_at: datetime


class EvaluationDashboardResponse(BaseModel):
    summary: Dict[str, Any]
    recent_ml_runs: List[Dict[str, Any]]
    recent_forecasts: List[Dict[str, Any]]
    recent_queries: List[Dict[str, Any]]
    recent_reports: List[Dict[str, Any]]
    benchmark_runs: List[EvaluationRunResponse]
