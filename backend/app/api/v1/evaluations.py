from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_user
from app.models.user import User
from app.schemas.evaluation import EvaluationDashboardResponse, EvaluationRunResponse
from app.services.evaluation_service import (
    get_evaluation_dashboard,
    run_nl_benchmark_evaluation,
)

router = APIRouter(prefix="/evaluations", tags=["Evaluation"])

_compute_limit = Depends(
    rate_limit_user("compute", lambda: get_settings().COMPUTE_RATE_LIMIT_PER_MINUTE)
)


@router.post(
    "/run",
    response_model=EvaluationRunResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_compute_limit],
)
def run_evaluation_benchmark(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvaluationRunResponse:
    ev = run_nl_benchmark_evaluation(db=db, user=current_user)
    return EvaluationRunResponse.model_validate(ev)


@router.get("/results", response_model=EvaluationDashboardResponse)
def get_evaluation_results(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvaluationDashboardResponse:
    data = get_evaluation_dashboard(db=db, user=current_user)
    return EvaluationDashboardResponse(
        summary=data["summary"],
        recent_ml_runs=data["recent_ml_runs"],
        recent_forecasts=data["recent_forecasts"],
        recent_queries=data["recent_queries"],
        recent_reports=data["recent_reports"],
        benchmark_runs=[
            EvaluationRunResponse.model_validate(b) for b in data["benchmark_runs"]
        ],
    )
