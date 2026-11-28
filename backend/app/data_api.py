"""Data page API: Glooko upload, import history, data status, backup download.

The upload takes the raw zip as the request body with Content-Type application/zip. That is
not a "simple" content type, so a page on another site cannot send it cross-origin without a
CORS preflight (which this app never grants): no CSRF on top of Cloudflare Access.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import backup
from app.api_common import epoch_ms, private_router
from app.db import get_session
from app.glooko import GlookoFormatError, import_glooko_zip
from app.models import (
    BasalSegment,
    Bolus,
    GlucoseReading,
    ImportRun,
    InsulinDailyTotal,
    PumpEvent,
)

router = private_router()

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # a 90-day export is ~2 MB
ZIP_TYPES = {"application/zip", "application/x-zip-compressed"}
GAP_MINUTES = 30

SessionDep = Annotated[Session, Depends(get_session)]


def _run_out(run: ImportRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "kind": run.kind,
        "started_at": epoch_ms(run.started_at),
        "finished_at": epoch_ms(run.finished_at) if run.finished_at else None,
        "counts": run.counts,
        "error": run.error,
    }


@router.post("/import/glooko")
async def upload_glooko(
    request: Request,
    session: SessionDep,
    filename: Annotated[str | None, Query(max_length=200)] = None,
) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in ZIP_TYPES:
        raise HTTPException(status_code=415, detail="send the Glooko export as application/zip")

    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="file too large (max 50 MB)")
    if not data:
        raise HTTPException(status_code=422, detail="empty upload")

    try:
        run = import_glooko_zip(session, bytes(data), source_name=filename)
    except GlookoFormatError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:  # unparsable rows in a recognised file
        raise HTTPException(status_code=422, detail=f"could not read the export: {exc}") from exc
    return _run_out(run)


@router.get("/import/runs")
def list_runs(
    session: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[dict[str, Any]]:
    runs = session.scalars(select(ImportRun).order_by(ImportRun.started_at.desc()).limit(limit))
    return [_run_out(r) for r in runs]


@router.get("/backups")
def backup_status(session: SessionDep) -> dict[str, Any]:
    return backup.status(session)


@router.get("/backups/latest")
def download_latest_backup(session: SessionDep) -> FileResponse:
    """The newest nightly backup as a file download; remembers when it was last downloaded."""
    path = backup.latest()
    if path is None:
        raise HTTPException(status_code=404, detail="no backup yet")
    backup.mark_downloaded(session, path.name)
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


@router.get("/data/summary")
def data_summary(session: SessionDep) -> dict[str, Any]:
    """What is stored per source and up to when, plus recent gaps in glucose."""
    now = datetime.now(UTC)

    def span(model, column, where=None) -> dict[str, Any]:
        query = select(func.count(), func.min(column), func.max(column)).select_from(model)
        if where is not None:
            query = query.where(where)
        count, first, last = session.execute(query).one()
        return {
            "count": count,
            "first": epoch_ms(first) if first else None,
            "last": epoch_ms(last) if last else None,
        }

    days = session.execute(
        select(
            func.count(),
            func.min(InsulinDailyTotal.local_date),
            func.max(InsulinDailyTotal.local_date),
        )
    ).one()

    since = now - timedelta(days=7)
    gaps = session.execute(
        text(
            "SELECT prev, ts FROM ("
            "  SELECT ts, lag(ts) OVER (ORDER BY ts) AS prev FROM glucose_reading"
            "  WHERE ts >= :since) g"
            " WHERE ts - prev > make_interval(mins => :gap) ORDER BY ts DESC"
        ),
        {"since": since, "gap": GAP_MINUTES},
    ).all()
    last_reading = session.scalar(select(func.max(GlucoseReading.ts)))
    if last_reading is not None and now - last_reading > timedelta(minutes=GAP_MINUTES):
        gaps.insert(0, (last_reading, None))  # ongoing gap up to now

    return {
        "glucose_gdh": span(GlucoseReading, GlucoseReading.ts, GlucoseReading.source == "gdh"),
        "glucose_glooko": span(
            GlucoseReading, GlucoseReading.ts, GlucoseReading.source == "glooko"
        ),
        "boluses": span(Bolus, Bolus.ts),
        "basal": span(BasalSegment, BasalSegment.ts_start),
        "pump_events": span(PumpEvent, PumpEvent.ts),
        "daily_totals": {
            "count": days[0],
            "first": days[1].isoformat() if days[1] else None,
            "last": days[2].isoformat() if days[2] else None,
        },
        "last_reading_age_s": int((now - last_reading).total_seconds()) if last_reading else None,
        "gaps_7d": [
            {
                "from": epoch_ms(start),
                "to": epoch_ms(end) if end else None,
                "minutes": int(((end or now) - start).total_seconds() // 60),
            }
            for start, end in gaps
        ],
    }
