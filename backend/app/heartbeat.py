"""Worker heartbeat, stored in the `setting` table so /api/health can see it."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Setting

KEY = "worker.heartbeat"
INTERVAL_S = 300  # every 5 min: few writes on the Pi's SSD
ALIVE_WITHIN_S = 3 * INTERVAL_S  # "alive" tolerates two missed beats


def beat(session: Session) -> None:
    now = datetime.now(UTC).isoformat()
    stmt = insert(Setting).values(key=KEY, value={"ts": now})
    stmt = stmt.on_conflict_do_update(index_elements=[Setting.key], set_={"value": {"ts": now}})
    session.execute(stmt)
    session.commit()


def last_beat(session: Session) -> datetime | None:
    value = session.scalar(select(Setting.value).where(Setting.key == KEY))
    return datetime.fromisoformat(value["ts"]) if value else None
