"""Storing glucose readings, including the GDH vs Glooko dedup rule.

Rule (docs/architecture.md): readings within ±2 min of each other are the same reading,
and GDH wins over Glooko. GDH readings among themselves are unique on exact timestamp only,
because GDH may legitimately send a reading every minute.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import GlucoseReading

DEDUP_WINDOW = timedelta(minutes=2)


@dataclass(frozen=True)
class Reading:
    ts: datetime  # timezone-aware, UTC
    mgdl: int
    trend: str | None = None


def store_gdh_readings(session: Session, readings: list[Reading]) -> int:
    """Insert GDH readings idempotently; returns how many were new.

    Glooko readings within ±2 min of an incoming GDH reading are removed first (GDH wins).
    A GDH reading already stored at the same timestamp is left as it is.
    """
    if not readings:
        return 0

    session.execute(
        text(
            "DELETE FROM glucose_reading g"
            " USING unnest(CAST(:ts AS timestamptz[])) AS n(ts)"
            " WHERE g.source = 'glooko'"
            " AND g.ts BETWEEN n.ts - :window AND n.ts + :window"
        ),
        {"ts": [r.ts for r in readings], "window": DEDUP_WINDOW},
    )
    stmt = (
        insert(GlucoseReading)
        .values(
            [
                {"ts": r.ts, "mgdl": r.mgdl, "source": "gdh", "sensor": None, "trend": r.trend}
                for r in readings
            ]
        )
        .on_conflict_do_nothing(index_elements=[GlucoseReading.ts])
        .returning(GlucoseReading.ts)
    )
    inserted = len(session.execute(stmt).all())
    session.commit()
    return inserted
