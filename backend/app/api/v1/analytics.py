import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_dataset
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_user
from app.models.analytics import AnalyticsQuery
from app.models.user import User
from app.schemas.analytics import AnalyticsAskRequest, AnalyticsQueryResponse
from app.services.nl_analytics_service import ask_analytics_question

router = APIRouter(prefix="/analytics", tags=["AI Analytics Assistant"])

_compute_limit = Depends(
    rate_limit_user("compute", lambda: get_settings().COMPUTE_RATE_LIMIT_PER_MINUTE)
)


@router.post(
    "/ask",
    response_model=AnalyticsQueryResponse,
    dependencies=[_compute_limit],
)
def ask_question(
    payload: AnalyticsAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsQueryResponse:
    dataset = get_owned_dataset(
        dataset_id=payload.dataset_id, current_user=current_user, db=db
    )
    record = ask_analytics_question(
        db=db,
        user=current_user,
        dataset=dataset,
        question=payload.question,
        previous_question=payload.previous_question,
        version_id=payload.version_id,
    )
    return AnalyticsQueryResponse.model_validate(record)


@router.get("/history", response_model=List[AnalyticsQueryResponse])
def get_analytics_history(
    dataset_id: Optional[uuid.UUID] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AnalyticsQueryResponse]:
    query = db.query(AnalyticsQuery).filter(AnalyticsQuery.user_id == current_user.id)
    if dataset_id is not None:
        query = query.filter(AnalyticsQuery.dataset_id == dataset_id)
    rows = (
        query.order_by(AnalyticsQuery.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [AnalyticsQueryResponse.model_validate(r) for r in rows]
