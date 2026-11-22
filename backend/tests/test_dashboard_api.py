"""Private dashboard endpoints (requests come from 'localhost', allowed in tests)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.glucose_api import bucket_minutes
from app.models import BasalSegment, Bolus, GlucoseReading, InsulinDailyTotal, PumpEvent

T0 = datetime(2026, 11, 1, 12, tzinfo=UTC)


def ms(ts: datetime) -> int:
    return int(ts.timestamp() * 1000)


def iso(ts: datetime) -> str:
    return ts.isoformat().replace("+00:00", "Z")


def q(start: datetime, end: datetime) -> str:
    return f"from={iso(start)}&to={iso(end)}"


def add_readings(session, values, start=T0, step=timedelta(minutes=5), source="gdh"):
    session.add_all(
        GlucoseReading(ts=start + i * step, mgdl=v, source=source) for i, v in enumerate(values)
    )
    session.commit()


def test_bucket_sizes():
    assert bucket_minutes(T0, T0 + timedelta(days=1)) == 0
    assert bucket_minutes(T0, T0 + timedelta(days=14)) == 0
    assert bucket_minutes(T0, T0 + timedelta(days=30)) == 10
    assert bucket_minutes(T0, T0 + timedelta(days=90)) == 30


def test_glucose_raw(client, session):
    add_readings(session, [100, 110, 120])
    r = client.get(f"/api/glucose?{q(T0, T0 + timedelta(hours=1))}")
    assert r.status_code == 200
    assert r.json() == {
        "bucket_minutes": 0,
        "ts": [ms(T0), ms(T0 + timedelta(minutes=5)), ms(T0 + timedelta(minutes=10))],
        "mgdl": [100, 110, 120],
    }


def test_glucose_window_is_half_open(client, session):
    add_readings(session, [100, 110])
    r = client.get(f"/api/glucose?{q(T0, T0 + timedelta(minutes=5))}")
    assert r.json()["mgdl"] == [100]


def test_glucose_bucketed_for_long_ranges(client, session):
    add_readings(session, [100] * 6 + [200] * 6, start=datetime(2026, 11, 1, tzinfo=UTC))
    r = client.get(
        f"/api/glucose?{q(datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 12, 30, tzinfo=UTC))}"
    )
    body = r.json()
    assert body["bucket_minutes"] == 30
    assert body["mgdl"] == [100, 200]
    assert body["ts"][0] == ms(datetime(2026, 11, 1, 0, 15, tzinfo=UTC))  # bucket centre


def test_bad_windows(client):
    assert client.get(f"/api/glucose?{q(T0, T0)}").status_code == 422
    assert client.get(f"/api/glucose?{q(T0, T0 + timedelta(days=500))}").status_code == 422
    assert client.get("/api/glucose?from=yesterday&to=today").status_code == 422


def test_latest(client, session):
    assert client.get("/api/glucose/latest").json()["mgdl"] is None
    add_readings(session, [100, 110])
    session.query(GlucoseReading).filter_by(mgdl=110).update({"trend": "FortyFiveUp"})
    session.commit()
    body = client.get("/api/glucose/latest").json()
    assert body["mgdl"] == 110 and body["trend"] == "FortyFiveUp"
    assert body["delta_5min_mgdl"] == 10.0
    assert body["age_s"] > 0


def test_metrics_endpoint(client, session):
    add_readings(session, [100] * 12)
    body = client.get(f"/api/metrics?{q(T0, T0 + timedelta(hours=1))}").json()
    assert body["readings"] == 12 and body["time_in_range_pct"] == 100


def test_agp_uses_local_time_slots(client, session):
    # 12:00 UTC on 1 Nov = 13:00 Zurich -> slot 52
    add_readings(session, [100, 120, 140], step=timedelta(days=1))
    body = client.get(f"/api/agp?{q(T0, T0 + timedelta(days=3))}").json()
    assert len(body["p50"]) == 96
    assert body["p50"][52] == 120
    assert body["p5"][52] == 102  # percentile_cont interpolates
    assert body["p50"][0] is None
    assert body["days"] == 3


def test_insulin_flags_inconsistent_days(client, session):
    def local(day: int, hour: int) -> datetime:
        return datetime(2026, 10, day, hour, tzinfo=UTC) - timedelta(hours=2)  # CEST = UTC+2

    session.add_all(
        [
            Bolus(ts=local(19, 12), units=Decimal("5.0"), carbs_g=Decimal("40"), source="glooko"),
            Bolus(ts=local(20, 12), units=Decimal("11.5"), carbs_g=None, source="glooko"),
            BasalSegment(ts_start=local(20, 0), duration_min=600, rate_u_per_h=Decimal("1.0")),
            InsulinDailyTotal(
                local_date=date(2026, 10, 19),
                basal_u=Decimal("20"),
                bolus_u=Decimal("5.2"),
                total_u=Decimal("25.2"),
            ),
            InsulinDailyTotal(  # the broken 20 Oct row from the real export
                local_date=date(2026, 10, 20),
                basal_u=Decimal("1.06"),
                bolus_u=Decimal("0"),
                total_u=Decimal("1.06"),
            ),
            PumpEvent(ts=local(20, 3), type="Occlusion"),
        ]
    )
    session.commit()

    start, end = local(19, 0), local(21, 0)
    body = client.get(f"/api/insulin?{q(start, end)}").json()

    days = {d["date"]: d for d in body["days"]}
    assert days["2026-10-19"]["consistent"] is True
    assert days["2026-10-19"]["carbs_g"] == 40
    assert days["2026-10-20"]["consistent"] is False
    assert days["2026-10-20"]["bolus_from_rows_u"] == 11.5
    assert days["2026-10-20"]["basal_from_segments_u"] == 10.0
    assert "2026-10-21" not in days  # window ends at 21 Oct 00:00 local
    assert body["boluses"]["units"] == [5.0, 11.5]
    assert body["boluses"]["carbs_g"] == [40.0, None]
    assert body["basal"]["rate_u_per_h"] == [1.0]
    assert body["pump_events"] == [{"ts": ms(local(20, 3)), "type": "Occlusion"}]


def test_day_without_daily_row_is_not_a_mismatch(client, session):
    ts = datetime(2026, 11, 21, 10, tzinfo=UTC)
    session.add(Bolus(ts=ts, units=Decimal("2"), carbs_g=None, source="glooko"))
    session.commit()
    body = client.get(f"/api/insulin?{q(ts - timedelta(hours=1), ts + timedelta(hours=1))}").json()
    assert body["days"][0]["consistent"] is None
    assert body["days"][0]["total_u"] is None
