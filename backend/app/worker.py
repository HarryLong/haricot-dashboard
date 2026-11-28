"""Worker process: scheduled and queued jobs (APScheduler). Run with `python -m app.worker`.

Jobs: heartbeat (every 5 min), nightly database backup (03:30 local). Strava fetches and
backfills come later.
"""

import logging
import signal

from apscheduler.schedulers.blocking import BlockingScheduler

from app import backup, heartbeat
from app.config import get_settings
from app.db import SessionLocal

log = logging.getLogger("worker")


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
