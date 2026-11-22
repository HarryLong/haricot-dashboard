"""Private insulin endpoint: boluses + carbs, basal segments, daily totals, pump events.

Daily totals come from Glooko's daily rows, which are sometimes inconsistent with the detail
rows (docs/architecture.md, "Glooko export"). Each day therefore also carries the bolus sum
and the basal reconstructed from segments, plus a `consistent` flag the UI can show.
"""

from datetime import datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import Depends, Query
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api_common import epoch_ms, num, private_router, window
from app.config import get_settings
from app.db import get_session
from app.models import BasalSegment, Bolus, InsulinDailyTotal, PumpEvent

router = private_router()

BOLUS_TOLERANCE_U = 0.5  # daily bolus total vs sum of boluses
BASAL_MIN_RATIO = 0.5  # daily basal total vs basal from segments (segments run ~8% low)


def is_consistent(day: dict[str, Any]) -> bool | None:
    """True/False = daily row agrees/disagrees with the detail rows; None = no daily row
    (e.g. the last, partial day of an export), which is not a mismatch."""
    if day["total_u"] is None:
        return None
    if abs(day["bolus_u"] - day["bolus_from_rows_u"]) > BOLUS_TOLERANCE_U:
        return False
    segments = day["basal_from_segments_u"]
    return not (segments > 0 and day["basal_u"] < BASAL_MIN_RATIO * segments)


@router.get("/insulin")
def insulin(
    from_: Annotated[datetime, Query(alias="from")],
    to: datetime,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, Any]:
    start, end = window(from_, to)
    tz_name = get_settings().app_timezone
    tz = ZoneInfo(tz_name)

    boluses = session.execute(
        select(Bolus.ts, Bolus.units, Bolus.carbs_g)
        .where(Bolus.ts >= start, Bolus.ts < end)
        .order_by(Bolus.ts)
    ).all()
    # Segments starting shortly before the window may still be running inside it.
    basal = session.execute(
        select(BasalSegment.ts_start, BasalSegment.duration_min, BasalSegment.rate_u_per_h)
        .where(BasalSegment.ts_start >= start - timedelta(hours=2), BasalSegment.ts_start < end)
        .order_by(BasalSegment.ts_start)
    ).all()
    events = session.execute(
        select(PumpEvent.ts, PumpEvent.type)
        .where(PumpEvent.ts >= start, PumpEvent.ts < end)
        .order_by(PumpEvent.ts)
    ).all()

    first_day = start.astimezone(tz).date()
    last_day = (end - timedelta(microseconds=1)).astimezone(tz).date()
    totals = {
        row.local_date: row
        for row in session.scalars(
            select(InsulinDailyTotal).where(
                InsulinDailyTotal.local_date.between(first_day, last_day)
            )
        )
    }
    per_day = session.execute(
        text(
            "WITH b AS (SELECT (ts AT TIME ZONE :tz)::date AS d, sum(units) AS u,"
            "                  coalesce(sum(carbs_g), 0) AS c,"
            "                  count(*) FILTER (WHERE units > 0) AS n"
            "           FROM bolus GROUP BY 1),"
            "     s AS (SELECT (ts_start AT TIME ZONE :tz)::date AS d,"
            "                  sum(rate_u_per_h * duration_min / 60.0) AS u"
            "           FROM basal_segment GROUP BY 1)"
            " SELECT coalesce(b.d, s.d), coalesce(b.u, 0), coalesce(b.c, 0), coalesce(b.n, 0),"
            "        coalesce(s.u, 0)"
            " FROM b FULL JOIN s ON b.d = s.d"
            " WHERE coalesce(b.d, s.d) BETWEEN :d0 AND :d1"
        ),
        {"tz": tz_name, "d0": first_day, "d1": last_day},
    ).all()
    detail = {d: (bolus_u, carbs, n, basal_u) for d, bolus_u, carbs, n, basal_u in per_day}

    days = []
    for d in sorted(set(totals) | set(detail)):
        total = totals.get(d)
        bolus_u, carbs, n, basal_u = detail.get(d, (0, 0, 0, 0))
        day = {
            "date": d.isoformat(),
            "basal_u": num(total.basal_u) if total else None,
            "bolus_u": num(total.bolus_u) if total else None,
            "total_u": num(total.total_u) if total else None,
            "bolus_from_rows_u": round(float(bolus_u), 2),
            "basal_from_segments_u": round(float(basal_u), 2),
            "carbs_g": round(float(carbs), 1),
            "bolus_count": n,
        }
        day["consistent"] = is_consistent(day)
        days.append(day)

    return {
        "boluses": {
            "ts": [epoch_ms(ts) for ts, _, _ in boluses],
            "units": [num(u) for _, u, _ in boluses],
            "carbs_g": [num(c) for _, _, c in boluses],
        },
        "basal": {
            "ts": [epoch_ms(ts) for ts, _, _ in basal],
            "duration_min": [d for _, d, _ in basal],
            "rate_u_per_h": [num(r) for _, _, r in basal],
        },
        "pump_events": [{"ts": epoch_ms(ts), "type": t} for ts, t in events],
        "days": days,
    }
