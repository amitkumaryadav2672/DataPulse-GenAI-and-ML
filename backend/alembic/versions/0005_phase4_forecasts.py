"""Phase 4 table: forecasts

Revision ID: 0005_phase4_forecasts
Revises: 0004_phase3_ml_arena
Create Date: 2026-12-07 15:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_phase4_forecasts"
down_revision: Union[str, Sequence[str], None] = "0004_phase3_ml_arena"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "forecasts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=True),
        sa.Column("date_column", sa.String(length=255), nullable=False),
        sa.Column("target_column", sa.String(length=255), nullable=False),
        sa.Column("detected_frequency", sa.String(length=16), nullable=False),
        sa.Column("horizon", sa.Integer(), nullable=False),
        sa.Column("model_used", sa.String(length=100), nullable=False),
        sa.Column("backtest_metrics_json", json_type, nullable=False),
        sa.Column("series_json", json_type, nullable=False),
        sa.Column("diagnostics_json", json_type, nullable=False),
        sa.Column("training_time_ms", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["version_id"], ["dataset_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_forecasts_created_at"), "forecasts", ["created_at"], unique=False)
    op.create_index(op.f("ix_forecasts_dataset_id"), "forecasts", ["dataset_id"], unique=False)
    op.create_index(op.f("ix_forecasts_user_id"), "forecasts", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_forecasts_user_id"), table_name="forecasts")
    op.drop_index(op.f("ix_forecasts_dataset_id"), table_name="forecasts")
    op.drop_index(op.f("ix_forecasts_created_at"), table_name="forecasts")
    op.drop_table("forecasts")
