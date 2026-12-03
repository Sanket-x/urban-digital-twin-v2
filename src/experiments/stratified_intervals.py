"""Calendar-stratified, past-only residual intervals for frozen point forecasts."""
from __future__ import annotations

import numpy as np
import pandas as pd


def daytime(times: np.ndarray) -> np.ndarray:
    """Known forecast-target calendar label: 07:00 inclusive to 20:00 exclusive."""
    hours = pd.DatetimeIndex(times).hour
    return np.asarray((hours >= 7) & (hours < 20))


def stratified_radius(times: np.ndarray, errors: np.ndarray, issue_day: pd.Timestamp,
                      target_daytime: bool, fallback: float, window_days: int = 7,
                      min_samples: int = 100) -> float:
    """Never use residuals from an outcome on or after the issue-day boundary."""
    times, errors = np.asarray(times), np.asarray(errors, dtype=float)
    if len(times) != len(errors) or window_days < 1 or min_samples < 1:
        raise ValueError("Need matched residual timestamps and positive calibration limits")
    if not np.isfinite(fallback) or fallback < 0:
        raise ValueError("Fallback radius must be finite and nonnegative")
    if issue_day != issue_day.normalize():
        raise ValueError("Issue-day boundary must be midnight")
    cutoff = issue_day.to_datetime64()
    begin = (issue_day - pd.Timedelta(days=window_days)).to_datetime64()
    permitted = ((times < cutoff) & (times >= begin) & (daytime(times) == target_daytime)
                 & np.isfinite(errors) & (errors >= 0))
    known = errors[permitted]
    return float(np.quantile(known, 0.8, method="higher")) if len(known) >= min_samples else float(fallback)
