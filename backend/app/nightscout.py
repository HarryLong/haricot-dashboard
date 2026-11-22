"""Nightscout-compatible upload endpoint for GlucoDataHandler (GDH).

Facts from GDH's NightscoutUploader.kt:
- POST {url}/api/v1/entries, body = JSON array of {sgv (mg/dL), date (epoch ms), dateString,
  direction, type: "sgv", ...}.
- Header `api-secret` = SHA1 hex of the trimmed secret; no header when the secret is empty.
- Only HTTP 200 counts as success; anything else is retried (GDH re-sends up to the last 24 h).

So: answer exactly 200 once the batch is stored (re-sends are harmless, inserts are
idempotent). Individual unusable entries are skipped and logged rather than failing the batch,
because a non-200 would make GDH re-send the same batch until it ages out.
"""

import hashlib
import hmac
import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.glucose import Reading, store_gdh_readings

log = logging.getLogger(__name__)
router = APIRouter()

MIN_MGDL, MAX_MGDL = 10, 1000  # matches the glucose_reading check constraint


def check_api_secret(header_value: str | None) -> bool:
    secret = get_settings().ns_api_secret.strip()
    if not secret or not header_value:
        return False  # never accept uploads while no secret is configured
    expected = hashlib.sha1(secret.encode()).hexdigest()
    return hmac.compare_digest(header_value.strip().lower(), expected)


def parse_entry(entry: Any) -> Reading | None:
    """One Nightscout entry -> Reading, or None if it is not a usable glucose value."""
    if not isinstance(entry, dict) or entry.get("type", "sgv") != "sgv":
        return None

    sgv = entry.get("sgv")
    if isinstance(sgv, bool) or not isinstance(sgv, int | float):
        return None
    mgdl = round(sgv)
    if not MIN_MGDL <= mgdl <= MAX_MGDL:
        return None

    date, date_string = entry.get("date"), entry.get("dateString")
    try:
        if isinstance(date, int | float) and not isinstance(date, bool):
            ts = datetime.fromtimestamp(date / 1000, UTC)
        elif isinstance(date_string, str):
            ts = datetime.fromisoformat(date_string)
            if ts.tzinfo is None:
                return None
            ts = ts.astimezone(UTC)
        else:
            return None
    except (ValueError, OverflowError, OSError):
        return None

    direction = entry.get("direction")
    trend = direction if isinstance(direction, str) and direction else None
    return Reading(ts=ts, mgdl=mgdl, trend=trend)


def parse_entries(body: Any) -> tuple[list[Reading], int]:
    """Returns (readings, number of skipped entries). One reading per timestamp."""
    entries = body if isinstance(body, list) else [body]
    by_ts: dict[datetime, Reading] = {}
    skipped = 0
    for entry in entries:
        reading = parse_entry(entry)
        if reading is None:
            skipped += 1
        else:
            by_ts.setdefault(reading.ts, reading)
    return list(by_ts.values()), skipped


@router.post("/api/v1/entries")
def upload_entries(
    body: Annotated[Any, Body()],
    session: Annotated[Session, Depends(get_session)],
    api_secret: Annotated[str | None, Header()] = None,
) -> list[Any]:
    if not check_api_secret(api_secret):
        raise HTTPException(status_code=401, detail="invalid api-secret")

    readings, skipped = parse_entries(body)
    inserted = store_gdh_readings(session, readings)
    if skipped:
        log.warning("GDH upload: skipped %d unusable entries", skipped)
    log.info("GDH upload: %d entries, %d new", len(readings), inserted)
    return []
