"""Infusion set changes, recorded by hand.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "infusion_set_change",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("ts", TS, nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_infusion_set_change"),
    )
    op.create_index("ix_infusion_set_change_ts", "infusion_set_change", ["ts"])


def downgrade() -> None:
    op.drop_index("ix_infusion_set_change_ts", table_name="infusion_set_change")
    op.drop_table("infusion_set_change")
