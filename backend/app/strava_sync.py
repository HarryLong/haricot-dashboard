"""Strava sync jobs, run by the worker from the `job` queue.

- strava_fetch {id}: fetch one activity (detail + streams) and upsert it. Queued by the
  webhook (HIGH priority), the backfill and the nightly check (NORMAL).
- strava_backfill {page, run_id}: list my activities 200 at a time, newest first. Each page
  stores the summaries right away (so totals and lists work within minutes) and queues a
  strava_fetch for every activity not fetched in full yet. Resumable: it is just jobs.
- strava_reconcile: nightly, the last 7 days: fetch what a missed webhook would have
  brought, drop what was deleted on Strava.
"""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import jobs, strava
from app.jobs import HIGH, NORMAL, Postpone
from app.models import Activity, ImportRun, Job

log = logging.getLogger(__name__)

PAGE_SIZE = 200
RECONCILE_DAYS = 7
FETCH = "strava_fetch"
BACKFILL = "strava_backfill"
RECONCILE = "strava_reconcile"
KINDS = [FETCH, BACKFILL, RECONCILE]


def fetch(session: Session, job: Job) -> None:
    strava_id = int(job.payload["id"])
    try:
        detail = strava.api_get(f"/activities/{strava_id}", priority=job.priority)
    except strava.NotFound:  # deleted on Strava (or never ours)
        strava.delete_activity(session, strava_id)
        session.commit()
        return
    auth = strava.auth_info(session) or {}
    owner = (detail.get("athlete") or {}).get("id")
    if auth.get("athlete_id") and owner and owner != auth["athlete_id"]:
        log.warning("activity %s belongs to another athlete; ignored", strava_id)
        return
    try:
        streams = strava.api_get(
            f"/activities/{strava_id}/streams",
            {"keys": strava.STREAM_KEYS, "key_by_type": "true"},
            priority=job.priority,
        )
    except strava.NotFound:  # manual entries have no streams
        streams = None
    strava.store_activity(session, detail, streams)
    session.commit()


def _run(session: Session, run_id: int | None) -> ImportRun:
    run = session.get(ImportRun, run_id) if run_id else None
    if run is None:
        run = ImportRun(kind=BACKFILL, counts={"listed": 0, "new": 0, "queued": 0, "pages": 0})
        session.add(run)
        session.flush()
    return run


def backfill(session: Session, job: Job) -> None:
    page = int(job.payload.get("page", 1))
    run = _run(session, job.payload.get("run_id"))
    session.commit()
    summaries = strava.api_get(
        "/athlete/activities", {"page": page, "per_page": PAGE_SIZE}, priority=NORMAL
    )
    ids = [s["id"] for s in summaries]
    detailed = set(
        session.scalars(
            select(Activity.strava_id).where(
                Activity.strava_id.in_(ids), Activity.raw["resource_state"].as_integer() >= 3
            )
        )
    )
    new = sum(strava.store_summary(session, s) for s in summaries)
    queued = 0
    for strava_id in ids:
        if strava_id not in detailed and jobs.enqueue(session, FETCH, {"id": strava_id}):
            queued += 1
    counts = dict(run.counts or {})
    counts.update(
        listed=counts.get("listed", 0) + len(ids),
        new=counts.get("new", 0) + new,
        queued=counts.get("queued", 0) + queued,
        pages=page,
    )
    run.counts = counts
    if len(summaries) == PAGE_SIZE:
        jobs.enqueue(session, BACKFILL, {"page": page + 1, "run_id": run.id})
    else:
        run.finished_at = datetime.now(UTC)
    session.commit()


def start_backfill(session: Session) -> ImportRun:
    """Queue a full backfill unless one is still listing. Commits."""
    running = session.scalar(
        select(ImportRun)
        .where(ImportRun.kind == BACKFILL, ImportRun.finished_at.is_(None))
        .order_by(ImportRun.started_at.desc())
    )
    if running:
        return running
    run = _run(session, None)
    jobs.enqueue(session, BACKFILL, {"page": 1, "run_id": run.id})
    session.commit()
    return run


def reconcile(session: Session, job: Job) -> None:
    now = datetime.now(UTC)
    since = now - timedelta(days=RECONCILE_DAYS)
    summaries: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = strava.api_get(
            "/athlete/activities",
            {"after": int(since.timestamp()), "page": page, "per_page": PAGE_SIZE},
            priority=NORMAL,
        )
        summaries += batch
        if len(batch) < PAGE_SIZE:
            break
        page += 1
    on_strava = {s["id"]: s for s in summaries}
    stored = {
        a.strava_id: a for a in session.scalars(select(Activity).where(Activity.start_ts >= since))
    }
    for strava_id, s in on_strava.items():
        a = stored.get(strava_id)
        changed = a is None or (a.name, a.sport_type, round(a.distance_m)) != (
            s.get("name") or "",
            s.get("sport_type") or s.get("type") or "Workout",
            round(float(s.get("distance") or 0)),
        )
        if changed:
            jobs.enqueue(session, FETCH, {"id": strava_id})
    for strava_id in stored.keys() - on_strava.keys():
        strava.delete_activity(session, strava_id)
    session.commit()


HANDLERS: dict[str, Callable[[Session, Job], None]] = {
    FETCH: fetch,
    BACKFILL: backfill,
    RECONCILE: reconcile,
}


def process(session: Session, budget_s: float = 50) -> int:
    """Run queued Strava jobs for up to `budget_s` seconds. Returns how many ran.

    When the background share of the rate limit is used up, only HIGH jobs run; when a
    HIGH job has to wait too, stop until the next tick."""
    if not strava.is_configured() or strava.auth_info(session) is None:
        return 0
    deadline = time.monotonic() + budget_s
    min_priority = None if strava.budget_wait(NORMAL) is None else HIGH
    done = 0
    while time.monotonic() < deadline:
        job = jobs.claim(session, KINDS, min_priority)
        if job is None:
            break
        try:
            jobs.run_one(session, job, HANDLERS[job.kind])
        except Postpone:
            if min_priority == HIGH or job.priority >= HIGH:
                break
            min_priority = HIGH
            continue
        done += 1
    return done


def queue_counts(session: Session) -> dict[str, int]:
    """Waiting and failed Strava jobs, for the status card."""
    rows = session.execute(
        select(Job.status, func.count())
        .where(Job.kind.in_(KINDS), Job.status.in_(["queued", "running", "failed"]))
        .group_by(Job.status)
    )
    counts = dict(rows.all())
    return {
        "waiting": counts.get("queued", 0) + counts.get("running", 0),
        "failed": counts.get("failed", 0),
    }


def queue_fetch(session: Session, strava_id: int) -> None:
    jobs.enqueue(session, FETCH, {"id": strava_id}, priority=HIGH)
