"""Glucose metrics over a window (docs/architecture.md, "Metrics").

Pure functions on (timestamp, mg/dL) readings; the API layer loads the readings.
All values are returned in mg/dL; the frontend converts to mmol/L for display.

Time weighting: each reading counts for the gap to the next reading, capped at 15 min, and the
last reading counts for 5 min. Gaps therefore don't inflate the reading before them, and
1-minute readings don't outweigh 5-minute ones.
"""

import math
from collections.abc import Sequence
from datetime import datetime, timedelta

# International consensus thresholds, mg/dL (3.0 / 3.9 / 7.8 / 10.0 / 13.9 mmol/L).
VERY_LOW = 54  # < 54          time very low (TBR2)
LOW = 70  # 54-69              time low (TBR1)
TIGHT_HIGH = 140  # 70-140     time in tight range (TITR)
HIGH = 180  # 70-180           time in range (TIR)
VERY_HIGH = 250  # 181-250 high (TAR1), > 250 very high (TAR2)

MAX_GAP = timedelta(minutes=15)
NOMINAL = timedelta(minutes=5)
EPISODE_MIN = timedelta(minutes=15)

Readings = Sequence[tuple[datetime, int]]


def _weights(readings: Readings) -> list[float]:
    """Seconds each reading stands for (sorted input)."""
    out = []
    for i, (ts, _) in enumerate(readings):
        gap = readings[i + 1][0] - ts if i + 1 < len(readings) else NOMINAL
        out.append(min(gap, MAX_GAP).total_seconds())
    return out


def _risk(mgdl: int) -> float:
    """Kovatchev symmetrised risk: negative f = low side, positive = high side."""
    return 1.509 * (math.log(mgdl) ** 1.084 - 5.381)


def episodes(
    readings: Readings, below: int | None = None, above: int | None = None
) -> list[tuple[datetime, datetime, int]]:
    """Runs of consecutive readings beyond a threshold lasting at least 15 min, as
    (first reading, last reading, most extreme mg/dL).

    A run breaks when a reading is back in range or when there is a gap over 15 min.
    Duration = last - first reading + 5 min (the last reading's own interval).
    """

    def beyond(mgdl: int) -> bool:
        return (below is not None and mgdl < below) or (above is not None and mgdl > above)

    found: list[tuple[datetime, datetime, int]] = []
    run: list[tuple[datetime, int]] = []

    def close() -> None:
        if run and run[-1][0] - run[0][0] + NOMINAL >= EPISODE_MIN:
            values = [g for _, g in run]
            found.append((run[0][0], run[-1][0], min(values) if below is not None else max(values)))
        run.clear()

    for ts, mgdl in readings:
        if run and (not beyond(mgdl) or ts - run[-1][0] > MAX_GAP):
            close()
        if beyond(mgdl):
            run.append((ts, mgdl))
    close()
    return found


def count_episodes(readings: Readings, below: int | None = None, above: int | None = None) -> int:
    return len(episodes(readings, below=below, above=above))


def compute(readings: Readings, start: datetime, end: datetime) -> dict:
    """Metrics block for readings (sorted by time) inside [start, end)."""
    window_s = (end - start).total_seconds()
    if not readings:
        return {"readings": 0, "coverage_pct": 0.0}

    weights = _weights(readings)
    total = sum(weights)

    def pct(cond) -> float:
        return 100 * sum(w for w, (_, g) in zip(weights, readings, strict=True) if cond(g)) / total

    very_low = pct(lambda g: g < VERY_LOW)
    low = pct(lambda g: VERY_LOW <= g < LOW)
    in_range = pct(lambda g: LOW <= g <= HIGH)
    tight = pct(lambda g: LOW <= g <= TIGHT_HIGH)
    high = pct(lambda g: HIGH < g <= VERY_HIGH)
    very_high = pct(lambda g: g > VERY_HIGH)

    mean = sum(w * g for w, (_, g) in zip(weights, readings, strict=True)) / total
    var = sum(w * (g - mean) ** 2 for w, (_, g) in zip(weights, readings, strict=True)) / total
    sd = math.sqrt(var)

    lbgi = hbgi = 0.0
    for w, (_, g) in zip(weights, readings, strict=True):
        f = _risk(g)
        r = 10 * f * f
        if f < 0:
            lbgi += w * r
        else:
            hbgi += w * r

    covered = sum(min(w, NOMINAL.total_seconds()) for w in weights)

    return {
        "readings": len(readings),
        "coverage_pct": min(100.0, 100 * covered / window_s) if window_s > 0 else 0.0,
        "time_very_low_pct": very_low,
        "time_low_pct": low,
        "time_in_range_pct": in_range,
        "time_in_tight_range_pct": tight,
        "time_high_pct": high,
        "time_very_high_pct": very_high,
        "mean_mgdl": mean,
        "sd_mgdl": sd,
        "cv_pct": 100 * sd / mean,
        "gmi_pct": 3.31 + 0.02392 * mean,
        "gmi_mmol_mol": 12.71 + 4.70587 * (mean / 18.016),
        "gri": min(100.0, 3.0 * very_low + 2.4 * low + 1.6 * very_high + 0.8 * high),
        "gri_hypo": very_low + 0.8 * low,
        "gri_hyper": very_high + 0.5 * high,
        "lbgi": lbgi / total,
        "hbgi": hbgi / total,
        "low_episodes": count_episodes(readings, below=LOW),
        "high_episodes": count_episodes(readings, above=VERY_HIGH),
    }
