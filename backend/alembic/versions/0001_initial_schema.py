"""Initial schema: full v1 data model (docs/architecture.md, "Data model").

Revision ID: 0001
Revises:
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "glucose_reading",
        sa.Column("ts", TS, nullable=False),
        sa.Column("mgdl", sa.SmallInteger(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("sensor", sa.Text(), nullable=True),
        sa.Column("trend", sa.Text(), nullable=True),
        sa.CheckConstraint("source IN ('gdh', 'glooko')", name="ck_glucose_reading_source"),
        sa.CheckConstraint("mgdl BETWEEN 10 AND 1000", name="ck_glucose_reading_mgdl_range"),
        sa.PrimaryKeyConstraint("ts", name="pk_glucose_reading"),
    )
    op.create_table(
        "bolus",
        sa.Column("ts", TS, nullable=False),
        sa.Column("units", sa.Numeric(6, 2), nullable=False),
        sa.Column("carbs_g", sa.Numeric(6, 1), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("ts", name="pk_bolus"),
    )
    op.create_table(
        "basal_segment",
        sa.Column("ts_start", TS, nullable=False),
        sa.Column("duration_min", sa.Integer(), nullable=False),
        sa.Column("rate_u_per_h", sa.Numeric(6, 3), nullable=False),
        sa.PrimaryKeyConstraint("ts_start", "duration_min", name="pk_basal_segment"),
    )
    op.create_table(
        "insulin_daily_total",
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("basal_u", sa.Numeric(7, 2), nullable=True),
        sa.Column("bolus_u", sa.Numeric(7, 2), nullable=True),
        sa.Column("total_u", sa.Numeric(7, 2), nullable=True),
        sa.PrimaryKeyConstraint("local_date", name="pk_insulin_daily_total"),
    )
    op.create_table(
        "pump_event",
        sa.Column("ts", TS, nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("device", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("ts", "type", name="pk_pump_event"),
    )
    op.create_table(
        "activity",
        sa.Column("strava_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("sport_type", sa.Text(), nullable=False),
        sa.Column("start_ts", TS, nullable=False),
        sa.Column("elapsed_s", sa.Integer(), nullable=False),
        sa.Column("moving_s", sa.Integer(), nullable=False),
        sa.Column("distance_m", sa.Float(), nullable=False),
        sa.Column("elevation_gain_m", sa.Float(), nullable=True),
        sa.Column("avg_hr", sa.Float(), nullable=True),
        sa.Column("avg_watts", sa.Float(), nullable=True),
        sa.Column("trainer", sa.Boolean(), nullable=False),
        sa.Column("raw", JSONB(), nullable=False),
        sa.Column("fetched_at", TS, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("strava_id", name="pk_activity"),
    )
    op.create_index("ix_activity_start_ts", "activity", ["start_ts"])
    op.create_table(
        "activity_stream",
        sa.Column("activity_id", sa.BigInteger(), nullable=False),
        sa.Column("time_s", ARRAY(sa.Integer()), nullable=False),
        sa.Column("distance_m", ARRAY(sa.Float()), nullable=True),
        sa.Column("altitude_m", ARRAY(sa.Float()), nullable=True),
        sa.Column("velocity_ms", ARRAY(sa.Float()), nullable=True),
        sa.Column("heartrate", ARRAY(sa.Float()), nullable=True),
        sa.Column("cadence", ARRAY(sa.Float()), nullable=True),
        sa.Column("watts", ARRAY(sa.Float()), nullable=True),
        sa.Column("grade_pct", ARRAY(sa.Float()), nullable=True),
        sa.Column("temp_c", ARRAY(sa.Float()), nullable=True),
        sa.Column("latlng", JSONB(), nullable=True),
        sa.ForeignKeyConstraint(
            ["activity_id"],
            ["activity.strava_id"],
            ondelete="CASCADE",
            name="fk_activity_stream_activity_id_activity",
        ),
        sa.PrimaryKeyConstraint("activity_id", name="pk_activity_stream"),
    )
    op.create_table(
        "import_run",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("started_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", TS, nullable=True),
        sa.Column("counts", JSONB(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_import_run"),
    )
    op.create_table(
        "setting",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", JSONB(), nullable=False),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("key", name="pk_setting"),
    )
    op.create_table(
        "job",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), server_default="{}", nullable=False),
        sa.Column("status", sa.Text(), server_default="queued", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("run_after", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("finished_at", TS, nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'done', 'failed')", name="ck_job_status"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_job"),
    )
    op.create_index("ix_job_status_run_after", "job", ["status", "run_after"])


def downgrade() -> None:
    op.drop_table("job")
    op.drop_table("setting")
    op.drop_table("import_run")
    op.drop_table("activity_stream")
    op.drop_index("ix_activity_start_ts", table_name="activity")
    op.drop_table("activity")
    op.drop_table("pump_event")
    op.drop_table("insulin_daily_total")
    op.drop_table("basal_segment")
    op.drop_table("bolus")
    op.drop_table("glucose_reading")
