"""GET /api/health: database reachable, last reading age, last Strava sync, worker alive,
age of the newest backup.

Returns 503 only when the database is unreachable (Docker uses this as the app's
healthcheck). A dead worker or stale data is reported in the body, still with 200.
"""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import backup, heartbeat
from app.db import get_session
from app.models import Activity, GlucoseReading

router = APIRouter()


def _age_s(ts: datetime | None, now: datetime) -> int | None:
    return None if ts is None else int((now - ts).total_seconds())


@router.get("/api/health")
def health(response: Response, session: Annotated[Session, Depends(get_session)]) -> dict[str, Any]:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = 503
        return {"status": "error", "db": "unreachable"}

    now = datetime.now(UTC)
    last_reading = session.scalar(select(func.max(GlucoseReading.ts)))
    last_sync = session.scalar(select(func.max(Activity.fetched_at)))
    last_beat = heartbeat.last_beat(session)
    beat_age = _age_s(last_beat, now)
    backup_age = backup.latest_age_s(now)

    return {
        "status": "ok",
        "db": "ok",
        "last_reading": {"ts": last_reading, "age_s": _age_s(last_reading, now)},
        "last_strava_sync": {"ts": last_sync, "age_s": _age_s(last_sync, now)},
        "worker": {
            "alive": beat_age is not None and beat_age <= heartbeat.ALIVE_WITHIN_S,
            "last_heartbeat": last_beat,
            "age_s": beat_age,
        },
        "backup": {
            "age_s": backup_age,
            "ok": backup_age is not None and backup_age <= backup.STALE_AFTER_S,
        },
    }
