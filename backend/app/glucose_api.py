"""Private glucose endpoints: readings for charts, latest value, metrics, AGP.

All glucose values are mg/dL; timestamps are epoch milliseconds (UTC) in columnar arrays,
which keeps long ranges small and maps directly onto ECharts series.
"""

import math
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends, Query
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import metrics
from app.api_common import epoch_ms, private_router, window
from app.config import get_settings
from app.db import get_session
from app.models import GlucoseReading

router = private_router()

TARGET_POINTS = 5000  # above this, readings are averaged into buckets
From = Annotated[datetime, Query(alias="from")]
SessionDep = Annotated[Session, Depends(get_session)]


def bucket_minutes(start: datetime, end: datetime) -> int:
    """0 = raw readings; otherwise a multiple of 5 min keeping ≤ ~5000 points (90 d → 30 min)."""
    minutes = (end - start).total_seconds() / 60
    bucket = 5 * math.ceil(minutes / TARGET_POINTS / 5)
    return 0 if bucket <= 5 else bucket


def load_readings(session: Session, start: datetime, end: datetime) -> list[tuple[datetime, int]]:
    rows = session.execute(
        select(GlucoseReading.ts, GlucoseReading.mgdl)
        .where(GlucoseReading.ts >= start, GlucoseReading.ts < end)
        .order_by(GlucoseReading.ts)
    )
    return [(ts, mgdl) for ts, mgdl in rows]


@router.get("/glucose")
def glucose(from_: From, to: datetime, session: SessionDep) -> dict[str, Any]:
    start, end = window(from_, to)
    bucket = bucket_minutes(start, end)
    if bucket == 0:
        rows = load_readings(session, start, end)
    else:
        rows = session.execute(
            text(
                "SELECT date_bin(make_interval(mins => :b), ts, TIMESTAMPTZ '2000-01-01Z')"
                "       + make_interval(mins => :b) / 2 AS t, round(avg(mgdl))::int"
                " FROM glucose_reading WHERE ts >= :start AND ts < :end"
                " GROUP BY 1 ORDER BY 1"
            ),
            {"b": bucket, "start": start, "end": end},
        ).all()
    return {
        "bucket_minutes": bucket,
        "ts": [epoch_ms(ts) for ts, _ in rows],
        "mgdl": [mgdl for _, mgdl in rows],
    }


@router.get("/glucose/latest")
def latest(session: SessionDep) -> dict[str, Any]:
    rows = session.execute(
        select(GlucoseReading.ts, GlucoseReading.mgdl, GlucoseReading.trend)
        .order_by(GlucoseReading.ts.desc())
        .limit(2)
    ).all()
    if not rows:
        return {"ts": None, "mgdl": None, "trend": None, "age_s": None, "delta_5min_mgdl": None}

    ts, mgdl, trend = rows[0]
    delta = None
    if len(rows) == 2:
        prev_ts, prev_mgdl, _ = rows[1]
        gap_min = (ts - prev_ts).total_seconds() / 60
        if 0 < gap_min <= 15:
            delta = round((mgdl - prev_mgdl) / gap_min * 5, 1)
    age = (datetime.now(ts.tzinfo) - ts).total_seconds()
    return {
        "ts": epoch_ms(ts),
        "mgdl": mgdl,
        "trend": trend,
        "age_s": int(age),
        "delta_5min_mgdl": delta,
    }


@router.get("/metrics")
def metrics_block(from_: From, to: datetime, session: SessionDep) -> dict[str, Any]:
    start, end = window(from_, to)
    return metrics.compute(load_readings(session, start, end), start, end)


@router.get("/agp")
def agp(from_: From, to: datetime, session: SessionDep) -> dict[str, Any]:
    """Percentiles 5/25/50/75/95 per 15-min slot of the local day (96 slots)."""
    start, end = window(from_, to)
    rows = session.execute(
        text(
            "WITH r AS (SELECT (ts AT TIME ZONE :tz) AS local, mgdl FROM glucose_reading"
            "           WHERE ts >= :start AND ts < :end)"
            " SELECT (extract(hour FROM local) * 4 + floor(extract(minute FROM local) / 15))::int,"
            "        percentile_cont(ARRAY[0.05, 0.25, 0.5, 0.75, 0.95])"
            "          WITHIN GROUP (ORDER BY mgdl),"
            "        count(DISTINCT local::date)"
            " FROM r GROUP BY 1 ORDER BY 1"
        ),
        {"tz": get_settings().app_timezone, "start": start, "end": end},
    ).all()
    by_slot = {slot: (pcts, days) for slot, pcts, days in rows}
    series: dict[str, list[float | None]] = {k: [] for k in ("p5", "p25", "p50", "p75", "p95")}
    for slot in range(96):
        pcts = by_slot.get(slot, (None, 0))[0]
        for i, key in enumerate(series):
            series[key].append(round(pcts[i], 1) if pcts else None)
    return {
        "slot_minutes": 15,
        "minutes": [slot * 15 for slot in range(96)],
        **series,
        "days": max((days for _, days in by_slot.values()), default=0),
    }
