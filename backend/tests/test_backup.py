"""Nightly backup: file naming, retention, download endpoint, health."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app import backup
from app.config import get_settings


@pytest.fixture
def backup_root(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "backup_dir", lambda: tmp_path)
    return tmp_path


def fake_dump(content: bytes = b"PGDMP fake"):
    def dump(target: Path) -> None:
        target.write_bytes(content)

    return dump


def test_run_backup_names_by_local_date_and_keeps_monthly(backup_root):
    # 23:30 UTC on 31 Oct is already 1 Nov in Zurich.
    path = backup.run_backup(datetime(2026, 10, 31, 23, 30, tzinfo=UTC), dump=fake_dump())
    assert path == backup_root / "daily" / "haricot-2026-11-01.dump"
    assert path.read_bytes() == b"PGDMP fake"
    assert (backup_root / "monthly" / "haricot-2026-11.dump").exists()
    assert not list(backup_root.rglob("*.tmp"))


def test_same_day_replaces_and_monthly_keeps_first(backup_root):
    day = datetime(2026, 11, 5, 2, 0, tzinfo=UTC)
    backup.run_backup(day, dump=fake_dump(b"first"))
    backup.run_backup(day + timedelta(hours=1), dump=fake_dump(b"second"))
    assert (backup_root / "daily" / "haricot-2026-11-05.dump").read_bytes() == b"second"
    assert (backup_root / "monthly" / "haricot-2026-11.dump").read_bytes() == b"first"


def test_retention(backup_root):
    start = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)
    for i in range(400):
        backup.run_backup(start + timedelta(days=i), dump=fake_dump())
    daily = sorted(p.name for p in (backup_root / "daily").iterdir())
    monthly = sorted(p.name for p in (backup_root / "monthly").iterdir())
    assert len(daily) == backup.DAILY_KEEP and daily[-1] == "haricot-2027-02-04.dump"
    assert len(monthly) == backup.MONTHLY_KEEP
    assert monthly[0] == "haricot-2026-03.dump" and monthly[-1] == "haricot-2027-02.dump"


def test_failed_dump_leaves_no_file(backup_root):
    def broken(target: Path) -> None:
        target.write_bytes(b"half")
        raise RuntimeError("pg_dump failed")

    with pytest.raises(RuntimeError):
        backup.run_backup(dump=broken)
    assert not list((backup_root / "daily").iterdir())
    assert backup.latest() is None


def test_status_and_download(client, backup_root):
    r = client.get("/api/backups").json()
    assert r["latest"] is None and r["last_download"] is None
    assert client.get("/api/backups/latest").status_code == 404

    backup.run_backup(datetime(2026, 11, 27, 2, 30, tzinfo=UTC), dump=fake_dump(b"old"))
    backup.run_backup(datetime(2026, 11, 28, 2, 30, tzinfo=UTC), dump=fake_dump(b"new"))
    r = client.get("/api/backups/latest")
    assert r.status_code == 200 and r.content == b"new"
    assert 'filename="haricot-2026-11-28.dump"' in r.headers["content-disposition"]

    status = client.get("/api/backups").json()
    assert status["latest"]["file"] == "haricot-2026-11-28.dump"
    assert status["latest"]["bytes"] == 3 and status["latest"]["age_s"] < 60
    assert status["daily_count"] == 2 and status["monthly_count"] == 1
    assert status["last_download"]["file"] == "haricot-2026-11-28.dump"
    assert status["last_download"]["age_s"] < 60


def test_health_reports_backup_age(client, backup_root):
    assert client.get("/api/health").json()["backup"] == {"age_s": None, "ok": False}
    backup.run_backup(dump=fake_dump())
    assert client.get("/api/health").json()["backup"]["ok"] is True


@pytest.mark.skipif(
    not Path(get_settings().pg_dump_path).exists(), reason="pg_dump 16 not installed here"
)
def test_real_pg_dump(backup_root):
    path = backup.run_backup()
    assert path.read_bytes()[:5] == b"PGDMP"
