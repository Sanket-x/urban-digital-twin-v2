import numpy as np
import pandas as pd
import pytest

from src.experiments.stratified_intervals import daytime, stratified_radius


def test_calendar_group_uses_exact_target_hour_boundaries():
    times = pd.to_datetime(["2026-09-01 06:45", "2026-09-01 07:00", "2026-09-01 19:45", "2026-09-01 20:00"])
    assert daytime(times).tolist() == [False, True, True, False]


def test_future_other_period_and_old_residuals_cannot_change_radius():
    times = pd.to_datetime(["2026-09-03 12:00", "2026-09-04 12:00", "2026-09-04 03:00",
                            "2026-09-05 00:00", "2026-09-05 12:00", "2026-08-25 12:00"]).to_numpy()
    errors = np.array([2, 4, 800, 900, 1000, 700])
    value = stratified_radius(times, errors, pd.Timestamp("2026-09-05"), True, 15, min_samples=2)
    assert value == 4
    errors[2:] *= 100
    assert stratified_radius(times, errors, pd.Timestamp("2026-09-05"), True, 15, min_samples=2) == value


def test_insufficient_finite_group_observations_use_fallback():
    times = pd.to_datetime(["2026-09-03 12:00", "2026-09-04 12:00"]).to_numpy()
    assert stratified_radius(times, [np.nan, 2], pd.Timestamp("2026-09-05"), True, 9, min_samples=2) == 9
    assert stratified_radius(times, [1, 2], pd.Timestamp("2026-09-05"), False, 9, min_samples=2) == 9


def test_unaligned_issue_boundary_is_rejected():
    with pytest.raises(ValueError, match="midnight"):
        stratified_radius(np.array([], dtype="datetime64[ns]"), [], pd.Timestamp("2026-09-05 12:00"), True, 9)
