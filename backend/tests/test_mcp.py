"""MCP server (/mcp): tools on seeded data, and the HTTP endpoint with its Access check."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError

from app import mcp_server as m
from app.main import app
from app.models import (
    BasalSegment,
    Bolus,
    GlucoseReading,
    InfusionSetChange,
    InsulinDailyTotal,
    Note,
    PumpEvent,
)

# 2026-11-10 06:00 UTC = 07:00 Europe/Zurich (CET, +01:00)
T0 = datetime(2026, 11, 10, 6, tzinfo=UTC)
STEP = timedelta(minutes=5)


def iso(ts: datetime) -> str:
    return ts.isoformat()


@pytest.fixture
def seeded(session):
    # 2 h of readings: 1 h at 108 mg/dL (6.0), 30 min low at 60 (3.3), back to 108.
    values = [108] * 12 + [60] * 6 + [108] * 6
    session.add_all(
        GlucoseReading(ts=T0 + i * STEP, mgdl=v, source="gdh", trend="Flat")
        for i, v in enumerate(values)
    )
    session.add(Bolus(ts=T0 + timedelta(minutes=10), units=Decimal("4.5"), carbs_g=Decimal("45"),
                      source="glooko"))  # fmt: skip
    session.add(BasalSegment(ts_start=T0, duration_min=60, rate_u_per_h=Decimal("0.8")))
    session.add(BasalSegment(ts_start=T0 + timedelta(hours=1), duration_min=60,
                             rate_u_per_h=Decimal("0.8")))  # fmt: skip
    session.add(InsulinDailyTotal(local_date=date(2026, 11, 10), basal_u=Decimal("18"),
                                  bolus_u=Decimal("4.5"), total_u=Decimal("22.5")))  # fmt: skip
    session.add(PumpEvent(ts=T0 - timedelta(hours=1), type="Occlusion"))
    session.add(InfusionSetChange(ts=T0 - timedelta(hours=30), note="belly"))
    session.add(Note(ts=T0 + timedelta(minutes=50), text="walked to work"))
    session.commit()


def test_parse_times():
    assert m._parse("2026-11-10", "x") == datetime(2026, 11, 9, 23, tzinfo=UTC)
    assert m._parse("2026-11-10T07:00", "x") == T0  # naive = local time
    assert m._parse("2026-11-10T06:00Z", "x") == T0
    with pytest.raises(ToolError):
        m._parse("yesterday", "x")
    with pytest.raises(ToolError):
        m._window("2026-11-10", "2026-11-09", 1, 10)
    with pytest.raises(ToolError, match="at most 3 days"):
        m._window("2026-11-01", "2026-11-10", 1, 3)


def test_get_current(seeded):
    out = m.get_current()
    assert out["glucose"]["mmol_l"] == 6.0
    assert out["glucose"]["trend"] == "Flat"
    assert out["infusion_set"]["last_change"] == "2026-11-09T01:00+01:00"
    assert out["data_until"]["insulin_data_until"] == "2026-11-10T07:10+01:00"
    assert out["data_until"]["insulin_daily_totals_last_day"] == "2026-11-10"


def test_get_statistics(seeded):
    out = m.get_statistics(start="2026-11-10T07:00", end="2026-11-10T09:00")
    by_key = {s["key"]: s for s in out["statistics"]}
    assert by_key["time_below_range"]["value"] == 25.0
    assert by_key["time_below_range"]["meets_target"] is False
    assert by_key["low_episodes"]["value"] == 1
    assert by_key["total_daily_dose"]["value"] == 22.5
    assert by_key["insulin_per_10g_carbs"]["value"] == 5.0
    assert by_key["estimated_isf"]["value"] == 4.4
    assert by_key["set_changes"]["value"] == 0
    assert all(not k.startswith("_") for s in out["statistics"] for k in s)


def test_compare_periods(seeded):
    out = m.compare_periods(
        "2026-11-10T07:00", "2026-11-10T08:00", "2026-11-10T08:00", "2026-11-10T09:00"
    )
    tbr = next(s for s in out["statistics"] if s["key"] == "time_below_range")
    assert (tbr["a"], tbr["b"], tbr["delta"], tbr["verdict"]) == (0.0, 50.0, -50.0, "better")
    assert tbr["unit"] == "percentage points"


def test_get_daily_summary(seeded):
    out = m.get_daily_summary(start="2026-11-10", end="2026-11-11")
    assert len(out["rows"]) == 1
    row = dict(zip(out["columns"], out["rows"][0], strict=True))
    assert row["date"] == "2026-11-10"
    assert row["low_episodes"] == 1
    assert row["insulin_total_u"] == 22.5 and row["insulin_consistent"] is True


def test_get_glucose_raw_and_bucketed(seeded):
    raw = m.get_glucose(start="2026-11-10T07:00", end="2026-11-10T07:15")
    assert raw["resolution_minutes"] == 0
    assert raw["rows"] == [
        ["2026-11-10T07:00+01:00", 6.0, "Flat"],
        ["2026-11-10T07:05+01:00", 6.0, "Flat"],
        ["2026-11-10T07:10+01:00", 6.0, "Flat"],
    ]
    hourly = m.get_glucose(start="2026-11-10", end="2026-11-11", resolution_minutes=60)
    assert hourly["rows"][1] == ["2026-11-10T08:00+01:00", 4.7, 3.3, 6.0]
    assert m.get_glucose(start="2026-08-13", end="2026-11-11")["resolution_minutes"] == 240  # 90 d
    with pytest.raises(ToolError):
        m.get_glucose(start="2026-11-10", end="2026-11-11", resolution_minutes=7)


def test_get_daily_pattern(seeded):
    out = m.get_daily_pattern(start="2026-11-10", end="2026-11-11")
    assert len(out["rows"]) == 96
    assert out["rows"][28] == ["07:00", 6.0, 6.0, 6.0, 6.0, 6.0]


def test_get_insulin(seeded):
    out = m.get_insulin(start="2026-11-10", end="2026-11-11")
    assert out["boluses"]["rows"] == [["2026-11-10T07:10+01:00", 4.5, 45.0]]
    assert out["daily_totals"]["rows"][0][:2] == ["2026-11-10", 22.5]
    # Two adjacent segments with the same rate are merged into one run.
    assert out["basal"]["rows"] == [["2026-11-10T07:00+01:00", "2026-11-10T09:00+01:00", 0.8]]
    assert "basal" not in m.get_insulin(start="2026-11-01", end="2026-11-11")


def test_find_episodes(seeded):
    out = m.find_episodes("low", start="2026-11-10", end="2026-11-11")
    assert out["total_episodes"] == 1
    ep = out["episodes"][0]
    assert ep["start"] == "2026-11-10T08:00+01:00"
    assert ep["duration_min"] == 30
    assert ep["nadir_mmol_l"] == 3.3
    assert ep["glucose_1h_before_mmol_l"] == 6.0
    assert ep["boluses_4h_before"] == [
        {"time": "2026-11-10T07:10+01:00", "minutes_before": 50, "units": 4.5, "carbs_g": 45.0}
    ]
    assert ep["notes"] == [["2026-11-10T07:50+01:00", "walked to work"]]
    assert ep["set_age_h"] == 31.0
    assert ep["pump_alarms"] == [["2026-11-10T06:00+01:00", "Occlusion"]]
    assert m.find_episodes("high", start="2026-11-10", end="2026-11-11")["total_episodes"] == 0


def test_get_window_context(seeded):
    out = m.get_window_context("2026-11-10T07:00", "2026-11-10T09:00")
    s = out["summary"]
    assert s["glucose_start_mmol_l"] == 6.0
    assert s["min"] == {"mmol_l": 3.3, "time": "2026-11-10T08:00+01:00"}
    assert s["bolus_total_u"] == 4.5 and s["carbs_total_g"] == 45.0
    assert s["basal_from_segments_u"] == 1.6
    assert s["steepest_drop"]["mmol_per_hour"] < -10
    assert len(out["glucose"]["rows"]) == 24
    assert out["notes"] == [["2026-11-10T07:50+01:00", "walked to work"]]


def test_lists(seeded):
    assert m.list_notes()["rows"] == [["2026-11-10T07:50+01:00", "walked to work"]]
    assert m.list_notes(start="2026-11-01", end="2026-11-02")["rows"] == []
    sets = m.list_set_changes()
    assert sets["rows"] == [["2026-11-09T01:00+01:00", None, "belly"]]


def _rpc(client, method, params=None, id_=1, **headers):
    return client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}},
        headers={"Accept": "application/json, text/event-stream", **headers},
    )


def test_http_endpoint(seeded):
    with TestClient(app) as client:
        init = _rpc(
            client,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        )
        assert init.status_code == 200, init.text
        assert "Personal diabetes data" in init.json()["result"]["instructions"]

        tools = _rpc(client, "tools/list", id_=2, **{"MCP-Protocol-Version": "2025-06-18"})
        names = {t["name"] for t in tools.json()["result"]["tools"]}
        assert {"get_current", "get_statistics", "find_episodes", "get_window_context"} <= names
        assert all(t["annotations"]["readOnlyHint"] for t in tools.json()["result"]["tools"])

        call = _rpc(
            client,
            "tools/call",
            {"name": "get_window_context", "arguments": {"start": "2026-11-10T07:00",
                                                         "end": "2026-11-10T09:00"}},
            id_=3,
            **{"MCP-Protocol-Version": "2025-06-18"},
        )  # fmt: skip
        result = call.json()["result"]
        assert not result.get("isError"), result
        assert result["structuredContent"]["summary"]["min"]["mmol_l"] == 3.3

        bad = _rpc(
            client,
            "tools/call",
            {"name": "get_window_context", "arguments": {"start": "x", "end": "y"}},
            id_=4,
            **{"MCP-Protocol-Version": "2025-06-18"},
        )
        assert bad.json()["result"]["isError"] is True
        assert "not an ISO date" in bad.json()["result"]["content"][0]["text"]


def test_http_endpoint_requires_access():
    """Through Cloudflare (CF-Ray present) a request without an Access JWT is refused,
    with a status code, never a redirect."""
    with TestClient(app) as client:
        r = _rpc(client, "tools/list", **{"CF-Ray": "abc"})
        assert r.status_code == 403
        assert "location" not in r.headers
