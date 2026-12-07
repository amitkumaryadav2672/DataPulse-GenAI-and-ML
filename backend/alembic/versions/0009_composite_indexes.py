"""Add composite indexes for frequent user/dataset/version lookups

Revision ID: 0009_composite_indexes
Revises: 0008_phase7_evaluations
Create Date: 2026-12-07 20:35:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0009_composite_indexes"
down_revision: Union[str, Sequence[str], None] = "0008_phase7_evaluations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_dataset_versions_active",
        "dataset_versions",
        ["dataset_id", "is_active", "version_number"],
        unique=False,
    )
    op.create_index(
        "ix_data_quality_results_lookup",
        "data_quality_results",
        ["dataset_id", "version_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_model_runs_user_dataset_created",
        "model_runs",
        ["user_id", "dataset_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_forecasts_user_dataset_created",
        "forecasts",
        ["user_id", "dataset_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_analytics_queries_user_dataset_created",
        "analytics_queries",
        ["user_id", "dataset_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_reports_user_dataset_created",
        "reports",
        ["user_id", "dataset_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_reports_user_dataset_created", table_name="reports")
    op.drop_index("ix_analytics_queries_user_dataset_created", table_name="analytics_queries")
    op.drop_index("ix_forecasts_user_dataset_created", table_name="forecasts")
    op.drop_index("ix_model_runs_user_dataset_created", table_name="model_runs")
    op.drop_index("ix_data_quality_results_lookup", table_name="data_quality_results")
    op.drop_index("ix_dataset_versions_active", table_name="dataset_versions")
