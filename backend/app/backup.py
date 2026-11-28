"""Nightly database backup (run by the worker) and the files the Data page offers for download.

Each night `pg_dump -Fc` writes the whole database to BACKUP_DIR/daily/haricot-YYYY-MM-DD.dump
(local date); the first backup of each month is also kept in monthly/. Retention: 14 daily,
12 monthly. Off-site copies are manual: the user downloads the latest file on the Data page and
puts it in Proton Drive (end-to-end encrypted). The files are not encrypted here: on the Pi they
sit next to the database they copy.

Restore: `pg_restore --clean --if-exists -d <db> haricot-YYYY-MM-DD.dump` (docs/pi-setup-plan.md).
"""

import logging
import os
import shutil
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Setting

log = logging.getLogger(__name__)

PREFIX = "haricot-"
DAILY_KEEP = 14
MONTHLY_KEEP = 12
# The worker runs the backup if the newest one is older than this at startup (Pi was off at
# the scheduled time); the Data page warns past it too.
STALE_AFTER_S = 26 * 3600
LAST_DOWNLOAD_KEY = "backup.last_download"


def backup_dir() -> Path:
    return Path(get_settings().backup_dir)


def pg_dump(target: Path) -> None:
    """Dump the app database in pg_dump's custom format (compressed, for pg_restore)."""
    s = get_settings()
    cmd = [
        s.pg_dump_path,
        "--format=custom",
        f"--host={s.postgres_host}",
        f"--port={s.postgres_port}",
        f"--username={s.postgres_user}",
        f"--dbname={s.postgres_db}",
        f"--file={target}",
    ]
    env = {**os.environ, "PGPASSWORD": s.postgres_password}
    result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=900)
    if result.returncode != 0:
        raise RuntimeError(f"pg_dump failed ({result.returncode}): {result.stderr.strip()}")


def _files(folder: Path) -> list[Path]:
    """Backups in a folder, oldest first (the date in the name sorts chronologically)."""
    return sorted(folder.glob(f"{PREFIX}*.dump")) if folder.is_dir() else []


def _prune(folder: Path, keep: int) -> None:
    for old in _files(folder)[:-keep]:
        old.unlink()
        log.info("backup pruned: %s", old.name)


def run_backup(now: datetime | None = None, dump: Callable[[Path], None] = pg_dump) -> Path:
    """Write today's backup (replacing an earlier one from the same day) and apply retention."""
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(get_settings().app_timezone))
    daily, monthly = backup_dir() / "daily", backup_dir() / "monthly"
    daily.mkdir(parents=True, exist_ok=True)
    monthly.mkdir(parents=True, exist_ok=True)

    target = daily / f"{PREFIX}{local:%Y-%m-%d}.dump"
    tmp = target.with_name(target.name + ".tmp")  # never offer a half-written file
    try:
        dump(tmp)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)

    month_file = monthly / f"{PREFIX}{local:%Y-%m}.dump"
    if not month_file.exists():
        shutil.copy2(target, month_file)

    _prune(daily, DAILY_KEEP)
    _prune(monthly, MONTHLY_KEEP)
    log.info("backup written: %s (%d bytes)", target.name, target.stat().st_size)
    return target


def latest() -> Path | None:
    files = _files(backup_dir() / "daily")
    return files[-1] if files else None


def latest_age_s(now: datetime | None = None) -> int | None:
    path = latest()
    if path is None:
        return None
    return int((now or datetime.now(UTC)).timestamp() - path.stat().st_mtime)


def mark_downloaded(session: Session, name: str) -> None:
    value = {"ts": datetime.now(UTC).isoformat(), "file": name}
    stmt = insert(Setting).values(key=LAST_DOWNLOAD_KEY, value=value)
    session.execute(stmt.on_conflict_do_update(index_elements=[Setting.key], set_={"value": value}))
    session.commit()


def status(session: Session) -> dict[str, Any]:
    now = datetime.now(UTC)
    path = latest()
    downloaded = session.scalar(select(Setting.value).where(Setting.key == LAST_DOWNLOAD_KEY))
    last_download = None
    if downloaded:
        ts = datetime.fromisoformat(downloaded["ts"])
        last_download = {
            "ts": int(ts.timestamp() * 1000),
            "age_s": int((now - ts).total_seconds()),
            "file": downloaded.get("file"),
        }
    return {
        "latest": None
        if path is None
        else {
            "file": path.name,
            "ts": int(path.stat().st_mtime * 1000),
            "age_s": latest_age_s(now),
            "bytes": path.stat().st_size,
        },
        "daily_count": len(_files(backup_dir() / "daily")),
        "monthly_count": len(_files(backup_dir() / "monthly")),
        "daily_keep": DAILY_KEEP,
        "monthly_keep": MONTHLY_KEEP,
        "stale_after_s": STALE_AFTER_S,
        "last_download": last_download,
    }
