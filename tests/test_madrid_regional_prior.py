import numpy as np
import pandas as pd
import pytest

from src.experiments.regional_prior import survey_point_metadata, window_entries


def test_point_indices_skip_unmapped_trips_but_keep_original_filtered_trip_id():
    survey = pd.DataFrame({"VORIHORAINI": [700, 730, 800, 900], "MODO_PRIORITARIO": [11, 11, 11, 1],
                           "VORIZT1259": [1, 999, 2, 1], "VDESZT1259": [2, 1, 1, 2],
                           "ELE_G_POND_ESC2": [10., 30., 20., 40.]})
    points = survey_point_metadata(survey, {1, 2}, k=2)
    assert points.trip.tolist() == [0, 0, 2, 2]
    assert points.w.tolist() == [5., 5., 10., 10.]
    assert points.departure.tolist() == [25200., 25200., 28800., 28800.]


def test_window_counts_entry_time_and_repeated_crossings_with_exact_boundaries():
    rows = window_entries(["a", "b", "a", "b"], np.array([28800., 30000., 32400., 32500.]),
                           28700., {"a": 0, "b": 1})
    assert rows == [1, 0]  # a entered before the window; final b entered exactly at the excluded end.


def test_departing_on_a_counter_road_in_the_window_is_counted():
    assert window_entries(["a"], np.array([28810.]), 28800., {"a": 3}) == [3]


def test_nonchronological_cached_times_are_rejected():
    with pytest.raises(ValueError, match="chronological"):
        window_entries(["a", "b"], np.array([28700., 30000.]), 28800., {"a": 0})
