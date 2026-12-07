"""Phase 5 table: analytics_queries

Revision ID: 0006_phase5_analytics_queries
Revises: 0005_phase4_forecasts
Create Date: 2026-12-07 15:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006_phase5_analytics_queries"
down_revision: Union[str, Sequence[str], None] = "0005_phase4_forecasts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "analytics_queries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("parsed_intent_json", json_type, nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("result_json", json_type, nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("response_time_ms", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["version_id"], ["dataset_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_analytics_queries_created_at"), "analytics_queries", ["created_at"], unique=False)
    op.create_index(op.f("ix_analytics_queries_dataset_id"), "analytics_queries", ["dataset_id"], unique=False)
    op.create_index(op.f("ix_analytics_queries_user_id"), "analytics_queries", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_analytics_queries_user_id"), table_name="analytics_queries")
    op.drop_index(op.f("ix_analytics_queries_dataset_id"), table_name="analytics_queries")
    op.drop_index(op.f("ix_analytics_queries_created_at"), table_name="analytics_queries")
    op.drop_table("analytics_queries")
