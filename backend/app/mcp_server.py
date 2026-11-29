"""Remote MCP server at /mcp: read-only tools on the diabetes data for AI agents.

See docs/architecture.md, "AI access (MCP)". Authentication is Cloudflare Access with
Managed OAuth: Access is the OAuth authorization server for MCP clients (claude.ai, Claude
Code, ...) and forwards a normal Access JWT, which app/auth.py checks like for every private
endpoint. No OAuth code lives in this app.

Conventions for agents: glucose in mmol/L (1 decimal), times in Europe/Zurich local time as
ISO 8601 with offset, compact column/row tables. Tool inputs take ISO dates or datetimes;
naive ones are local time. Results reuse the dashboard's code paths so numbers match.

Never exposed: Strava data (Strava API terms), settings/secrets, the job queue.
"""

import functools
import json
import logging
import time
from bisect import bisect_left, bisect_right
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import glucose_api, infusion_api, insulin_api, metrics, notes_api, stats
from app.auth import require_access
from app.config import get_settings
from app.db import SessionLocal
from app.models import (
    BasalSegment,
    Bolus,
    GlucoseReading,
    InfusionSetChange,
    InsulinDailyTotal,
    Note,
    PumpEvent,
)

log = logging.getLogger(__name__)

INSTRUCTIONS = """\
Personal diabetes data of one person (the owner of this server), read-only.

Data sources:
- Glucose: continuous glucose monitor (Dexcom G6/G7) uploaded in real time by GlucoDataHandler,
  about every 5 min, plus older history from Glooko exports.
- Insulin and carbs: insulin pump on the CamAPS FX hybrid closed loop. The loop adjusts basal
  automatically every few minutes; boluses (with the carbs entered) are given by the person.
  This data arrives only through manual Glooko exports, so it usually lags behind glucose by
  days: check `insulin_data_until` in get_current before interpreting recent insulin.
- Infusion set changes and free-text notes are entered by hand in the dashboard.

Units and time: glucose in mmol/L; times in Europe/Zurich local time (ISO 8601 with offset).
Inputs accept ISO dates ("2026-11-01" = local midnight) or datetimes; naive = local time.
Windows are half-open [start, end). Statistics use international consensus targets
(time in range 3.9-10.0 > 70 %, below 3.9 < 4 %, below 3.0 < 1 %, above 10.0 < 25 %,
above 13.9 < 5 %, CV <= 36 %, GMI < 7 %).

Caveats:
- Glooko's daily insulin totals sometimes disagree with the bolus/basal rows (an export defect);
  such days have consistent=false and are left out of insulin averages.
- Basal reconstructed from segments runs ~8 % below the daily totals; prefer daily totals.
- With a closed loop, clean correction boluses are rare, so insulin sensitivity can only be
  estimated (estimated_isf = 100 rule from total daily dose).

Suggested start: get_current, then get_statistics / get_daily_summary for the period asked
about, then get_daily_pattern, find_episodes and get_window_context to explain what you see.
For a workout, get the activity's start and end from Strava's own MCP server and call
get_window_context(start - 1 h, end + 6 h). Activity data is not available here.

Output is informational; changes to therapy belong with the person's care team.
"""

server = MCPServer(
    name="haricot-diabetes",
    title="Haricot diabetes data",
    instructions=INSTRUCTIONS,
    version="1",
)

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False, idempotent_hint=True)
MAX_POINTS = 3000  # cap for glucose series in one result
AUTO_POINTS = 600  # target for automatic resolution
BUCKETS = (10, 15, 30, 60, 120, 240, 360, 720, 1440)  # minutes; 0 = raw readings

Start = Annotated[
    str | None,
    Field(description="Window start: ISO date or datetime (naive = Europe/Zurich local time)."),
]
End = Annotated[
    str | None,
    Field(description="Window end (exclusive): ISO date or datetime, or 'now'. Default: now."),
]


# ---------------------------------------------------------------------------- helpers


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().app_timezone)


def _parse(value: str, name: str) -> datetime:
    value = value.strip()
    if value.lower() == "now":
        return datetime.now(UTC)
    try:
        if len(value) == 10:  # a date: local midnight
            return datetime.combine(date.fromisoformat(value), datetime.min.time(), _tz())
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ToolError(f"{name}: not an ISO date or datetime: {value!r}") from exc
    return ts if ts.tzinfo else ts.replace(tzinfo=_tz())


def _window(
    start: str | None, end: str | None, default_days: float, max_days: float
) -> tuple[datetime, datetime]:
    """Resolve [start, end) in UTC; defaults to the last `default_days` up to now."""
    e = _parse(end, "end") if end else datetime.now(UTC)
    s = _parse(start, "start") if start else e - timedelta(days=default_days)
    if e <= s:
        raise ToolError("end must be after start")
    if e - s > timedelta(days=max_days):
        raise ToolError(f"window too long: at most {max_days:g} days for this tool")
    return s.astimezone(UTC), e.astimezone(UTC)


def _optional_window(start: str | None, end: str | None) -> tuple[datetime, datetime] | None:
    if start is None and end is None:
        return None
    return _window(start, end, default_days=36500, max_days=36500)


def _t(ts: datetime | int | None) -> str | None:
    """Local ISO time, minute precision. Accepts datetimes or the API's epoch ms."""
    if ts is None:
        return None
    if isinstance(ts, int):
        ts = datetime.fromtimestamp(ts / 1000, UTC)
    return ts.astimezone(_tz()).isoformat(timespec="minutes")


def _iso(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _mmol(mgdl: float | None) -> float | None:
    return None if mgdl is None else round(float(mgdl) / stats.MMOL, 1)


def _r(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(float(value), digits)


def _window_out(s: datetime, e: datetime) -> dict[str, str | None]:
    return {"start": _t(s), "end": _t(e)}


def _tool(fn: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """Register a read-only tool and log every call (tool, arguments, duration)."""

    @functools.wraps(fn)
    def logged(*args: Any, **kwargs: Any) -> dict[str, Any]:
        t0 = time.perf_counter()
        outcome = "ok"
        try:
            return fn(*args, **kwargs)
        except ToolError as exc:
            outcome = f"error: {exc}"
            raise
        except HTTPException as exc:  # validation in the shared API functions
            outcome = f"error: {exc.detail}"
            raise ToolError(str(exc.detail)) from exc
        except Exception:
            outcome = "crash"
            raise
        finally:
            log.info(
                "mcp tool %s %s -> %s in %.0f ms",
                fn.__name__,
                json.dumps(kwargs, default=str),
                outcome,
                1000 * (time.perf_counter() - t0),
            )

    server.tool(annotations=READ_ONLY)(logged)
    return fn


# ---------------------------------------------------------------------------- data access


def _last(session: Session, column, where=None) -> datetime | date | None:
    query = select(func.max(column))
    if where is not None:
        query = query.where(where)
    return session.scalar(query)


def _set_age_h(session: Session, at: datetime) -> float | None:
    last = session.scalar(select(func.max(InfusionSetChange.ts)).where(InfusionSetChange.ts <= at))
    return None if last is None else round((at - last).total_seconds() / 3600, 1)


def _boluses(session: Session, s: datetime, e: datetime) -> list[tuple[datetime, float, float]]:
    rows = session.execute(
        select(Bolus.ts, Bolus.units, Bolus.carbs_g)
        .where(Bolus.ts >= s, Bolus.ts < e)
        .order_by(Bolus.ts)
    )
    return [(ts, float(u), float(c) if c is not None else 0.0) for ts, u, c in rows]


def _basal_runs(session: Session, s: datetime, e: datetime) -> list[list[Any]]:
    """Basal segments overlapping [s, e), merged where the rate stays the same:
    [start, end, rate U/h]."""
    rows = session.execute(
        select(BasalSegment.ts_start, BasalSegment.duration_min, BasalSegment.rate_u_per_h)
        .where(BasalSegment.ts_start >= s - timedelta(hours=6), BasalSegment.ts_start < e)
        .order_by(BasalSegment.ts_start)
    ).all()
    runs: list[list[Any]] = []
    for ts, minutes, rate in rows:
        seg_end = ts + timedelta(minutes=minutes)
        if seg_end <= s:
            continue
        rate = float(rate)
        if runs and runs[-1][2] == rate and abs((ts - runs[-1][1]).total_seconds()) <= 60:
            runs[-1][1] = seg_end
        else:
            runs.append([ts, seg_end, rate])
    return [[_t(a), _t(b), r] for a, b, r in runs]


def _notes(session: Session, s: datetime, e: datetime) -> list[list[Any]]:
    rows = session.execute(
        select(Note.ts, Note.text).where(Note.ts >= s, Note.ts < e).order_by(Note.ts)
    )
    return [[_t(ts), body] for ts, body in rows]


def _pump_events(session: Session, s: datetime, e: datetime) -> list[list[Any]]:
    rows = session.execute(
        select(PumpEvent.ts, PumpEvent.type)
        .where(PumpEvent.ts >= s, PumpEvent.ts < e)
        .order_by(PumpEvent.ts)
    )
    return [[_t(ts), kind] for ts, kind in rows]


def _set_changes(session: Session, s: datetime, e: datetime) -> list[list[Any]]:
    rows = session.execute(
        select(InfusionSetChange.ts, InfusionSetChange.note)
        .where(InfusionSetChange.ts >= s, InfusionSetChange.ts < e)
        .order_by(InfusionSetChange.ts)
    )
    return [[_t(ts), note] for ts, note in rows]


def _all_stats(session: Session, s: datetime, e: datetime) -> list[dict[str, Any]]:
    readings = glucose_api.load_readings(session, s, e)
    days = insulin_api.insulin(s, e, session)["days"]
    history = infusion_api.list_changes(session, s, e)
    return (
        stats.glucose_stats(metrics.compute(readings, s, e))
        + stats.insulin_stats(days)
        + stats.infusion_stats(history)
    )


def _steepest_drop(readings: list[tuple[datetime, int]]) -> dict[str, Any] | None:
    """Largest fall over ~15 min (the reading 10-20 min later closest to 15 min), as
    mmol/L per hour. Smooths the noise of 1-minute readings."""
    times = [ts for ts, _ in readings]
    best = None
    for i, (ts, g) in enumerate(readings):
        lo = bisect_left(times, ts + timedelta(minutes=10), i + 1)
        hi = bisect_right(times, ts + timedelta(minutes=20), lo)
        if lo >= hi:
            continue
        j = min(range(lo, hi), key=lambda k: abs((times[k] - ts).total_seconds() - 900))
        rate = (readings[j][1] - g) / stats.MMOL / ((times[j] - ts).total_seconds() / 3600)
        if best is None or rate < best[0]:
            best = (rate, ts, times[j])
    if best is None or best[0] >= 0:
        return None
    return {"mmol_per_hour": round(best[0], 1), "from": _t(best[1]), "to": _t(best[2])}


# ---------------------------------------------------------------------------- tools


@_tool
def get_current() -> dict[str, Any]:
    """Current state: now, latest glucose (value, trend, 5-min change, age), infusion set
    status, and how far each data source reaches (insulin data lags: it comes from manual
    Glooko exports). Call this first."""
    with SessionLocal() as session:
        latest = glucose_api.latest(session)
        sets = infusion_api.status(session)
        last = sets["last_change"]
        insulin_until = _last(session, Bolus.ts)
        return {
            "now": _t(datetime.now(UTC)),
            "glucose": {
                "time": _t(latest["ts"]),
                "mmol_l": _mmol(latest["mgdl"]),
                "trend": latest["trend"],
                "change_per_5min_mmol_l": _mmol(latest["delta_5min_mgdl"]),
                "age_min": None if latest["age_s"] is None else latest["age_s"] // 60,
            },
            "infusion_set": {
                "last_change": _t(last["ts"]) if last else None,
                "worn_hours": _r(sets["age_s"] / 3600) if last else None,
                "interval_days": sets["interval_days"],
                "due": _t(sets["due_at"]),
                "overdue": bool(last) and sets["due_in_s"] < 0,
            },
            "data_until": {
                "glucose_first": _t(session.scalar(select(func.min(GlucoseReading.ts)))),
                "glucose_last": _t(_last(session, GlucoseReading.ts)),
                "insulin_data_until": _t(insulin_until),
                "insulin_daily_totals_last_day": _iso(_last(session, InsulinDailyTotal.local_date)),
                "notes_count": session.scalar(select(func.count()).select_from(Note)),
            },
        }


@_tool
def get_statistics(start: Start = None, end: End = None) -> dict[str, Any]:
    """The dashboard's statistics for a window (default: last 14 days): time in ranges, mean,
    GMI, CV, GRI, LBGI/HBGI, episodes, coverage; insulin (total daily dose, basal/bolus, carbs,
    insulin per 10 g carbs, estimated ISF); infusion set wear. Each has unit, target,
    meets_target and which direction is better. Max 400 days."""
    s, e = _window(start, end, default_days=14, max_days=400)
    with SessionLocal() as session:
        return {"window": _window_out(s, e), "statistics": stats.public(_all_stats(session, s, e))}


@_tool
def compare_periods(
    a_start: Annotated[str, Field(description="Period A start (ISO date/datetime).")],
    a_end: Annotated[str, Field(description="Period A end, exclusive.")],
    b_start: Annotated[str, Field(description="Period B start.")],
    b_end: Annotated[str, Field(description="Period B end, exclusive.")],
) -> dict[str, Any]:
    """Statistics of two periods side by side: A, B, delta = A - B (percentages in percentage
    points) and a verdict (better / worse / no change) where the statistic has a better
    direction. Typical: A = last 14 days, B = the 14 days before."""
    a = _window(a_start, a_end, default_days=14, max_days=400)
    b = _window(b_start, b_end, default_days=14, max_days=400)
    with SessionLocal() as session:
        return {
            "a": _window_out(*a),
            "b": _window_out(*b),
            "statistics": stats.compare(_all_stats(session, *a), _all_stats(session, *b)),
        }


@_tool
def get_daily_summary(start: Start = None, end: End = None) -> dict[str, Any]:
    """One row per local day (default: last 14 days, max 120): time in range / below / above,
    mean, CV, low and high episodes, coverage, and insulin (total, basal, bolus from Glooko's
    daily totals, carbs, bolus count, consistent flag). Good for spotting bad days and
    day-to-day trends."""
    s, e = _window(start, end, default_days=14, max_days=120)
    tz = _tz()
    with SessionLocal() as session:
        readings = glucose_api.load_readings(session, s, e)
        insulin = {d["date"]: d for d in insulin_api.insulin(s, e, session)["days"]}
    times = [ts for ts, _ in readings]
    rows = []
    day = s.astimezone(tz).date()
    while (day_start := datetime.combine(day, datetime.min.time(), tz)) < e:
        day_end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tz)
        lo, hi = max(day_start, s), min(day_end, e)
        part = readings[bisect_left(times, lo) : bisect_left(times, hi)]
        m = metrics.compute(part, lo, hi)
        ins = insulin.get(day.isoformat(), {})
        has = bool(m["readings"])
        rows.append(
            [
                day.isoformat(),
                _r(m["time_in_range_pct"]) if has else None,
                _r(m["time_low_pct"] + m["time_very_low_pct"]) if has else None,
                _r(m["time_very_low_pct"]) if has else None,
                _r(m["time_high_pct"] + m["time_very_high_pct"]) if has else None,
                _mmol(m["mean_mgdl"]) if has else None,
                _r(m["cv_pct"]) if has else None,
                m.get("low_episodes"),
                m.get("high_episodes"),
                _r(m["coverage_pct"], 0),
                ins.get("total_u"),
                ins.get("basal_u"),
                ins.get("bolus_u"),
                ins.get("carbs_g"),
                ins.get("bolus_count"),
                ins.get("consistent"),
            ]
        )
        day += timedelta(days=1)
    return {
        "window": _window_out(s, e),
        "columns": [
            "date",
            "tir_pct",
            "below_3_9_pct",
            "below_3_0_pct",
            "above_10_pct",
            "mean_mmol_l",
            "cv_pct",
            "low_episodes",
            "high_episodes",
            "coverage_pct",
            "insulin_total_u",
            "basal_u",
            "bolus_u",
            "carbs_g",
            "bolus_count",
            "insulin_consistent",
        ],  # fmt: skip
        "rows": rows,
        "note": "Partial first/last days cover only the part inside the window. Insulin "
        "columns are null where no Glooko data exists yet.",
    }


@_tool
def get_glucose(
    start: Start = None,
    end: End = None,
    resolution_minutes: Annotated[
        int | None,
        Field(
            description="0 = every reading (~5 min apart), or a bucket size in minutes "
            "(10, 15, 30, 60, 120, 240, 360, 720, 1440; buckets align to local midnight). "
            "Default: automatic, about 600 points."
        ),
    ] = None,
) -> dict[str, Any]:
    """Glucose readings for a window (default: last 24 h, max 400 days). Raw rows are
    [time, mmol/L, trend]; bucketed rows are [bucket start, mean, min, max] so short lows and
    highs stay visible."""
    s, e = _window(start, end, default_days=1, max_days=400)
    minutes = (e - s).total_seconds() / 60
    if resolution_minutes is None:
        resolution_minutes = 0
        if minutes / 5 > AUTO_POINTS:
            resolution_minutes = next(
                (b for b in BUCKETS if minutes / b <= AUTO_POINTS), BUCKETS[-1]
            )
    if resolution_minutes not in (0, *BUCKETS):
        raise ToolError(f"resolution_minutes must be 0 or one of {list(BUCKETS)}")
    if minutes / max(resolution_minutes, 5) > MAX_POINTS:
        raise ToolError(
            f"too many points (>{MAX_POINTS}); use a larger resolution_minutes or a shorter window"
        )
    with SessionLocal() as session:
        if resolution_minutes == 0:
            raw = session.execute(
                select(GlucoseReading.ts, GlucoseReading.mgdl, GlucoseReading.trend)
                .where(GlucoseReading.ts >= s, GlucoseReading.ts < e)
                .order_by(GlucoseReading.ts)
            )
            return {
                "window": _window_out(s, e),
                "resolution_minutes": 0,
                "columns": ["time", "mmol_l", "trend"],
                "rows": [[_t(ts), _mmol(g), trend] for ts, g, trend in raw],
            }
        bucketed = session.execute(
            text(
                "SELECT date_bin(make_interval(mins => :b), ts AT TIME ZONE :tz,"
                "                TIMESTAMP '2000-01-01') AT TIME ZONE :tz AS t,"
                "       avg(mgdl), min(mgdl), max(mgdl)"
                " FROM glucose_reading WHERE ts >= :s AND ts < :e GROUP BY 1 ORDER BY 1"
            ),
            {"b": resolution_minutes, "tz": get_settings().app_timezone, "s": s, "e": e},
        )
        return {
            "window": _window_out(s, e),
            "resolution_minutes": resolution_minutes,
            "columns": ["bucket_start", "mean_mmol_l", "min_mmol_l", "max_mmol_l"],
            "rows": [[_t(t), _mmol(avg), _mmol(lo), _mmol(hi)] for t, avg, lo, hi in bucketed],
        }


@_tool
def get_daily_pattern(start: Start = None, end: End = None) -> dict[str, Any]:
    """Ambulatory glucose profile (AGP): glucose percentiles 5/25/50/75/95 per 15 minutes of
    the local day, across the window (default: last 14 days; 14+ days recommended, max 400).
    Shows recurring patterns such as night lows or post-breakfast highs."""
    s, e = _window(start, end, default_days=14, max_days=400)
    with SessionLocal() as session:
        agp = glucose_api.agp(s, e, session)
    keys = ("p5", "p25", "p50", "p75", "p95")
    rows = [
        [f"{m // 60:02d}:{m % 60:02d}", *(_mmol(agp[k][i]) for k in keys)]
        for i, m in enumerate(agp["minutes"])
    ]
    return {
        "window": _window_out(s, e),
        "days": agp["days"],
        "columns": ["local_time", "p5", "p25", "p50", "p75", "p95"],
        "unit": "mmol/L",
        "rows": rows,
    }


@_tool
def get_insulin(
    start: Start = None,
    end: End = None,
    include_basal: Annotated[
        bool | None,
        Field(description="Include basal rate runs. Default: only for windows up to 3 days."),
    ] = None,
) -> dict[str, Any]:
    """Insulin for a window (default: last 7 days, max 120): boluses [time, units, carbs g],
    daily totals per local day (Glooko; consistent=false marks days where the daily row
    disagrees with the detail rows), pump alarms, and optionally the basal rate as runs
    [start, end, U/h] set by the closed loop. Insulin data lags (manual Glooko export)."""
    s, e = _window(start, end, default_days=7, max_days=120)
    if include_basal is None:
        include_basal = e - s <= timedelta(days=3)
    with SessionLocal() as session:
        data = insulin_api.insulin(s, e, session)
        out: dict[str, Any] = {
            "window": _window_out(s, e),
            "insulin_data_until": _t(_last(session, Bolus.ts)),
            "boluses": {
                "columns": ["time", "units", "carbs_g"],
                "rows": [
                    [_t(ts), u, c]
                    for ts, u, c in zip(
                        data["boluses"]["ts"],
                        data["boluses"]["units"],
                        data["boluses"]["carbs_g"],
                        strict=True,
                    )
                ],
            },
            "daily_totals": {
                "columns": [
                    "date",
                    "total_u",
                    "basal_u",
                    "bolus_u",
                    "carbs_g",
                    "bolus_count",
                    "consistent",
                ],  # fmt: skip
                "rows": [
                    [
                        d["date"],
                        d["total_u"],
                        d["basal_u"],
                        d["bolus_u"],
                        d["carbs_g"],
                        d["bolus_count"],
                        d["consistent"],
                    ]
                    for d in data["days"]
                ],  # fmt: skip
            },
            "pump_alarms": [[_t(ev["ts"]), ev["type"]] for ev in data["pump_events"]],
        }
        if include_basal:
            out["basal"] = {
                "columns": ["start", "end", "rate_u_per_h"],
                "rows": _basal_runs(session, s, e),
            }
        return out


EPISODE_KINDS = {
    "low": {"below": metrics.LOW, "label": "below 3.9 mmol/L"},
    "very_low": {"below": metrics.VERY_LOW, "label": "below 3.0 mmol/L"},
    "high": {"above": metrics.VERY_HIGH, "label": "above 13.9 mmol/L"},
    "above_range": {"above": metrics.HIGH, "label": "above 10.0 mmol/L"},
}


@_tool
def find_episodes(
    kind: Annotated[
        Literal["low", "very_low", "high", "above_range"],
        Field(
            description="low = < 3.9, very_low = < 3.0, high = > 13.9, above_range = > 10.0 "
            "mmol/L; each lasting >= 15 min (the dashboard's episode definition)."
        ),
    ],
    start: Start = None,
    end: End = None,
    limit: Annotated[int, Field(ge=1, le=200, description="Most recent N episodes.")] = 50,
) -> dict[str, Any]:
    """Low or high episodes in a window (default: last 30 days, max 400) with context for
    each: duration, nadir/peak, glucose 1 h before, boluses and carbs in the 4 h before,
    notes from 3 h before to 1 h after, infusion set age, pump alarms. Use it to find causes
    (e.g. bolus too large for the carbs, late-evening corrections, old infusion set)."""
    spec = EPISODE_KINDS[kind]
    s, e = _window(start, end, default_days=30, max_days=400)
    with SessionLocal() as session:
        readings = glucose_api.load_readings(session, s - timedelta(hours=1), e)
        times = [ts for ts, _ in readings]
        inside = readings[bisect_left(times, s) :]
        found = metrics.episodes(inside, below=spec.get("below"), above=spec.get("above"))
        total = len(found)
        rows = []
        for first, last, extreme in found[-limit:]:
            i = bisect_left(times, first - timedelta(hours=1))
            before = readings[i][1] if i < len(readings) and readings[i][0] < first else None
            rows.append(
                {
                    "start": _t(first),
                    "end": _t(last),
                    "duration_min": int((last - first).total_seconds() // 60) + 5,
                    ("nadir_mmol_l" if "below" in spec else "peak_mmol_l"): _mmol(extreme),
                    "glucose_1h_before_mmol_l": _mmol(before),
                    "boluses_4h_before": [
                        {
                            "time": _t(ts),
                            "minutes_before": int((first - ts).total_seconds() // 60),
                            "units": u,
                            "carbs_g": c,
                        }
                        for ts, u, c in _boluses(session, first - timedelta(hours=4), last)
                    ],
                    "notes": _notes(session, first - timedelta(hours=3), last + timedelta(hours=1)),
                    "set_age_h": _set_age_h(session, first),
                    "pump_alarms": _pump_events(
                        session, first - timedelta(hours=6), last + timedelta(minutes=5)
                    ),
                }
            )
        insulin_until = _last(session, Bolus.ts)
    return {
        "window": _window_out(s, e),
        "kind": spec["label"],
        "total_episodes": total,
        "shown": len(rows),
        "insulin_data_until": _t(insulin_until),
        "episodes": rows,
    }


@_tool
def get_window_context(
    start: Annotated[str, Field(description="Window start (ISO date/datetime).")],
    end: Annotated[str, Field(description="Window end, exclusive; max 3 days after start.")],
) -> dict[str, Any]:
    """Everything for one short window (max 3 days) in a single call: summary (glucose at
    start/end, min, max, mean, time in range, steepest 15-min drop, insulin and carbs), every
    glucose reading, boluses, basal rate runs, notes, infusion set changes and age, pump
    alarms. Made for workouts (activity start - 1 h to end + 6 h, times from Strava's MCP),
    meals, nights or single episodes."""
    s, e = _window(start, end, default_days=1, max_days=3)
    with SessionLocal() as session:
        readings = glucose_api.load_readings(session, s, e)
        boluses = _boluses(session, s, e)
        m = metrics.compute(readings, s, e)
        lo = min(readings, key=lambda r: r[1]) if readings else None
        hi = max(readings, key=lambda r: r[1]) if readings else None
        basal_u = session.scalar(
            text(
                "SELECT sum(rate_u_per_h * extract(epoch FROM"
                "   least(ts_start + make_interval(mins => duration_min), :e)"
                "   - greatest(ts_start, :s)) / 3600)"
                " FROM basal_segment WHERE ts_start < :e"
                "   AND ts_start + make_interval(mins => duration_min) > :s"
            ),
            {"s": s, "e": e},
        )
        trends = dict(
            session.execute(
                select(GlucoseReading.ts, GlucoseReading.trend).where(
                    GlucoseReading.ts >= s, GlucoseReading.ts < e
                )
            ).all()
        )
        return {
            "window": _window_out(s, e),
            "summary": {
                "glucose_start_mmol_l": _mmol(readings[0][1]) if readings else None,
                "glucose_end_mmol_l": _mmol(readings[-1][1]) if readings else None,
                "min": {"mmol_l": _mmol(lo[1]), "time": _t(lo[0])} if lo else None,
                "max": {"mmol_l": _mmol(hi[1]), "time": _t(hi[0])} if hi else None,
                "mean_mmol_l": _mmol(m.get("mean_mgdl")),
                "time_in_range_pct": _r(m.get("time_in_range_pct")),
                "time_below_range_pct": _r(m["time_low_pct"] + m["time_very_low_pct"])
                if readings
                else None,
                "steepest_drop": _steepest_drop(readings),
                "bolus_total_u": _r(sum(u for _, u, _ in boluses), 2),
                "carbs_total_g": _r(sum(c for _, _, c in boluses)),
                "basal_from_segments_u": _r(basal_u, 2),
                "infusion_set_age_at_start_h": _set_age_h(session, s),
            },
            "glucose": {
                "columns": ["time", "mmol_l", "trend"],
                "rows": [[_t(ts), _mmol(g), trends.get(ts)] for ts, g in readings],
            },
            "boluses": {
                "columns": ["time", "units", "carbs_g"],
                "rows": [[_t(ts), u, c] for ts, u, c in boluses],
            },
            "basal": {
                "columns": ["start", "end", "rate_u_per_h"],
                "rows": _basal_runs(session, s, e),
            },
            "notes": _notes(session, s, e),
            "infusion_set_changes": _set_changes(session, s, e),
            "pump_alarms": _pump_events(session, s, e),
            "insulin_data_until": _t(_last(session, Bolus.ts)),
        }


@_tool
def list_notes(start: Start = None, end: End = None) -> dict[str, Any]:
    """Free-text notes the person entered ("something particular happened": illness, stress,
    sport, alcohol, sensor trouble, ...), oldest first. No window = all notes."""
    w = _optional_window(start, end)
    with SessionLocal() as session:
        notes = notes_api.list_notes(session, *(w or (None, None)))
    return {
        "window": _window_out(*w) if w else "all",
        "columns": ["time", "text"],
        "rows": [[_t(n["ts"]), n["text"]] for n in notes],
    }


@_tool
def list_set_changes(start: Start = None, end: End = None) -> dict[str, Any]:
    """Infusion set changes (entered by hand) with days worn since the previous change, plus
    wear statistics. No window = all changes."""
    w = _optional_window(start, end)
    with SessionLocal() as session:
        history = infusion_api.list_changes(session, *(w or (None, None)))
    return {
        "window": _window_out(*w) if w else "all",
        "interval_days": history["interval_days"],
        "columns": ["time", "days_since_previous", "note"],
        "rows": [[_t(c["ts"]), _r(c["interval_days"], 2), c["note"]] for c in history["changes"]],
        "statistics": stats.public(stats.infusion_stats(history)),
    }


# ---------------------------------------------------------------------------- HTTP wiring


@asynccontextmanager
async def lifespan() -> AsyncIterator[None]:
    """Run the MCP session manager inside the FastAPI app's lifespan.

    A manager can run only once, so each lifespan builds a fresh one (tests start several).
    Stateless with plain JSON responses: no sessions or SSE streams to keep on the Pi.
    DNS-rebinding protection is off: every request must carry a valid Access JWT anyway
    (or come from this machine in development, like the rest of the private API).
    """
    server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    async with server.session_manager.run():
        yield


class Endpoint:
    """ASGI app for /mcp: the Access check (as for every private endpoint), then MCP.
    A class, not a function: Starlette passes raw ASGI only to non-function endpoints."""

    async def __call__(self, scope, receive, send) -> None:
        request = Request(scope)
        try:
            email = require_access(request)
        except HTTPException as exc:
            response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
            await response(scope, receive, send)
            return
        log.info("mcp %s from %s", request.method, email or "local")
        await server.session_manager.asgi_app(scope, receive, send)
