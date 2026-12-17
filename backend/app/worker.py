"""Worker process: scheduled and queued jobs (APScheduler). Run with `python -m app.worker`.

Jobs: heartbeat (every 5 min), nightly database backup (03:30 local), the `job` queue
(Strava fetches and backfill, every 20 s), nightly Strava check of the last 7 days (04:15).
"""

import logging
import signal

from apscheduler.schedulers.blocking import BlockingScheduler

from app import backup, heartbeat, jobs, strava, strava_sync
from app.config import get_settings
from app.db import SessionLocal

log = logging.getLogger("worker")
QUEUE_INTERVAL_S = 20


def queue_job() -> None:
    try:
        with SessionLocal() as session:
            ran = strava_sync.process(session, budget_s=QUEUE_INTERVAL_S * 3)
        if ran:
            log.info("ran %d Strava job(s)", ran)
    except Exception:
        log.exception("job queue failed")


def reconcile_job() -> None:
    with SessionLocal() as session:
        if strava.is_configured() and strava.auth_info(session):
            jobs.enqueue(session, strava_sync.RECONCILE)
            session.commit()
        jobs.prune(session)


def heartbeat_job() -> None:
    with SessionLocal() as session:
        heartbeat.beat(session)


def backup_job() -> None:
    try:
        backup.run_backup()
    except Exception:
        log.exception("backup failed")  # the Data page shows the backup going stale


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(heartbeat_job, "interval", seconds=heartbeat.INTERVAL_S, id="heartbeat")
    scheduler.add_job(
        backup_job,
        "cron",
        hour=3,
        minute=30,
        timezone=get_settings().app_timezone,
        id="backup",
        misfire_grace_time=3600,
    )
    # max_instances=1: a long run (backfill) simply skips the next ticks.
    scheduler.add_job(
        queue_job, "interval", seconds=QUEUE_INTERVAL_S, id="queue", max_instances=1, coalesce=True
    )
    scheduler.add_job(
        reconcile_job,
        "cron",
        hour=4,
        minute=15,
        timezone=get_settings().app_timezone,
        id="strava_reconcile",
        misfire_grace_time=3600,
    )
    with SessionLocal() as session:
        if requeued := jobs.recover(session):
            log.info("re-queued %d job(s) left running by the last stop", requeued)
    heartbeat_job()  # beat once at startup so health shows the worker right away
    age = backup.latest_age_s()
    if age is None or age > backup.STALE_AFTER_S:
        backup_job()  # missed the nightly run (machine was off) or first start

    # Docker stops containers with SIGTERM; shut the scheduler down cleanly.
    signal.signal(signal.SIGTERM, lambda *_: scheduler.shutdown(wait=False))
    log.info("worker started")
    scheduler.start()
    log.info("worker stopped")


if __name__ == "__main__":
    main()
