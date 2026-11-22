"""Infusion set changes: record (button), undo, status / due reminder, statistics.

Changes are entered by hand, so the API guards against the obvious mistakes: a second press
within 30 minutes returns the existing entry instead of adding one, and times in the future
are refused.
"""

import statistics
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_common import epoch_ms, private_router, window
from app.db import get_session
from app.models import InfusionSetChange
from app.user_settings import infusion_interval_days

router = private_router()

DUPLICATE_WINDOW = timedelta(minutes=30)
MAX_FUTURE = timedelta(minutes=5)
LATE_TOLERANCE = timedelta(hours=1)  # a change this much after the due time counts as late

SessionDep = Annotated[Session, Depends(get_session)]


class ChangeIn(BaseModel):
    ts: datetime | None = None  # default: now
    note: str | None = Field(None, max_length=200)


def _out(change: InfusionSetChange) -> dict[str, Any]:
    return {"id": change.id, "ts": epoch_ms(change.ts), "note": change.note}


def status(session: Session, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    days = infusion_interval_days(session)
    last = session.scalar(
        select(InfusionSetChange)
        .where(InfusionSetChange.ts <= now + MAX_FUTURE)
        .order_by(InfusionSetChange.ts.desc())
        .limit(1)
    )
    if last is None:
        return {"last_change": None, "interval_days": days, "due_at": None, "due_in_s": None}
    due = last.ts + timedelta(days=days)
    return {
        "last_change": _out(last),
        "interval_days": days,
        "age_s": int((now - last.ts).total_seconds()),
        "due_at": epoch_ms(due),
        "due_in_s": int((due - now).total_seconds()),  # negative = overdue
    }


@router.get("/infusion-sets/status")
def get_status(session: SessionDep) -> dict[str, Any]:
    return status(session)


@router.get("/infusion-sets")
def list_changes(
    from_: Annotated[datetime, Query(alias="from")], to: datetime, session: SessionDep
) -> dict[str, Any]:
    """Changes in [from, to) with the interval since the previous change, plus statistics."""
    start, end = window(from_, to)
    days = infusion_interval_days(session)
    changes = list(
        session.scalars(
            select(InfusionSetChange)
            .where(InfusionSetChange.ts >= start, InfusionSetChange.ts < end)
            .order_by(InfusionSetChange.ts)
        )
    )
    previous = session.scalar(
        select(InfusionSetChange)
        .where(InfusionSetChange.ts < start)
        .order_by(InfusionSetChange.ts.desc())
        .limit(1)
    )

    rows = []
    intervals: list[float] = []
    late = 0
    prev_ts = previous.ts if previous else None
    for change in changes:
        interval = None
        if prev_ts is not None:
            gap = change.ts - prev_ts
            interval = gap.total_seconds() / 86_400
            intervals.append(interval)
            if gap > timedelta(days=days) + LATE_TOLERANCE:
                late += 1
        rows.append({**_out(change), "interval_days": interval})
        prev_ts = change.ts

    return {
        "interval_days": days,
        "changes": rows,
        "stats": {
            "count": len(changes),
            "intervals": len(intervals),
            "mean_days": statistics.fmean(intervals) if intervals else None,
            "median_days": statistics.median(intervals) if intervals else None,
            "min_days": min(intervals) if intervals else None,
            "max_days": max(intervals) if intervals else None,
            "late": late,
        },
    }


@router.post("/infusion-sets")
def record_change(body: ChangeIn, response: Response, session: SessionDep) -> dict[str, Any]:
    now = datetime.now(UTC)
    ts = body.ts or now
    ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    if ts > now + MAX_FUTURE:
        raise HTTPException(status_code=422, detail="time is in the future")

    duplicate = session.scalar(
        select(InfusionSetChange).where(
            InfusionSetChange.ts.between(ts - DUPLICATE_WINDOW, ts + DUPLICATE_WINDOW)
        )
    )
    if duplicate is not None:
        response.status_code = 200
        return {"change": _out(duplicate), "created": False, "status": status(session, now)}

    change = InfusionSetChange(ts=ts, note=(body.note or "").strip() or None)
    session.add(change)
    session.commit()
    response.status_code = 201
    return {"change": _out(change), "created": True, "status": status(session, now)}


@router.delete("/infusion-sets/{change_id}", status_code=204)
def delete_change(change_id: int, session: SessionDep) -> None:
    change = session.get(InfusionSetChange, change_id)
    if change is None:
        raise HTTPException(status_code=404, detail="not found")
    session.delete(change)
    session.commit()
