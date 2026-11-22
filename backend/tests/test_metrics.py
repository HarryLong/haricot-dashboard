"""Metric formulas (pure functions, no database)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.metrics import compute, count_episodes

T0 = datetime(2026, 11, 1, tzinfo=UTC)
FIVE = timedelta(minutes=5)


def series(values: list[int], step: timedelta = FIVE, start: datetime = T0):
    return [(start + i * step, v) for i, v in enumerate(values)]


def test_empty_window():
    assert compute([], T0, T0 + timedelta(days=1)) == {"readings": 0, "coverage_pct": 0.0}


def test_constant_in_range():
    readings = series([100] * 288)  # one day, every 5 min
    m = compute(readings, T0, T0 + timedelta(days=1))
    assert m["time_in_range_pct"] == pytest.approx(100)
    assert m["time_in_tight_range_pct"] == pytest.approx(100)
    assert m["mean_mgdl"] == pytest.approx(100)
    assert m["sd_mgdl"] == pytest.approx(0)
    assert m["cv_pct"] == pytest.approx(0)
    assert m["gmi_pct"] == pytest.approx(3.31 + 2.392)
    assert m["gmi_mmol_mol"] == pytest.approx(12.71 + 4.70587 * 100 / 18.016)
    assert m["gri"] == 0
    assert m["coverage_pct"] == pytest.approx(100)


def test_range_buckets_and_boundaries():
    # One reading in each band, equal weights; boundaries follow the consensus definitions.
    values = [53, 54, 69, 70, 180, 181, 250, 251]
    m = compute(series(values), T0, T0 + timedelta(minutes=40))
    assert m["time_very_low_pct"] == pytest.approx(12.5)  # 53
    assert m["time_low_pct"] == pytest.approx(25)  # 54, 69
    assert m["time_in_range_pct"] == pytest.approx(25)  # 70, 180
    assert m["time_high_pct"] == pytest.approx(25)  # 181, 250
    assert m["time_very_high_pct"] == pytest.approx(12.5)  # 251
    assert m["gri_hypo"] == pytest.approx(12.5 + 0.8 * 25)
    assert m["gri_hyper"] == pytest.approx(12.5 + 0.5 * 25)
    assert m["gri"] == 100  # 3.0×12.5 + 2.4×25 + 1.6×12.5 + 0.8×25 = 137.5, capped


def test_gri_formula_below_cap():
    # 1 of 20 readings very low (5%), 2 high (10%): GRI = 3.0×5 + 0.8×10 = 23
    values = [50] + [200, 200] + [120] * 17
    m = compute(series(values), T0, T0 + timedelta(minutes=100))
    assert m["gri"] == pytest.approx(23)


def test_gri_is_capped_at_100():
    m = compute(series([40] * 12), T0, T0 + timedelta(hours=1))
    assert m["time_very_low_pct"] == pytest.approx(100)
    assert m["gri"] == 100


def test_gap_does_not_inflate_the_reading_before_it():
    # 100 for an hour, then a 3-hour gap, then 300 for an hour: the reading before the gap
    # counts for 15 min, not 3 h.
    before = series([100] * 12)
    after = series([300] * 12, start=T0 + timedelta(hours=4))
    m = compute(before + after, T0, T0 + timedelta(hours=5))
    # weights: 11×5 + 15 = 70 min of 100; 12×5 = 60 min of 300
    assert m["time_in_range_pct"] == pytest.approx(100 * 70 / 130)
    assert m["coverage_pct"] == pytest.approx(100 * 120 / 300)


def test_one_minute_readings_weigh_like_five_minute_ones():
    fast = series([100] * 60, step=timedelta(minutes=1))  # one hour of 1-min readings
    slow = series([200] * 12, start=T0 + timedelta(hours=1))  # one hour of 5-min readings
    m = compute(fast + slow, T0, T0 + timedelta(hours=2))
    assert m["time_in_range_pct"] == pytest.approx(50, abs=1)


def test_risk_indices():
    low = compute(series([60] * 12), T0, T0 + timedelta(hours=1))
    high = compute(series([300] * 12), T0, T0 + timedelta(hours=1))
    assert low["lbgi"] > 2.5 and low["hbgi"] == 0
    assert high["hbgi"] > 10 and high["lbgi"] == 0


def test_episodes_need_15_minutes():
    # 3 low readings (10 min + 5) = 15 min -> episode; 2 low readings = 10 min -> none.
    readings = series([100, 65, 65, 65, 100, 65, 65, 100])
    assert count_episodes(readings, below=70) == 1


def test_episode_breaks_on_gap():
    first = series([60, 60])
    second = series([60, 60], start=T0 + timedelta(hours=1))
    assert count_episodes(first + second, below=70) == 0


def test_high_episode_until_end_of_data():
    assert count_episodes(series([100, 260, 270, 280]), above=250) == 1
