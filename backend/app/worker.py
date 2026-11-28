"""Worker process: scheduled and queued jobs (APScheduler). Run with `python -m app.worker`.

For now it only writes a heartbeat. Strava fetches, backfills and nightly jobs come later.
"""

import logging
import signal

from apscheduler.schedulers.blocking import BlockingScheduler

from app import heartbeat
from app.db import SessionLocal

log = logging.getLogger("worker")


def heartbeat_job() -> None:
    with SessionLocal() as session:
        heartbeat.beat(session)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(heartbeat_job, "interval", seconds=heartbeat.INTERVAL_S, id="heartbeat")
    heartbeat_job()  # beat once at startup so health shows the worker right away

    # Docker stops containers with SIGTERM; shut the scheduler down cleanly.
    signal.signal(signal.SIGTERM, lambda *_: scheduler.shutdown(wait=False))
    log.info("worker started")
    scheduler.start()
    log.info("worker stopped")


if __name__ == "__main__":
    main()
