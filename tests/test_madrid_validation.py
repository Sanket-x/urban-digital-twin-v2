"""Tests protect the actual evaluation contract: temporal gaps, leakage, quality and day pairing."""
import numpy as np
import pandas as pd
import pytest

from src.experiments.madrid_validation import clean_measurements, day_comparison, forecast_frame


@pytest.fixture
def readings():
    dates = pd.date_range("2026-07-20", "2026-09-03", freq="15min")
    return pd.DataFrame({"id": 1, "fecha": dates, "count": np.arange(len(dates), dtype=float) % 100,
                         "ocupacion": 5.0, "vmed": 30.0, "valid": True, "error": "N",
                         "periodo_integracion": 15})


def test_exact_targets_do_not_bridge_gaps(readings):
    missing = pd.Timestamp("2026-09-01 08:15")
    raw = readings[readings.fecha != missing]
    frame, _ = forecast_frame(raw, "count", 15)
    assert not frame.fecha.eq(missing - pd.Timedelta(minutes=15)).any()
    row = frame[frame.fecha == missing + pd.Timedelta(minutes=15)].iloc[0]
    assert np.isnan(row.lag_15)
    expected = raw.set_index("fecha").loc[row.fecha + pd.Timedelta(minutes=15), "count"]
    assert row.y == expected


def test_partitions_purge_future_labels(readings):
    frame, q = forecast_frame(readings, "count", 30)
    assert frame.loc[frame.split == "train", "target_time"].max() < pd.Timestamp("2026-08-01")
    assert frame.loc[frame.split == "validation", "target_time"].max() < pd.Timestamp("2026-09-01")
    assert frame.loc[frame.split == "test", "fecha"].min() >= pd.Timestamp("2026-09-01")
    assert q["purged_boundary_rows"] == 4


def test_future_targets_cannot_change_historical_profile(readings):
    before, _ = forecast_frame(readings, "count", 15)
    changed = readings.copy()
    changed.loc[changed.fecha >= "2026-08-01", "count"] += 10000
    after, _ = forecast_frame(changed, "count", 15)
    np.testing.assert_array_equal(before.historical, after.historical)


def test_quality_and_missing_are_not_zero(readings):
    raw = readings.iloc[:6].copy()
    raw.loc[0, "valid"] = False
    raw.loc[1, "periodo_integracion"] = 10
    raw.loc[2, "error"] = "S"
    raw.loc[3, "count"] = -1
    clean, q = clean_measurements(raw, "count")
    assert clean["count"].isna().sum() == 4 and q["excluded_values"] == 4
    raw.loc[4, "vmed"] = 0
    speed, _ = clean_measurements(raw, "vmed")
    assert np.isnan(speed.loc[4, "vmed"])


def test_duplicate_and_misaligned_timestamps_rejected(readings):
    with pytest.raises(ValueError, match="Duplicate"):
        forecast_frame(pd.concat([readings, readings.iloc[:1]]), "count", 15)
    raw = readings.copy()
    raw.loc[0, "fecha"] += pd.Timedelta(minutes=1)
    with pytest.raises(ValueError, match="15-minute"):
        forecast_frame(raw, "count", 15)


def test_daily_uncertainty_does_not_count_rows_as_independent():
    d = pd.DataFrame({"target_time": pd.to_datetime(["2026-09-01"] * 100 + ["2026-09-02"]),
                      "y": [0.0] * 101})
    result = day_comparison(d, np.ones(101), np.full(101, 2.0))
    assert result["days"] == 2 and result["days_improved"] == 2
    assert result["difference_ci95"] == [-1.0, -1.0]


def test_calibration_audit_recomputes_geh_and_rejects_bad_data():
    from scripts.madrid_audit import audit_metrics

    frame = pd.DataFrame({"edge": ["a", "b"], "observed_vph": [100, 100],
                          "simulated_vph": [100, 0], "geh": [0, 0]})
    assert audit_metrics(frame)["geh_lt5_share"] == 0.5  # never trusts a stored score
    with pytest.raises(ValueError, match="unique"):
        audit_metrics(pd.concat([frame, frame.iloc[:1]]))
    frame.loc[0, "simulated_vph"] = -1
    with pytest.raises(ValueError, match="nonnegative"):
        audit_metrics(frame)


def test_adaptive_intervals_never_use_unavailable_future_errors():
    from scripts.madrid_online_intervals import past_only_radius

    day = pd.Timestamp("2026-09-02")
    times = pd.to_datetime(["2026-09-01 08:00"] * 100 + ["2026-09-02 08:00"] * 100).to_numpy()
    errors = np.array([2.0] * 100 + [10000.0] * 100)
    assert past_only_radius(times, errors, day, 3) == 2.0
    assert past_only_radius(times, errors, pd.Timestamp("2026-09-01"), 3) == 3
