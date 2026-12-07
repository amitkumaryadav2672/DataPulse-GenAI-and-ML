import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class MLSuggestionResponse(BaseModel):
    dataset_id: uuid.UUID
    version_id: uuid.UUID
    recommended_task: Literal["regression", "classification", "clustering"]
    tasks: List[Dict[str, Any]]
    usable_features: List[str]
    excluded_columns: List[Dict[str, str]]
    row_count: int


class TrainModelRequest(BaseModel):
    dataset_id: uuid.UUID
    version_id: Optional[uuid.UUID] = None
    task_type: Literal["regression", "classification", "clustering"]
    target_column: Optional[str] = None
    feature_columns: Optional[List[str]] = None
    selection_metric: Optional[
        Literal["r2", "rmse", "mae", "f1", "accuracy", "precision", "recall", "silhouette"]
    ] = None
    test_size: float = Field(default=0.2, ge=0.1, le=0.4)
    cv_folds: int = Field(default=5, ge=2, le=10)
    random_seed: int = Field(default=42, ge=0, le=999999)
    n_clusters: Optional[int] = Field(default=None, ge=2, le=12)
    async_mode: bool = False


class FeatureImportanceItem(BaseModel):
    feature: str
    importance: float
    importance_pct: float


class ModelMetricResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    model_name: str
    is_baseline: bool
    parameters_json: Dict[str, Any]
    train_metrics_json: Dict[str, Any]
    test_metrics_json: Dict[str, Any]
    cv_metrics_json: Optional[Dict[str, Any]] = None
    confusion_matrix_json: Optional[Dict[str, Any]] = None
    feature_importance_json: Optional[List[Dict[str, Any]]] = None
    cluster_summary_json: Optional[Dict[str, Any]] = None
    training_time_ms: float
    prediction_time_ms: float
    limitations_text: str
    overfitting_warning: Optional[str] = None
    is_best: bool


class ModelArtifactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    model_name: str
    serializer: str
    size_bytes: int
    created_at: datetime


class ModelRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    version_id: Optional[uuid.UUID] = None
    task_type: str
    target_column: Optional[str] = None
    feature_columns_json: List[str]
    split_config_json: Dict[str, Any]
    best_model_name: Optional[str] = None
    selection_metric: str
    status: str
    error_message: Optional[str] = None
    created_at: datetime


class ModelLeaderboardResponse(ModelRunResponse):
    metrics: List[ModelMetricResponse]
    artifacts: List[ModelArtifactResponse]
    causation_note: str


class PredictRequest(BaseModel):
    records: List[Dict[str, Any]] = Field(..., min_length=1, max_length=100)


class PredictResponse(BaseModel):
    model_run_id: uuid.UUID
    model_name: str
    task_type: str
    feature_columns: List[str]
    predictions: List[Any]
    probabilities: Optional[List[Dict[str, float]]] = None
