"""Hardening: add users.token_version and data_quality_results.columns_profile_json

Revision ID: 0003_hardening_security_caching
Revises: 0002_phase2_profiling_versions
Create Date: 2026-12-07 15:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_hardening_security_caching"
down_revision: Union[str, Sequence[str], None] = "0002_phase2_profiling_versions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "data_quality_results",
        sa.Column(
            "columns_profile_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("data_quality_results", "columns_profile_json")
    op.drop_column("users", "token_version")
