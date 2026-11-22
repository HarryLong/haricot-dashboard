"""Shared bits for the private dashboard API."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException

from app.auth import require_access

MAX_RANGE = timedelta(days=400)


def private_router() -> APIRouter:
    """Router whose endpoints all require a valid Cloudflare Access token."""
    return APIRouter(prefix="/api", dependencies=[Depends(require_access)])


def window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    """Validate a [from, to) query window; naive datetimes are taken as UTC."""
    start = start if start.tzinfo else start.replace(tzinfo=UTC)
    end = end if end.tzinfo else end.replace(tzinfo=UTC)
    if end <= start:
        raise HTTPException(status_code=422, detail="'to' must be after 'from'")
    if end - start > MAX_RANGE:
        raise HTTPException(status_code=422, detail="window longer than 400 days")
    return start, end


def epoch_ms(ts: datetime) -> int:
    return int(ts.timestamp() * 1000)


def num(value: Decimal | float | None) -> float | None:
    return None if value is None else float(value)
