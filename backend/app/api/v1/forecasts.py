import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_dataset, get_owned_record
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_user
from app.models.forecast import Forecast
from app.models.user import User
from app.schemas.forecast import ForecastResponse, ForecastTrainRequest
from app.services.forecast_service import train_and_save_forecast

router = APIRouter(prefix="/forecasts", tags=["Forecasting"])

_compute_limit = Depends(
    rate_limit_user("compute", lambda: get_settings().COMPUTE_RATE_LIMIT_PER_MINUTE)
)


@router.post(
    "/train",
    response_model=ForecastResponse,
    dependencies=[_compute_limit],
)
def train_forecast(
    payload: ForecastTrainRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ForecastResponse:
    dataset = get_owned_dataset(
        dataset_id=payload.dataset_id, current_user=current_user, db=db
    )
    forecast = train_and_save_forecast(
        db=db,
        user=current_user,
        dataset=dataset,
        date_column=payload.date_column,
        target_column=payload.target_column,
        horizon=payload.horizon,
        frequency=payload.frequency,
        aggregation=payload.aggregation,
        version_id=payload.version_id,
    )
    return ForecastResponse.model_validate(forecast)


@router.get("", response_model=List[ForecastResponse])
def list_forecasts(
    dataset_id: Optional[uuid.UUID] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ForecastResponse]:
    query = db.query(Forecast).filter(Forecast.user_id == current_user.id)
    if dataset_id is not None:
        query = query.filter(Forecast.dataset_id == dataset_id)
    items = (
        query.order_by(Forecast.created_at.desc()).offset(offset).limit(limit).all()
    )
    return [ForecastResponse.model_validate(item) for item in items]


@router.get("/{forecast_id}", response_model=ForecastResponse)
def get_forecast(
    forecast_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ForecastResponse:
    forecast = get_owned_record(
        db=db,
        model_cls=Forecast,
        record_id=forecast_id,
        user_id=current_user.id,
        detail="Forecast not found.",
    )
    return ForecastResponse.model_validate(forecast)
