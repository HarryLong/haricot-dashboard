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
MGDL_PER_MMOL = 18.016


def mmol_to_mgdl(mmol: float) -> int:
    return round(mmol * MGDL_PER_MMOL)


@dataclass(frozen=True)
class Reading:
    ts: datetime  # timezone-aware, UTC
    mgdl: int
    trend: str | None = None
    sensor: str | None = None


def store_glooko_readings(session: Session, readings: list[Reading]) -> dict[str, int]:
    """Upsert Glooko readings without committing; GDH data always wins.

    A reading is skipped when a GDH reading lies within ±2 min (including the same
    timestamp). Re-importing the same export updates rows in place.
    """
    if not readings:
        return {"new": 0, "updated": 0, "skipped_near_gdh": 0}

    rows = session.execute(
        text(
            "INSERT INTO glucose_reading (ts, mgdl, source, sensor)"
            " SELECT n.ts, n.mgdl, 'glooko', n.sensor"
            " FROM unnest(CAST(:ts AS timestamptz[]), CAST(:mgdl AS smallint[]),"
            "             CAST(:sensor AS text[])) AS n(ts, mgdl, sensor)"
            " WHERE NOT EXISTS ("
            "   SELECT 1 FROM glucose_reading g WHERE g.source = 'gdh'"
            "   AND g.ts BETWEEN n.ts - :window AND n.ts + :window)"
            " ON CONFLICT (ts) DO UPDATE SET mgdl = EXCLUDED.mgdl, sensor = EXCLUDED.sensor"
            " WHERE glucose_reading.source = 'glooko'"
            " RETURNING (xmax = 0) AS inserted"
        ),
        {
            "ts": [r.ts for r in readings],
            "mgdl": [r.mgdl for r in readings],
            "sensor": [r.sensor for r in readings],
            "window": DEDUP_WINDOW,
        },
    ).all()
    new = sum(1 for (inserted,) in rows if inserted)
    return {"new": new, "updated": len(rows) - new, "skipped_near_gdh": len(readings) - len(rows)}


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
