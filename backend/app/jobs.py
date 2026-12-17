"""Work queue in the `job` table, run by the worker (no Redis at this scale).

Jobs are claimed with FOR UPDATE SKIP LOCKED, highest priority first, then oldest. A failing
job is retried with growing delays; after MAX_ATTEMPTS it stays `failed` with its error.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models import Job

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
KEEP_DONE = timedelta(days=7)

# Priorities: something I just did beats catching up on history.
HIGH = 10
NORMAL = 0


class Postpone(Exception):  # noqa: N818 (a signal, not an error)
    """Raised by a handler to put its job back until `until` (e.g. a rate limit)."""

    def __init__(self, until: datetime, reason: str) -> None:
        super().__init__(reason)
        self.until = until


def enqueue(
    session: Session,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    priority: int = NORMAL,
    run_after: datetime | None = None,
) -> Job | None:
    """Queue a job unless the same one is already waiting (then raise its priority).

    Returns the new job, or None when an identical queued job existed. Does not commit."""
    payload = payload or {}
    existing = session.scalar(
        select(Job)
        .where(Job.kind == kind, Job.status == "queued", Job.payload == payload)
        .with_for_update()
    )
    if existing:
        if priority > existing.priority:
            existing.priority = priority
        return None
    job = Job(kind=kind, payload=payload, priority=priority)
    if run_after:
        job.run_after = run_after
    session.add(job)
    session.flush()
    return job


def claim(session: Session, kinds: list[str] | None = None, min_priority: int | None = None):
    """Take the next runnable job (marks it running and commits), or None."""
    now = datetime.now(UTC)
    query = select(Job).where(Job.status == "queued", Job.run_after <= now)
    if kinds is not None:
        query = query.where(Job.kind.in_(kinds))
    if min_priority is not None:
        query = query.where(Job.priority >= min_priority)
    job = session.scalar(
        query.order_by(Job.priority.desc(), Job.run_after, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = "running"
    job.started_at = now
    job.attempts += 1
    session.commit()
    return job


def run_one(session: Session, job: Job, handler: Callable[[Session, Job], None]) -> None:
    """Run a claimed job and record the outcome."""
    try:
        handler(session, job)
    except Postpone as p:
        session.rollback()
        job.status = "queued"
        job.attempts -= 1  # waiting for a rate limit is not a failure
        job.run_after = p.until
        job.error = str(p)
        session.commit()
        raise
    except Exception as exc:
        session.rollback()
        log.exception("job %s (%s) failed", job.id, job.kind)
        job.error = f"{type(exc).__name__}: {exc}"[:2000]
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            job.finished_at = datetime.now(UTC)
        else:
            job.status = "queued"
            job.run_after = datetime.now(UTC) + timedelta(minutes=2**job.attempts)
        session.commit()
        return
    job.status = "done"
    job.error = None
    job.finished_at = datetime.now(UTC)
    session.commit()


def recover(session: Session) -> int:
    """At worker start: jobs left `running` by a crash go back to the queue."""
    result = session.execute(update(Job).where(Job.status == "running").values(status="queued"))
    session.commit()
    return result.rowcount


def prune(session: Session) -> None:
    """Forget finished jobs after a week (failed ones stay for a look)."""
    cutoff = datetime.now(UTC) - KEEP_DONE
    session.execute(delete(Job).where(Job.status == "done", Job.finished_at < cutoff))
    session.commit()
