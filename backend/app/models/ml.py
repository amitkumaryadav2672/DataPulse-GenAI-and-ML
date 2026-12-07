import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, JSONVariant


class ModelRun(Base):
    """Machine learning training and comparison experiment."""

    __tablename__ = "model_runs"
    __table_args__ = (
        Index("ix_model_runs_user_dataset_created", "user_id", "dataset_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dataset_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_column: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    feature_columns_json: Mapped[List[str]] = mapped_column(JSONVariant, nullable=False)
    split_config_json: Mapped[Dict[str, Any]] = mapped_column(
        JSONVariant, nullable=False
    )
    best_model_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    selection_metric: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
        nullable=False,
    )

    metrics = relationship(
        "ModelMetric",
        back_populates="model_run",
        cascade="all, delete-orphan",
    )
    artifacts = relationship(
        "ModelArtifact",
        back_populates="model_run",
        cascade="all, delete-orphan",
    )


class ModelMetric(Base):
    """Evaluation metrics, explainability, and limitations per trained model."""

    __tablename__ = "model_metrics"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    model_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("model_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_baseline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    parameters_json: Mapped[Dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    train_metrics_json: Mapped[Dict[str, Any]] = mapped_column(
        JSONVariant, nullable=False
    )
    test_metrics_json: Mapped[Dict[str, Any]] = mapped_column(
        JSONVariant, nullable=False
    )
    cv_metrics_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=True
    )
    confusion_matrix_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=True
    )
    feature_importance_json: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSONVariant, nullable=True
    )
    cluster_summary_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=True
    )
    training_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    prediction_time_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    limitations_text: Mapped[str] = mapped_column(Text, nullable=False)
    overfitting_warning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_best: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    model_run = relationship("ModelRun", back_populates="metrics")


class ModelArtifact(Base):
    """Reference to a serialized trained pipeline stored via StorageService."""

    __tablename__ = "model_artifacts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    model_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("model_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    serializer: Mapped[str] = mapped_column(String(32), default="joblib", nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    model_run = relationship("ModelRun", back_populates="artifacts")
