"""The dashboard's statistics, server-side, for the MCP server (app/mcp_server.py).

Mirrors frontend/src/stats.ts tile by tile (same definitions, targets, better direction), so an
agent sees the numbers the dashboard shows. Keep the two in sync when a tile changes.
Glucose values are in mmol/L here (the API's metrics block is mg/dL).
"""

from statistics import fmean
from typing import Any

MMOL = 18.016


def to_mmol(mgdl: float | None) -> float | None:
    return None if mgdl is None else mgdl / MMOL


def _r(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


def _stat(
    key: str,
    label: str,
    value: float | None,
    unit: str,
    digits: int = 1,
    *,
    detail: str | None = None,
    target: str | None = None,
    meets_target: bool | None = None,
    better: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"key": key, "label": label, "value": _r(value, digits), "unit": unit}
    if detail:
        out["detail"] = detail
    if target:
        out["target"] = target
        if meets_target is not None and value is not None:
            out["meets_target"] = meets_target
    if better:
        out["better"] = better  # which direction is an improvement
    out["_digits"] = digits  # for compare(); removed by public()
    return out


def glucose_stats(m: dict[str, Any]) -> list[dict[str, Any]]:
    """From metrics.compute() output (mg/dL)."""
    if not m.get("readings"):
        return [
            _stat("readings", "Readings", 0, "", 0, detail="no glucose readings in this window")
        ]
    below = m["time_low_pct"] + m["time_very_low_pct"]
    above = m["time_high_pct"] + m["time_very_high_pct"]
    return [
        _stat("time_in_range", "Time in range", m["time_in_range_pct"], "%",
              detail="3.9-10.0 mmol/L", target="> 70%",
              meets_target=m["time_in_range_pct"] > 70, better="higher"),
        _stat("time_in_tight_range", "Time in tight range", m["time_in_tight_range_pct"], "%",
              detail="3.9-7.8 mmol/L", target="> 50%",
              meets_target=m["time_in_tight_range_pct"] > 50, better="higher"),
        _stat("time_below_range", "Time below range", below, "%", detail="< 3.9 mmol/L",
              target="< 4%", meets_target=below < 4, better="lower"),
        _stat("time_very_low", "Time very low", m["time_very_low_pct"], "%",
              detail="< 3.0 mmol/L", target="< 1%",
              meets_target=m["time_very_low_pct"] < 1, better="lower"),
        _stat("time_above_range", "Time above range", above, "%", detail="> 10.0 mmol/L",
              target="< 25%", meets_target=above < 25, better="lower"),
        _stat("time_very_high", "Time very high", m["time_very_high_pct"], "%",
              detail="> 13.9 mmol/L", target="< 5%",
              meets_target=m["time_very_high_pct"] < 5, better="lower"),
        _stat("mean_glucose", "Mean glucose", to_mmol(m["mean_mgdl"]), "mmol/L"),
        _stat("sd", "Standard deviation", to_mmol(m["sd_mgdl"]), "mmol/L"),
        _stat("gmi", "GMI (estimated HbA1c)", m["gmi_pct"], "%",
              detail=f"{m['gmi_mmol_mol']:.0f} mmol/mol", target="< 7% (53 mmol/mol)",
              meets_target=m["gmi_pct"] < 7, better="lower"),
        _stat("cv", "CV (variability)", m["cv_pct"], "%", target="<= 36%",
              meets_target=m["cv_pct"] <= 36, better="lower"),
        _stat("gri", "GRI (glycemia risk index, 0-100)", m["gri"], "", 1,
              detail=f"hypo component {m['gri_hypo']:.1f}, hyper component {m['gri_hyper']:.1f}",
              target="lower is better", better="lower"),
        _stat("lbgi", "LBGI", m["lbgi"], "", detail=_lbgi_band(m["lbgi"]), target="< 2.5",
              meets_target=m["lbgi"] < 2.5, better="lower"),
        _stat("hbgi", "HBGI", m["hbgi"], "", detail=_hbgi_band(m["hbgi"]), target="< 4.5",
              meets_target=m["hbgi"] < 4.5, better="lower"),
        _stat("low_episodes", "Low episodes", m["low_episodes"], "", 0,
              detail="< 3.9 mmol/L for >= 15 min", better="lower"),
        _stat("high_episodes", "High episodes", m["high_episodes"], "", 0,
              detail="> 13.9 mmol/L for >= 15 min", better="lower"),
        _stat("coverage", "Sensor coverage", m["coverage_pct"], "%", 0,
              detail=f"{m['readings']} readings", target=">= 70%",
              meets_target=m["coverage_pct"] >= 70, better="higher"),
    ]  # fmt: skip


def _lbgi_band(v: float) -> str:
    if v < 1.1:
        return "minimal risk"
    if v < 2.5:
        return "low risk"
    return "moderate risk" if v <= 5 else "high risk"


def _hbgi_band(v: float) -> str:
    if v < 4.5:
        return "low risk"
    return "moderate risk" if v <= 9 else "high risk"


def _avg(values: list[float]) -> float | None:
    return fmean(values) if values else None


def insulin_stats(days: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """From the days of insulin_api.insulin(). Averages use only days whose Glooko daily row
    agrees with the detail rows (as on the dashboard)."""
    if not days:
        detail = "no insulin data in this window (Glooko not imported yet?)"
        return [_stat("insulin_days", "Days with insulin data", 0, "", 0, detail=detail)]
    consistent = [d for d in days if d["total_u"] is not None and d["consistent"] is True]
    tdd = _avg([d["total_u"] for d in consistent])
    basal = _avg([d["basal_u"] for d in consistent])
    bolus = _avg([d["bolus_u"] for d in consistent])
    basal_share = 100 * basal / tdd if tdd and basal is not None else None
    bolus_days = [d for d in days if d["bolus_count"] > 0]
    with_carbs = [d for d in consistent if d["carbs_g"] > 0]
    carb_sum = sum(d["carbs_g"] for d in with_carbs)
    per_10g = 10 * sum(d["total_u"] for d in with_carbs) / carb_sum if carb_sum else None
    left_out = len([d for d in days if d["consistent"] is False])
    return [
        _stat("total_daily_dose", "Total daily dose", tdd, "U",
              detail=f"average of {len(consistent)} days with consistent Glooko totals"
              + (f" ({left_out} inconsistent days left out)" if left_out else "")),
        _stat("basal_per_day", "Basal per day", basal, "U", detail="delivered by CamAPS"),
        _stat("bolus_per_day", "Bolus per day", bolus, "U"),
        _stat("basal_share", "Basal share of total", basal_share, "%", 0),
        _stat("carbs_per_day", "Carbs", _avg([d["carbs_g"] for d in bolus_days]), "g/day", 0,
              detail="entered with boluses, days with boluses"),
        _stat("boluses_per_day", "Boluses", _avg([d["bolus_count"] for d in bolus_days]),
              "/day"),
        _stat("insulin_per_10g_carbs", "Insulin per 10 g carbs", per_10g, "U", 2,
              detail=f"whole-day insulin / carbs, {len(with_carbs)} days"),
        _stat("estimated_isf", "Estimated ISF", 100 / tdd if tdd else None, "mmol/L/U",
              detail="100 rule: 100 / total daily dose; an estimate, not a measurement"),
    ]  # fmt: skip


def infusion_stats(history: dict[str, Any]) -> list[dict[str, Any]]:
    """From infusion_api.list_changes()."""
    s = history["stats"]
    days = history["interval_days"]
    return [
        _stat("set_changes", "Infusion set changes", s["count"], "", 0),
        _stat("mean_wear_days", "Average wear time", s["mean_days"], "days",
              detail=f"median {_r(s['median_days'], 1)} days, shortest {_r(s['min_days'], 1)}, "
              f"longest {_r(s['max_days'], 1)}; configured interval {days} days"),
        _stat("late_changes", "Late changes", s["late"] if s["intervals"] else None, "", 0,
              detail=f"of {s['intervals']} intervals, worn more than {days} days + 1 h",
              target="none late", meets_target=s["late"] == 0, better="lower"),
    ]  # fmt: skip


def public(stats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in s.items() if not k.startswith("_")} for s in stats]


def compare(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A, B and delta = A - B per statistic (matched by key), with better/worse where the
    statistic has a better direction. Percentages differ in percentage points."""
    by_key = {s["key"]: s for s in b}
    out = []
    for sa in a:
        sb = by_key.get(sa["key"])
        row: dict[str, Any] = {
            "key": sa["key"],
            "label": sa["label"],
            "unit": "percentage points" if sa["unit"] == "%" else sa["unit"],
            "a": sa["value"],
            "b": sb["value"] if sb else None,
        }
        if row["a"] is not None and row["b"] is not None:
            delta = round(row["a"] - row["b"], sa["_digits"])
            row["delta"] = delta
            if delta == 0:
                row["verdict"] = "no change"
            elif sa.get("better"):
                improved = delta > 0 if sa["better"] == "higher" else delta < 0
                row["verdict"] = "better" if improved else "worse"
        out.append(row)
    return out
