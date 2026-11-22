"""Glooko export (zip) import: glucose history, boluses + carbs, basal, daily totals, alarms.

Format facts (docs/architecture.md, "Glooko export"):
- One CSV per data type, possibly split (cgm_data_1.csv, cgm_data_2.csv, ...). Files are
  identified by their header row, never by filename.
- Each file: UTF-8 BOM, a metadata line ("Name:...,Date Range:..."; never stored), then the
  header row, then rows sorted newest first.
- Timestamps are naive local time (APP_TIMEZONE, Europe/Zurich), minute resolution.

Decisions for the awkward cases:
- DST fall-back hour (local times that occur twice): glucose readings there are dropped,
  since rows can't be assigned to the right pass; boluses, basal and alarms are kept and
  assumed to be in the first pass (summer time). Daily totals are unaffected.
- Several boluses in the same minute are merged (units and carbs summed).
- Basal segments with the same start and duration but different rates: the first row wins.
- Exact duplicate rows (all files) are dropped before anything else.

Usage (inside the app container):
    python -m app.glooko /path/to/export.zip
    python -m app.glooko - < export.zip
"""

import csv
import io
import json
import logging
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import literal_column
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.glucose import Reading, mmol_to_mgdl, store_glooko_readings
from app.models import BasalSegment, Bolus, ImportRun, InsulinDailyTotal, PumpEvent

log = logging.getLogger(__name__)

MAX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024  # guard against zip bombs; a 90-day export is ~2 MB
TS_FORMAT = "%Y-%m-%d %H:%M"
CHUNK = 2000  # rows per INSERT (Postgres allows at most 65535 bind parameters)

CGM_MMOL = "CGM Glucose Value (mmol/l)"
CGM_MGDL = "CGM Glucose Value (mg/dl)"

# Columns that identify each file kind (a file may carry more columns).
KINDS: dict[str, set[str]] = {
    "cgm_mmol": {"Timestamp", CGM_MMOL},
    "cgm_mgdl": {"Timestamp", CGM_MGDL},
    "bolus": {"Timestamp", "Insulin Type", "Carbs Input (g)", "Insulin Delivered (U)"},
    "basal": {"Timestamp", "Insulin Type", "Duration (minutes)", "Rate"},
    "daily": {"Timestamp", "Total Bolus (U)", "Total Insulin (U)", "Total Basal (U)"},
    "alarms": {"Timestamp", "Alarm/Event"},
}


class GlookoFormatError(ValueError):
    pass


# --- time ----------------------------------------------------------------------------------


def local_to_utc(text_ts: str, tz: ZoneInfo) -> tuple[datetime, bool]:
    """Naive local timestamp -> (UTC datetime, is_ambiguous).

    Ambiguous (DST fall-back) times resolve to the first occurrence (fold=0). Non-existent
    times (spring-forward gap) resolve with the pre-transition offset.
    """
    naive = datetime.strptime(text_ts.strip(), TS_FORMAT)
    first = naive.replace(tzinfo=tz, fold=0)
    second = naive.replace(tzinfo=tz, fold=1)
    if first.utcoffset() == second.utcoffset():
        return first.astimezone(UTC), False
    # Offsets differ: either ambiguous (the wall time exists twice) or non-existent.
    exists = first.astimezone(UTC).astimezone(tz).replace(tzinfo=None) == naive
    return first.astimezone(UTC), exists


# --- parsing -------------------------------------------------------------------------------


@dataclass
class ParsedExport:
    readings: list[Reading] = field(default_factory=list)
    boluses: list[dict[str, Any]] = field(default_factory=list)
    basals: list[dict[str, Any]] = field(default_factory=list)
    daily: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    stats: Counter = field(default_factory=Counter)
    files: dict[str, str] = field(default_factory=dict)  # member name -> kind / "ignored"


def _dec(value: str) -> Decimal | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"not a number: {value!r}") from exc


def read_csv(raw: bytes) -> tuple[list[str], list[dict[str, str]]]:
    """Decode one export CSV: strip BOM, skip the metadata line, return (header, rows)."""
    text_ = raw.decode("utf-8-sig")
    lines = text_.splitlines()
    if lines and lines[0].startswith("Name:"):
        lines = lines[1:]
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    rows = list(reader)
    return list(reader.fieldnames or []), rows


def detect_kind(header: list[str]) -> str | None:
    columns = {h.strip() for h in header}
    for kind, required in KINDS.items():
        if required <= columns:
            return kind
    return None


def parse_zip(data: bytes, tz: ZoneInfo) -> ParsedExport:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise GlookoFormatError("not a zip file") from exc

    members = [m for m in archive.infolist() if m.filename.lower().endswith(".csv")]
    if sum(m.file_size for m in members) > MAX_UNCOMPRESSED_BYTES:
        raise GlookoFormatError("zip contents too large")

    out = ParsedExport()
    grouped: dict[str, list[dict[str, str]]] = {}
    for member in members:
        header, rows = read_csv(archive.read(member))
        kind = detect_kind(header)
        if kind is None:
            out.files[member.filename] = "ignored"
            if rows:
                out.stats["ignored_rows"] += len(rows)
                log.warning("Glooko: unrecognised file %s with %d rows", member.filename, len(rows))
            continue
        out.files[member.filename] = kind
        bucket = grouped.setdefault(kind, [])
        seen = {tuple(r.items()) for r in bucket}
        for row in rows:
            key = tuple(row.items())
            if key in seen:
                out.stats["exact_duplicate_rows_dropped"] += 1
                continue
            seen.add(key)
            bucket.append(row)

    if not grouped:
        raise GlookoFormatError("no recognised Glooko files in the zip")

    _parse_cgm(grouped.get("cgm_mmol", []), CGM_MMOL, tz, out)
    _parse_cgm(grouped.get("cgm_mgdl", []), CGM_MGDL, tz, out)
    _parse_bolus(grouped.get("bolus", []), tz, out)
    _parse_basal(grouped.get("basal", []), tz, out)
    _parse_daily(grouped.get("daily", []), out)
    _parse_alarms(grouped.get("alarms", []), tz, out)
    return out


def _parse_cgm(rows: list[dict[str, str]], column: str, tz: ZoneInfo, out: ParsedExport) -> None:
    by_ts: dict[datetime, Reading] = {}
    for row in rows:
        ts, ambiguous = local_to_utc(row["Timestamp"], tz)
        if ambiguous:
            out.stats["glucose_dst_ambiguous_dropped"] += 1
            continue
        value = float(row[column])
        mgdl = mmol_to_mgdl(value) if column == CGM_MMOL else round(value)
        sensor = (row.get("Serial Number") or "").strip() or None
        reading = Reading(ts=ts, mgdl=mgdl, sensor=sensor)
        if ts in by_ts:
            out.stats["glucose_conflicts_dropped"] += 1  # same minute, different value
        else:
            by_ts[ts] = reading
    out.readings.extend(by_ts.values())


def _parse_bolus(rows: list[dict[str, str]], tz: ZoneInfo, out: ParsedExport) -> None:
    by_ts: dict[datetime, dict[str, Any]] = {}
    for row in rows:
        ts, ambiguous = local_to_utc(row["Timestamp"], tz)
        out.stats["bolus_dst_ambiguous_kept"] += ambiguous
        units = _dec(row["Insulin Delivered (U)"]) or Decimal(0)
        carbs = _dec(row["Carbs Input (g)"]) or None  # 0 g means "no carbs"
        if units == 0 and carbs is None:
            continue
        existing = by_ts.get(ts)
        if existing is None:
            by_ts[ts] = {"ts": ts, "units": units, "carbs_g": carbs, "source": "glooko"}
        else:
            out.stats["bolus_same_minute_merged"] += 1
            existing["units"] += units
            if carbs is not None:
                existing["carbs_g"] = (existing["carbs_g"] or Decimal(0)) + carbs
    out.boluses.extend(by_ts.values())


def _parse_basal(rows: list[dict[str, str]], tz: ZoneInfo, out: ParsedExport) -> None:
    by_key: dict[tuple[datetime, int], dict[str, Any]] = {}
    for row in rows:
        ts, ambiguous = local_to_utc(row["Timestamp"], tz)
        out.stats["basal_dst_ambiguous_kept"] += ambiguous
        duration = int(row["Duration (minutes)"])
        rate = _dec(row["Rate"])
        if rate is None:
            continue
        key = (ts, duration)
        if key in by_key:
            if by_key[key]["rate_u_per_h"] != rate:
                out.stats["basal_conflicts_dropped"] += 1
            continue
        by_key[key] = {"ts_start": ts, "duration_min": duration, "rate_u_per_h": rate}
    out.basals.extend(by_key.values())


def _units(value: str) -> Decimal | None:
    """Daily totals carry float noise (12.199999999999996); round to 0.01 U."""
    parsed = _dec(value)
    return None if parsed is None else parsed.quantize(Decimal("0.01"))


def _parse_daily(rows: list[dict[str, str]], out: ParsedExport) -> None:
    by_date: dict[date, dict[str, Any]] = {}
    for row in rows:
        # The daily row is stamped 23:00 local time on the day it covers.
        local_date = datetime.strptime(row["Timestamp"].strip(), TS_FORMAT).date()
        by_date[local_date] = {
            "local_date": local_date,
            "basal_u": _units(row["Total Basal (U)"]),
            "bolus_u": _units(row["Total Bolus (U)"]),
            "total_u": _units(row["Total Insulin (U)"]),
        }
    out.daily.extend(by_date.values())


def _parse_alarms(rows: list[dict[str, str]], tz: ZoneInfo, out: ParsedExport) -> None:
    by_key: dict[tuple[datetime, str], dict[str, Any]] = {}
    for row in rows:
        ts, _ = local_to_utc(row["Timestamp"], tz)
        kind = row["Alarm/Event"].strip()
        device = (row.get("Serial Number") or "").strip() or None
        by_key.setdefault((ts, kind), {"ts": ts, "type": kind, "device": device})
    out.events.extend(by_key.values())


# --- storing -------------------------------------------------------------------------------


def _upsert(session: Session, model, rows: list[dict[str, Any]], keys: list[str]) -> dict:
    """Chunked INSERT ... ON CONFLICT DO UPDATE; returns new/updated counts."""
    new = updated = 0
    for start in range(0, len(rows), CHUNK):
        chunk = rows[start : start + CHUNK]
        stmt = insert(model).values(chunk)
        update_cols = {c: stmt.excluded[c] for c in chunk[0] if c not in keys}
        stmt = stmt.on_conflict_do_update(index_elements=keys, set_=update_cols).returning(
            literal_column("(xmax = 0)")
        )
        for (inserted,) in session.execute(stmt):
            new += inserted
            updated += not inserted
    return {"new": new, "updated": updated}


def store(session: Session, parsed: ParsedExport) -> dict[str, Any]:
    """Write everything in the caller's transaction; returns counts for import_run."""
    return {
        "files": parsed.files,
        "glucose": {"rows": len(parsed.readings)} | store_glooko_readings(session, parsed.readings),
        "bolus": {"rows": len(parsed.boluses)} | _upsert(session, Bolus, parsed.boluses, ["ts"]),
        "basal": {"rows": len(parsed.basals)}
        | _upsert(session, BasalSegment, parsed.basals, ["ts_start", "duration_min"]),
        "daily_totals": {"rows": len(parsed.daily)}
        | _upsert(session, InsulinDailyTotal, parsed.daily, ["local_date"]),
        "pump_events": {"rows": len(parsed.events)}
        | _upsert(session, PumpEvent, parsed.events, ["ts", "type"]),
        "notes": {k: v for k, v in sorted(parsed.stats.items()) if v},
    }


def import_glooko_zip(session: Session, data: bytes, source_name: str | None = None) -> ImportRun:
    """Parse and store a Glooko export. All-or-nothing; the attempt is logged in import_run
    (with the uploaded file name, when given)."""
    file_info = {"file": source_name} if source_name else {}
    run = ImportRun(kind="glooko", counts=file_info or None)
    session.add(run)
    session.commit()
    try:
        parsed = parse_zip(data, ZoneInfo(get_settings().app_timezone))
        run.counts = file_info | store(session, parsed)
        run.finished_at = datetime.now(UTC)
        session.commit()
    except Exception as exc:
        session.rollback()
        run.error = f"{type(exc).__name__}: {exc}"
        run.finished_at = datetime.now(UTC)
        session.commit()
        raise
    return run


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if len(argv) != 2:
        print("usage: python -m app.glooko <export.zip | ->", file=sys.stderr)
        return 2
    data = sys.stdin.buffer.read() if argv[1] == "-" else Path(argv[1]).read_bytes()

    from app.db import SessionLocal  # imported here so parsing stays usable without a DB

    with SessionLocal() as session:
        run = import_glooko_zip(session, data, None if argv[1] == "-" else Path(argv[1]).name)
        print(json.dumps({"import_run": run.id, **(run.counts or {})}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
