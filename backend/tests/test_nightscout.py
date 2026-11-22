"""POST /api/v1/entries, as GlucoDataHandler calls it."""

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import GlucoseReading
from app.nightscout import parse_entry

SECRET_HASH = hashlib.sha1(b"test-secret").hexdigest()
HEADERS = {"api-secret": SECRET_HASH}
T0 = datetime(2026, 11, 22, 8, 0, tzinfo=UTC)


def gdh_entry(ts: datetime, sgv: int, direction: str = "Flat") -> dict:
    """An entry exactly as GDH builds it (NightscoutUploader.kt)."""
    ms = int(ts.timestamp() * 1000)
    return {
        "sgv": sgv,
        "date": ms,
        "dateString": ts.isoformat().replace("+00:00", "Z"),
        "device": "GlucoDataHandler",
        "type": "sgv",
        "noise": 1,
        "rssi": 100,
        "filtered": sgv * 1000,
        "unfiltered": sgv * 1000,
        "direction": direction,
        "delta": 0.0,
    }


def readings(session) -> list[tuple[datetime, int, str]]:
    rows = session.execute(
        select(GlucoseReading.ts, GlucoseReading.mgdl, GlucoseReading.source).order_by(
            GlucoseReading.ts
        )
    )
    return [tuple(r) for r in rows]


# --- auth ---------------------------------------------------------------------------------


def test_missing_secret_is_401(client):
    r = client.post("/api/v1/entries", json=[gdh_entry(T0, 100)])
    assert r.status_code == 401


def test_wrong_secret_is_401(client, session):
    r = client.post("/api/v1/entries", json=[gdh_entry(T0, 100)], headers={"api-secret": "x"})
    assert r.status_code == 401
    assert readings(session) == []


def test_secret_hash_is_case_insensitive(client):
    r = client.post(
        "/api/v1/entries", json=[gdh_entry(T0, 100)], headers={"api-secret": SECRET_HASH.upper()}
    )
    assert r.status_code == 200


def test_unconfigured_secret_rejects_everything(client, monkeypatch):
    from app import nightscout

    monkeypatch.setattr(nightscout.get_settings(), "ns_api_secret", "")
    empty_hash = hashlib.sha1(b"").hexdigest()
    r = client.post(
        "/api/v1/entries", json=[gdh_entry(T0, 100)], headers={"api-secret": empty_hash}
    )
    assert r.status_code == 401


# --- storing ------------------------------------------------------------------------------


def test_upload_stores_readings_and_answers_exactly_200(client, session):
    batch = [gdh_entry(T0 + timedelta(minutes=5 * i), 100 + i) for i in range(3)]
    r = client.post("/api/v1/entries", json=batch, headers=HEADERS)
    assert r.status_code == 200
    assert r.json() == []
    assert readings(session) == [
        (T0, 100, "gdh"),
        (T0 + timedelta(minutes=5), 101, "gdh"),
        (T0 + timedelta(minutes=10), 102, "gdh"),
    ]


def test_resending_overlapping_batches_is_idempotent(client, session):
    first = [gdh_entry(T0 + timedelta(minutes=i), 100 + i) for i in range(5)]
    second = [gdh_entry(T0 + timedelta(minutes=i), 100 + i) for i in range(3, 8)]
    for batch in (first, second, second):
        assert client.post("/api/v1/entries", json=batch, headers=HEADERS).status_code == 200
    assert len(readings(session)) == 8


def test_one_minute_gdh_readings_are_all_kept(client, session):
    batch = [gdh_entry(T0 + timedelta(minutes=i), 100) for i in range(4)]
    client.post("/api/v1/entries", json=batch, headers=HEADERS)
    assert len(readings(session)) == 4


def test_trend_is_stored(client, session):
    client.post("/api/v1/entries", json=[gdh_entry(T0, 100, "FortyFiveUp")], headers=HEADERS)
    assert session.scalar(select(GlucoseReading.trend)) == "FortyFiveUp"


def test_single_object_body_is_accepted(client, session):
    r = client.post("/api/v1/entries", json=gdh_entry(T0, 100), headers=HEADERS)
    assert r.status_code == 200
    assert len(readings(session)) == 1


def test_unusable_entries_are_skipped_but_batch_succeeds(client, session):
    batch = [
        gdh_entry(T0, 100),
        {"type": "mbg", "mbg": 120, "date": 1},
        {**gdh_entry(T0 + timedelta(minutes=5), 0)},
        {"sgv": 110},
    ]
    r = client.post("/api/v1/entries", json=batch, headers=HEADERS)
    assert r.status_code == 200
    assert readings(session) == [(T0, 100, "gdh")]


def test_empty_batch_is_200(client):
    assert client.post("/api/v1/entries", json=[], headers=HEADERS).status_code == 200


def test_malformed_json_is_not_200(client):
    r = client.post(
        "/api/v1/entries",
        content=b"[{not json",
        headers={**HEADERS, "Content-Type": "application/json"},
    )
    assert r.status_code != 200


# --- GDH vs Glooko dedup ------------------------------------------------------------------


def test_gdh_replaces_glooko_within_two_minutes(client, session):
    session.add_all(
        [
            GlucoseReading(ts=T0 - timedelta(minutes=2), mgdl=90, source="glooko"),
            GlucoseReading(ts=T0 + timedelta(seconds=70), mgdl=91, source="glooko"),
            GlucoseReading(ts=T0 + timedelta(minutes=3), mgdl=92, source="glooko"),
        ]
    )
    session.commit()

    client.post("/api/v1/entries", json=[gdh_entry(T0, 100)], headers=HEADERS)

    assert readings(session) == [
        (T0, 100, "gdh"),
        (T0 + timedelta(minutes=3), 92, "glooko"),
    ]


def test_gdh_replaces_glooko_at_identical_timestamp(client, session):
    session.add(GlucoseReading(ts=T0, mgdl=90, source="glooko"))
    session.commit()
    client.post("/api/v1/entries", json=[gdh_entry(T0, 100)], headers=HEADERS)
    assert readings(session) == [(T0, 100, "gdh")]


# --- parsing ------------------------------------------------------------------------------


def test_parse_falls_back_to_date_string():
    entry = {"sgv": 120, "dateString": "2026-11-22T08:00:00.000Z", "type": "sgv"}
    reading = parse_entry(entry)
    assert reading is not None and reading.ts == T0 and reading.mgdl == 120


def test_parse_rejects_naive_date_string():
    assert parse_entry({"sgv": 120, "dateString": "2026-11-22T08:00:00"}) is None


def test_parse_empty_direction_is_none():
    reading = parse_entry(gdh_entry(T0, 100, direction=""))
    assert reading is not None and reading.trend is None
