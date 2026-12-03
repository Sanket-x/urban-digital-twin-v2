from datetime import date

import pandas as pd

from scripts.madrid_rain_match import weather_classes
from src.api import realdata
from src.api.features import _paired_reliability


def test_dry_control_requires_two_prior_valid_zero_hours_and_local_clock():
    weather = pd.DataFrame({"clock": pd.date_range("2026-06-01 01:00", periods=8, freq="h"),
                            "rain_mm": [0., 0., 0., .3, 0., None, 0., 0.]})
    result = weather_classes(weather, "local", .2)
    classes = result.set_index("hour_end")["class"]
    assert classes[pd.Timestamp("2026-06-01 01:00Z")] == "dry"
    assert classes[pd.Timestamp("2026-06-01 02:00Z")] == "wet"
    assert classes[pd.Timestamp("2026-06-01 06:00Z")] == "exclude"


def test_forecast_replay_scopes_rows_and_preserves_unknown_reading_age(tmp_path, monkeypatch):
    path = tmp_path / "data/processed/madrid_forecast_replay.parquet"
    path.parent.mkdir(parents=True)
    pd.DataFrame({"day": ["2026-09-30"] * 2, "detector": [107, 108], "metric": ["flow", "flow"], "horizon": [15, 15],
                  "slot": [95, 1], "target_time": ["2026-10-01T00:00", "2026-09-30T00:30"],
                  "point": [100., 120.], "low": [80., 90.], "high": [120., 150.],
                  "reading_age_minutes": [-1, 0]}).to_parquet(path, index=False)
    monkeypatch.setattr(realdata, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(realdata, "city", lambda _: {})
    response = realdata.observed_forecast("madrid_core", date(2026, 9, 30), 107, "flow", 15)
    assert response["rows"] == [{"slot": 95, "target_time": "2026-10-01T00:00", "point": 100., "low": 80.,
                                 "high": 120., "reading_age_minutes": None}]
    assert realdata.observed_forecast("madrid_core", date(2026, 8, 30), 107, "flow", 15)["rows"] == []


def test_reliability_requires_both_less_delay_and_no_extra_unserved_trips():
    delay = pd.Series([-20., -10., 30., -100.], index=[1, 2, 3, 4])
    unserved = pd.Series([1, 0, 0], index=[1, 2, 3])
    assert _paired_reliability(delay, unserved) == {"pairs": 3, "wins": 1,
                                                   "worst_delay_change_veh_h": 30.,
                                                   "largest_unserved_increase": 1.}
