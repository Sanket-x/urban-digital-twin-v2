import numpy as np

from src.experiments.madrid_wide_context import wide_context


def test_a_road_label_never_enters_its_own_missing_counter_features():
    static = np.zeros((3, 1))
    distances = np.array([[0., 100, 200], [100, 0, 100], [200, 100, 0]])
    headings = np.tile([1., 0], (3, 1))
    lanes = np.ones(3)
    counts = np.array([100., 200, 300])
    args = (static, distances, distances, headings, lanes, ["avenue"] * 3, np.arange(3))
    x, base = wide_context(*args, counts)
    counts[0] = 10000
    changed, changed_base = wide_context(*args, counts)
    np.testing.assert_array_equal(x[0], changed[0])
    assert base[0] == changed_base[0]
    assert not np.array_equal(x[1], changed[1])


def test_unknown_road_uses_only_permitted_reference_labels():
    static = np.zeros((3, 1))
    distances = np.full((3, 3), np.inf)
    headings = np.tile([1., 0], (3, 1))
    lanes = np.array([1., 2, 3])
    _, base = wide_context(static, distances, distances, headings, lanes, [""] * 3,
                           np.array([0, 1]), np.array([100., 400.]))
    assert base[2] == 450  # Median of the two permitted per-lane flows, times three lanes.
