"""Database tables. See docs/architecture.md, "Data model".

All timestamps are UTC timestamptz. Glucose is integer mg/dL. Every table has a natural
unique key so repeated imports update rows instead of duplicating them.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

TS = DateTime(timezone=True)
FloatArray = ARRAY(Float)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class GlucoseReading(Base):
    """One CGM reading. A reading within ±2 min of an existing one is the same reading;
    GDH wins over Glooko (enforced in the import code, not by the database)."""

    __tablename__ = "glucose_reading"
    __table_args__ = (
        CheckConstraint("source IN ('gdh', 'glooko')", name="source"),
        CheckConstraint("mgdl BETWEEN 10 AND 1000", name="mgdl_range"),
    )

    ts: Mapped[datetime] = mapped_column(TS, primary_key=True)
    mgdl: Mapped[int] = mapped_column(SmallInteger)
    source: Mapped[str] = mapped_column(Text)
    sensor: Mapped[str | None] = mapped_column(Text)
    trend: Mapped[str | None] = mapped_column(Text)


class Bolus(Base):
    __tablename__ = "bolus"

    ts: Mapped[datetime] = mapped_column(TS, primary_key=True)
    units: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    carbs_g: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    source: Mapped[str] = mapped_column(Text)


class BasalSegment(Base):
    """Basal segments from Glooko; display only (daily totals are authoritative)."""

    __tablename__ = "basal_segment"

    ts_start: Mapped[datetime] = mapped_column(TS, primary_key=True)
    duration_min: Mapped[int] = mapped_column(Integer, primary_key=True)
    rate_u_per_h: Mapped[Decimal] = mapped_column(Numeric(6, 3))


class InsulinDailyTotal(Base):
    """Total daily dose per Europe/Zurich local day."""

    __tablename__ = "insulin_daily_total"

    local_date: Mapped[date] = mapped_column(Date, primary_key=True)
    basal_u: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    bolus_u: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    total_u: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))


class PumpEvent(Base):
    __tablename__ = "pump_event"

    ts: Mapped[datetime] = mapped_column(TS, primary_key=True)
    type: Mapped[str] = mapped_column(Text, primary_key=True)
    device: Mapped[str | None] = mapped_column(Text)


class Activity(Base):
    """A Strava activity. `raw` keeps the full Strava payload."""

    __tablename__ = "activity"
    __table_args__ = (Index("ix_activity_start_ts", "start_ts"),)

    strava_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text)
    sport_type: Mapped[str] = mapped_column(Text)
    start_ts: Mapped[datetime] = mapped_column(TS)
    elapsed_s: Mapped[int] = mapped_column(Integer)
    moving_s: Mapped[int] = mapped_column(Integer)
    distance_m: Mapped[float] = mapped_column(Float)
    elevation_gain_m: Mapped[float | None] = mapped_column(Float)
    avg_hr: Mapped[float | None] = mapped_column(Float)
    avg_watts: Mapped[float | None] = mapped_column(Float)
    trainer: Mapped[bool] = mapped_column(default=False)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ActivityStream(Base):
    """All streams of one activity; arrays aligned by index.
    Absolute time = activity.start_ts + time_s."""

    __tablename__ = "activity_stream"

    activity_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("activity.strava_id", ondelete="CASCADE"), primary_key=True
    )
    time_s: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    distance_m: Mapped[list[float] | None] = mapped_column(FloatArray)
    altitude_m: Mapped[list[float] | None] = mapped_column(FloatArray)
    velocity_ms: Mapped[list[float] | None] = mapped_column(FloatArray)
    heartrate: Mapped[list[float] | None] = mapped_column(FloatArray)
    cadence: Mapped[list[float] | None] = mapped_column(FloatArray)
    watts: Mapped[list[float] | None] = mapped_column(FloatArray)
    grade_pct: Mapped[list[float] | None] = mapped_column(FloatArray)
    temp_c: Mapped[list[float] | None] = mapped_column(FloatArray)
    latlng: Mapped[Any | None] = mapped_column(JSONB)


class ImportRun(Base):
    """Audit trail for Glooko uploads and Strava backfills."""

    __tablename__ = "import_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    counts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)


class Setting(Base):
    """Key/value settings: target range, Strava tokens (encrypted), worker heartbeat."""

    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())


class InfusionSetChange(Base):
    """A pump infusion set change, recorded by hand (button in the dashboard)."""

    __tablename__ = "infusion_set_change"
    __table_args__ = (Index("ix_infusion_set_change_ts", "ts"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Note(Base):
    """A free-text note at a point in time ("something particular happened")."""

    __tablename__ = "note"
    __table_args__ = (Index("ix_note_ts", "ts"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Cheese(Base):
    """One door of the cheese advent calendar (cheese.haricot.dev): day 1–24 of December.

    Grades 0–10 in half points, from Alex and Harry; either may be missing (not tasted).
    """

    __tablename__ = "cheese"
    __table_args__ = (
        UniqueConstraint("year", "day", name="uq_cheese_year_day"),
        CheckConstraint("day BETWEEN 1 AND 24", name="day_range"),
        CheckConstraint(
            "grade_alex BETWEEN 0 AND 10 AND grade_alex * 2 = trunc(grade_alex * 2)",
            name="grade_alex",
        ),
        CheckConstraint(
            "grade_harry BETWEEN 0 AND 10 AND grade_harry * 2 = trunc(grade_harry * 2)",
            name="grade_harry",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    year: Mapped[int] = mapped_column(SmallInteger)
    day: Mapped[int] = mapped_column(SmallInteger)
    name: Mapped[str] = mapped_column(Text)
    grade_alex: Mapped[Decimal | None] = mapped_column(Numeric(3, 1))
    grade_harry: Mapped[Decimal | None] = mapped_column(Numeric(3, 1))
    comment: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())


class Job(Base):
    """Work queue for the worker (no Redis at this scale).

    Higher `priority` runs first: a fresh activity from the webhook goes ahead of the
    history backfill, which may take days under Strava's rate limits."""

    __tablename__ = "job"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="status"),
        Index("ix_job_status_run_after", "status", "run_after"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    status: Mapped[str] = mapped_column(Text, server_default="queued")
    priority: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    run_after: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    error: Mapped[str | None] = mapped_column(Text)
