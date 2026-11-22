"""Glooko export import, using a synthetic export with the real file structure."""

import io
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.glooko import GlookoFormatError, import_glooko_zip, local_to_utc, parse_zip
from app.models import BasalSegment, Bolus, GlucoseReading, ImportRun, InsulinDailyTotal, PumpEvent

ZURICH = ZoneInfo("Europe/Zurich")
META = "Name:Test Person,Date Range:2026-10-24 - 2026-10-26"

CGM_HEADER = "Timestamp,CGM Glucose Value (mmol/l),Serial Number"
BOLUS_HEADER = (
    "Timestamp,Insulin Type,Blood Glucose Input (mmol/l),Carbs Input (g),Carbs Ratio,"
    "Insulin Delivered (U),Initial Delivery (U),Extended Delivery (U),Serial Number"
)
BASAL_HEADER = (
    "Timestamp,Insulin Type,Duration (minutes),Percentage (%),Rate,Insulin Delivered (U),"
    "Serial Number"
)
DAILY_HEADER = "Timestamp,Total Bolus (U),Total Insulin (U),Total Basal (U),Serial Number"
ALARM_HEADER = "Timestamp,Alarm/Event,Serial Number"
PUMP = "CamAPS mylife YpsoPump"


def csv_file(header: str, rows: list[str]) -> bytes:
    return ("﻿" + "\n".join([META, header, *rows]) + "\n").encode("utf-8")


def make_zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def utc(local: str) -> datetime:
    return datetime.strptime(local, "%Y-%m-%d %H:%M").replace(tzinfo=ZURICH).astimezone(UTC)


def sample_export() -> bytes:
    return make_zip(
        {
            # Deliberately misleading names: files must be identified by header.
            "a.csv": csv_file(
                CGM_HEADER,
                [
                    "2026-10-25 03:03,5.1,CamAPS Dexcom G6",
                    "2026-10-25 02:03,4.5,CamAPS Dexcom G6",  # DST fall-back hour: twice
                    "2026-10-25 02:03,6.2,CamAPS Dexcom G6",
                    "2026-10-25 01:58,6.4,CamAPS Dexcom G6",
                    "2026-10-25 01:58,6.4,CamAPS Dexcom G6",  # exact duplicate
                ],
            ),
            "folder/b.csv": csv_file(CGM_HEADER, ["2026-07-01 12:00,5.5,CamAPS Dexcom G7"]),
            "Insulin data/x.csv": csv_file(
                BOLUS_HEADER,
                [
                    f"2026-10-24 22:39,Normal,0.0,,,1.5,,,{PUMP}",
                    f"2026-10-24 22:39,Normal,0.0,8.0,,0.41,,,{PUMP}",  # same minute: merge
                    f"2026-10-24 12:00,Normal,0.0,15.0,,0.0,,,{PUMP}",  # carbs only
                    f"2026-10-24 11:00,Normal,0.0,0.0,,0.0,,,{PUMP}",  # nothing: skip
                ],
            ),
            "Insulin data/y.csv": csv_file(
                BASAL_HEADER,
                [
                    f"2026-10-24 20:01,Scheduled,10,,1.36,,{PUMP}",
                    f"2026-10-24 20:01,Scheduled,10,,0.0,,{PUMP}",  # conflict: first wins
                    f"2026-10-24 19:51,Scheduled,10,,0.8,,{PUMP}",
                ],
            ),
            "Insulin data/z.csv": csv_file(
                DAILY_HEADER, [f"2026-10-24 23:00,12.199999999999996,34.16,21.96,{PUMP}"]
            ),
            "alarms.csv": csv_file(ALARM_HEADER, [f"2026-10-24 22:57,Occlusion,{PUMP}"]),
            "bg_data_1.csv": csv_file(
                "Timestamp,Glucose Value (mmol/l),Manual Reading,Serial Number", []
            ),
        }
    )


# --- time conversion -----------------------------------------------------------------------


def test_summer_and_winter_offsets():
    summer = datetime(2026, 7, 1, 10, tzinfo=UTC)
    assert local_to_utc("2026-07-01 12:00", ZURICH) == (summer, False)
    assert local_to_utc("2026-12-01 12:00", ZURICH) == (
        datetime(2026, 12, 1, 11, tzinfo=UTC),
        False,
    )


def test_fall_back_hour_is_ambiguous_and_resolves_to_first_pass():
    ts, ambiguous = local_to_utc("2026-10-25 02:30", ZURICH)
    assert ambiguous
    assert ts == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)  # 02:30 CEST


def test_spring_forward_gap_is_not_ambiguous():
    _, ambiguous = local_to_utc("2026-03-29 02:30", ZURICH)
    assert not ambiguous


# --- parsing -------------------------------------------------------------------------------


def test_files_identified_by_header():
    parsed = parse_zip(sample_export(), ZURICH)
    assert parsed.files == {
        "a.csv": "cgm_mmol",
        "folder/b.csv": "cgm_mmol",
        "Insulin data/x.csv": "bolus",
        "Insulin data/y.csv": "basal",
        "Insulin data/z.csv": "daily",
        "alarms.csv": "alarms",
        "bg_data_1.csv": "ignored",
    }


def test_glucose_parsing_rules():
    parsed = parse_zip(sample_export(), ZURICH)
    by_ts = {r.ts: r for r in parsed.readings}
    assert set(by_ts) == {utc("2026-10-25 03:03"), utc("2026-10-25 01:58"), utc("2026-07-01 12:00")}
    assert by_ts[utc("2026-10-25 01:58")].mgdl == round(6.4 * 18.016)
    assert by_ts[utc("2026-07-01 12:00")].sensor == "CamAPS Dexcom G7"
    assert parsed.stats["glucose_dst_ambiguous_dropped"] == 2
    assert parsed.stats["exact_duplicate_rows_dropped"] == 1


def test_bolus_rules():
    parsed = parse_zip(sample_export(), ZURICH)
    by_ts = {b["ts"]: b for b in parsed.boluses}
    assert len(by_ts) == 2
    merged = by_ts[utc("2026-10-24 22:39")]
    assert merged["units"] == Decimal("1.91") and merged["carbs_g"] == Decimal("8.0")
    carbs_only = by_ts[utc("2026-10-24 12:00")]
    assert carbs_only["units"] == 0 and carbs_only["carbs_g"] == Decimal("15.0")


def test_basal_conflict_keeps_first_row():
    parsed = parse_zip(sample_export(), ZURICH)
    rates = {(b["ts_start"], b["duration_min"]): b["rate_u_per_h"] for b in parsed.basals}
    assert rates[(utc("2026-10-24 20:01"), 10)] == Decimal("1.36")
    assert parsed.stats["basal_conflicts_dropped"] == 1


def test_daily_totals_rounded_and_dated_locally():
    parsed = parse_zip(sample_export(), ZURICH)
    assert parsed.daily == [
        {
            "local_date": date(2026, 10, 24),
            "basal_u": Decimal("21.96"),
            "bolus_u": Decimal("12.20"),
            "total_u": Decimal("34.16"),
        }
    ]


def test_not_a_zip():
    with pytest.raises(GlookoFormatError):
        parse_zip(b"hello", ZURICH)


def test_zip_without_glooko_files():
    with pytest.raises(GlookoFormatError):
        parse_zip(make_zip({"other.csv": b"a,b\n1,2\n"}), ZURICH)


# --- storing -------------------------------------------------------------------------------


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def test_import_stores_everything_and_logs_run(session):
    run = import_glooko_zip(session, sample_export())
    assert run.error is None and run.finished_at is not None
    assert run.counts["glucose"] == {"rows": 3, "new": 3, "updated": 0, "skipped_near_gdh": 0}
    assert count(session, GlucoseReading) == 3
    assert count(session, Bolus) == 2
    assert count(session, BasalSegment) == 2
    assert count(session, InsulinDailyTotal) == 1
    assert count(session, PumpEvent) == 1
    assert session.scalar(select(GlucoseReading.source).limit(1)) == "glooko"


def test_reimport_is_idempotent(session):
    import_glooko_zip(session, sample_export())
    run = import_glooko_zip(session, sample_export())
    assert run.counts["glucose"]["new"] == 0
    assert run.counts["bolus"] == {"rows": 2, "new": 0, "updated": 2}
    assert count(session, GlucoseReading) == 3
    assert count(session, Bolus) == 2
    assert count(session, ImportRun) == 2


def test_gdh_wins_over_glooko(session):
    near = utc("2026-10-25 03:03") + timedelta(seconds=70)
    session.add(GlucoseReading(ts=near, mgdl=100, source="gdh"))
    session.add(GlucoseReading(ts=utc("2026-10-25 01:58"), mgdl=111, source="gdh"))  # same ts
    session.commit()

    run = import_glooko_zip(session, sample_export())

    assert run.counts["glucose"]["skipped_near_gdh"] == 2
    rows = session.execute(select(GlucoseReading.mgdl, GlucoseReading.source)).all()
    assert sorted(rows) == [(99, "glooko"), (100, "gdh"), (111, "gdh")]


def test_failed_import_is_logged_and_writes_nothing(session):
    bad = make_zip({"a.csv": csv_file(CGM_HEADER, ["not-a-date,5.0,X"])})
    with pytest.raises(ValueError):
        import_glooko_zip(session, bad)
    run = session.scalar(select(ImportRun))
    assert run.error and run.finished_at is not None
    assert count(session, GlucoseReading) == 0
