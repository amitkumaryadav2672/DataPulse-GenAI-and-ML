import uuid
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_dataset, get_owned_record
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_user
from app.models.ml import ModelMetric, ModelRun
from app.models.user import User
from app.schemas.ml import (
    MLSuggestionResponse,
    ModelArtifactResponse,
    ModelLeaderboardResponse,
    ModelMetricResponse,
    ModelRunResponse,
    PredictRequest,
    PredictResponse,
    TrainModelRequest,
)
from app.services.ml_service import (
    CAUSATION_NOTE,
    create_and_prepare_model_run,
    predict_from_model_run,
    run_training_background,
    run_training_sync,
    suggest_ml_setup,
)

router = APIRouter(prefix="/models", tags=["Machine Learning"])

_compute_limit = Depends(
    rate_limit_user("compute", lambda: get_settings().COMPUTE_RATE_LIMIT_PER_MINUTE)
)


def _get_owned_run(run_id: uuid.UUID, current_user: User, db: Session) -> ModelRun:
    return get_owned_record(
        db=db,
        model_cls=ModelRun,
        record_id=run_id,
        user_id=current_user.id,
        detail="Model run not found.",
    )


@router.get("/suggest/{dataset_id}", response_model=MLSuggestionResponse)
def suggest_ml_for_dataset(
    dataset_id: uuid.UUID,
    version_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MLSuggestionResponse:
    dataset = get_owned_dataset(dataset_id=dataset_id, current_user=current_user, db=db)
    return MLSuggestionResponse(**suggest_ml_setup(db, dataset, version_id=version_id))


@router.post(
    "/train",
    response_model=ModelLeaderboardResponse,
    dependencies=[_compute_limit],
)
def train_models(
    payload: TrainModelRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModelLeaderboardResponse:
    dataset = get_owned_dataset(
        dataset_id=payload.dataset_id, current_user=current_user, db=db
    )
    run, df, split_config = create_and_prepare_model_run(
        db=db,
        user=current_user,
        dataset=dataset,
        task_type=payload.task_type,
        target_column=payload.target_column,
        feature_columns=payload.feature_columns,
        selection_metric=payload.selection_metric,
        test_size=payload.test_size,
        cv_folds=payload.cv_folds,
        random_seed=payload.random_seed,
        n_clusters=payload.n_clusters,
        version_id=payload.version_id,
    )

    if payload.async_mode:
        background_tasks.add_task(
            run_training_background, run.id, dataset.id, split_config
        )
    else:
        run = run_training_sync(db, run, dataset, df, split_config)

    return _build_leaderboard_response(run, db)


@router.get("/runs", response_model=List[ModelRunResponse])
def list_model_runs(
    dataset_id: Optional[uuid.UUID] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ModelRunResponse]:
    query = db.query(ModelRun).filter(ModelRun.user_id == current_user.id)
    if dataset_id is not None:
        query = query.filter(ModelRun.dataset_id == dataset_id)
    runs = (
        query.order_by(ModelRun.created_at.desc()).offset(offset).limit(limit).all()
    )
    return [ModelRunResponse.model_validate(r) for r in runs]


@router.get("/runs/{run_id}", response_model=ModelRunResponse)
def get_model_run(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModelRunResponse:
    run = _get_owned_run(run_id, current_user, db)
    return ModelRunResponse.model_validate(run)


@router.get("/runs/{run_id}/leaderboard", response_model=ModelLeaderboardResponse)
def get_model_run_leaderboard(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModelLeaderboardResponse:
    run = _get_owned_run(run_id, current_user, db)
    return _build_leaderboard_response(run, db)


@router.post(
    "/runs/{run_id}/predict",
    response_model=PredictResponse,
    dependencies=[_compute_limit],
)
def predict_with_model_run(
    run_id: uuid.UUID,
    payload: PredictRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PredictResponse:
    run = _get_owned_run(run_id, current_user, db)
    res = predict_from_model_run(db=db, run=run, records=payload.records)
    return PredictResponse(**res)


def _build_leaderboard_response(
    run: ModelRun, db: Session
) -> ModelLeaderboardResponse:
    metrics = (
        db.query(ModelMetric)
        .filter(ModelMetric.model_run_id == run.id)
        .order_by(ModelMetric.is_best.desc(), ModelMetric.is_baseline.asc())
        .all()
    )
    return ModelLeaderboardResponse(
        id=run.id,
        dataset_id=run.dataset_id,
        version_id=run.version_id,
        task_type=run.task_type,
        target_column=run.target_column,
        feature_columns_json=run.feature_columns_json,
        split_config_json=run.split_config_json,
        best_model_name=run.best_model_name,
        selection_metric=run.selection_metric,
        status=run.status,
        error_message=run.error_message,
        created_at=run.created_at,
        metrics=[ModelMetricResponse.model_validate(m) for m in metrics],
        artifacts=[ModelArtifactResponse.model_validate(a) for a in run.artifacts],
        causation_note=CAUSATION_NOTE,
    )
