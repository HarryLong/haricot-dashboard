"""Cheese advent calendar.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "cheese",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("day", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("grade_alex", sa.Numeric(3, 1), nullable=True),
        sa.Column("grade_harry", sa.Numeric(3, 1), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("origin", sa.Text(), nullable=True),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("day BETWEEN 1 AND 24", name="ck_cheese_day_range"),
        sa.CheckConstraint(
            "grade_alex BETWEEN 0 AND 10 AND grade_alex * 2 = trunc(grade_alex * 2)",
            name="ck_cheese_grade_alex",
        ),
        sa.CheckConstraint(
            "grade_harry BETWEEN 0 AND 10 AND grade_harry * 2 = trunc(grade_harry * 2)",
            name="ck_cheese_grade_harry",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_cheese"),
        sa.UniqueConstraint("year", "day", name="uq_cheese_year_day"),
    )


def downgrade() -> None:
    op.drop_table("cheese")
