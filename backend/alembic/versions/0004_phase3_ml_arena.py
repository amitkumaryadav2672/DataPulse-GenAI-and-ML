"""Phase 3 tables: model_runs, model_metrics, model_artifacts

Revision ID: 0004_phase3_ml_arena
Revises: 0003_hardening_security_caching
Create Date: 2026-12-07 15:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_phase3_ml_arena"
down_revision: Union[str, Sequence[str], None] = "0003_hardening_security_caching"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "model_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=True),
        sa.Column("task_type", sa.String(length=32), nullable=False),
        sa.Column("target_column", sa.String(length=255), nullable=True),
        sa.Column("feature_columns_json", json_type, nullable=False),
        sa.Column("split_config_json", json_type, nullable=False),
        sa.Column("best_model_name", sa.String(length=120), nullable=True),
        sa.Column("selection_metric", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["version_id"], ["dataset_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_model_runs_created_at"), "model_runs", ["created_at"], unique=False)
    op.create_index(op.f("ix_model_runs_dataset_id"), "model_runs", ["dataset_id"], unique=False)
    op.create_index(op.f("ix_model_runs_user_id"), "model_runs", ["user_id"], unique=False)

    op.create_table(
        "model_metrics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("model_run_id", sa.Uuid(), nullable=False),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("is_baseline", sa.Boolean(), nullable=False),
        sa.Column("parameters_json", json_type, nullable=False),
        sa.Column("train_metrics_json", json_type, nullable=False),
        sa.Column("test_metrics_json", json_type, nullable=False),
        sa.Column("cv_metrics_json", json_type, nullable=True),
        sa.Column("confusion_matrix_json", json_type, nullable=True),
        sa.Column("feature_importance_json", json_type, nullable=True),
        sa.Column("cluster_summary_json", json_type, nullable=True),
        sa.Column("training_time_ms", sa.Float(), nullable=False),
        sa.Column("prediction_time_ms", sa.Float(), nullable=False),
        sa.Column("limitations_text", sa.Text(), nullable=False),
        sa.Column("overfitting_warning", sa.Text(), nullable=True),
        sa.Column("is_best", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["model_run_id"], ["model_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_model_metrics_model_run_id"), "model_metrics", ["model_run_id"], unique=False)

    op.create_table(
        "model_artifacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("model_run_id", sa.Uuid(), nullable=False),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("serializer", sa.String(length=32), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["model_run_id"], ["model_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_model_artifacts_model_run_id"), "model_artifacts", ["model_run_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_model_artifacts_model_run_id"), table_name="model_artifacts")
    op.drop_table("model_artifacts")
    op.drop_index(op.f("ix_model_metrics_model_run_id"), table_name="model_metrics")
    op.drop_table("model_metrics")
    op.drop_index(op.f("ix_model_runs_user_id"), table_name="model_runs")
    op.drop_index(op.f("ix_model_runs_dataset_id"), table_name="model_runs")
    op.drop_index(op.f("ix_model_runs_created_at"), table_name="model_runs")
    op.drop_table("model_runs")
