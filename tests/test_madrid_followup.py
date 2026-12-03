"""Protect the follow-up experiments' conservation, temporal availability and demand-preservation contracts."""
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import pytest
from scipy.sparse import csr_matrix

from scripts.madrid_october_confirm import unambiguous_clock_rows
from scripts.madrid_identifiability import geh_count_bounds
from scripts.madrid_queue_repair import free_insertion_routes
from scripts.madrid_spatial_demand import context_features
from src.experiments.flow_reconstruction import reconstruct
from src.experiments.madrid_calibration import geh


def test_conservation_reconstructs_a_missing_chain_flow():
    # One internal junction: incoming and outgoing flows must agree without observing the outgoing link.
    predicted, info = reconstruct(np.array([100.0, 1.0]), csr_matrix([[1.0, -1.0]]),
                                  np.array([0]), np.array([100.0]), 0.001, 1000)
    assert info["success"]
    assert predicted.min() >= 0
    assert abs(predicted[1] - 100) < 1


def test_flow_estimation_rejects_repeated_training_observations():
    with pytest.raises(ValueError, match="unique"):
        reconstruct(np.ones(2), csr_matrix([[1.0, -1.0]]), np.array([0, 0]), np.ones(2), 1, 1)


def test_count_context_excludes_the_road_own_label():
    static = np.ones((3, 1))
    prior = np.ones(3)
    distances = np.array([[0, 10, 20], [10, 0, 10], [20, 10, 0]], dtype=float)
    heading = np.array([[1.0, 0.0]] * 3)
    first = context_features(static, prior, distances, heading, ["road"] * 3,
                             np.array([0, 1]), np.array([10.0, 20.0]))
    changed = context_features(static, prior, distances, heading, ["road"] * 3,
                               np.array([0, 1]), np.array([9999.0, 20.0]))
    np.testing.assert_array_equal(first[0], changed[0])
    assert not np.array_equal(first[2], changed[2])  # an allowed reference count can affect another road


def test_dst_ambiguous_slots_are_excluded_without_guessing_or_averaging():
    raw = pd.DataFrame({"id": [1] * 4, "fecha": pd.to_datetime([
        "2026-10-25 01:45", "2026-10-25 02:15", "2026-10-25 02:15", "2026-10-25 03:00"]),
        "count": [1, 2, 3, 4]})
    kept, excluded = unambiguous_clock_rows(raw)
    assert excluded == 2
    assert kept["count"].tolist() == [1, 4]
    assert len(raw) == 4


def test_free_insertion_preserves_demand_and_paths(tmp_path):
    source, target = tmp_path / "original.xml", tmp_path / "free.xml"
    source.write_text('<routes><vehicle id="a" depart="1.23" departLane="best" departSpeed="max">'
                      '<route edges="x y z"/></vehicle><vehicle id="b" depart="9.87" departLane="best">'
                      '<route edges="u v"/></vehicle></routes>')
    assert free_insertion_routes(source, target) == 2
    before = list(ET.parse(source).getroot().iter("vehicle"))
    after = list(ET.parse(target).getroot().iter("vehicle"))
    for old, new in zip(before, after):
        assert new.get("departLane") == "free"
        assert {k: v for k, v in old.attrib.items() if k != "departLane"} == {
            k: v for k, v in new.attrib.items() if k != "departLane"}
        assert old.find("route").attrib == new.find("route").attrib


def test_identifiability_bands_satisfy_the_unchanged_geh_criterion():
    observed = np.array([0.0, 100.0, 1000.0])
    lower, upper = geh_count_bounds(observed)
    assert (lower >= 0).all() and (lower <= observed).all() and (upper >= observed).all()
    assert (geh(lower, observed) < 5).all()
    np.testing.assert_allclose(geh(upper, observed), np.full(3, 4.999), rtol=1e-9)


def test_queue_runner_rejects_unsafe_step_parameters_before_writing(tmp_path):
    from src.experiments.madrid_micro_runner import run

    with pytest.raises(ValueError, match="tau"):
        run(tmp_path / "net", tmp_path / "routes", tmp_path / "plan", {"tau": 0.1}, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_entropy_dual_matches_independent_scalar_optima():
    from scipy.optimize import brentq

    from src.experiments.entropy_routes import fit_entropy_routes

    prior = np.array([80.0, 150.0])
    observed = np.array([100.0, 200.0])
    variance = observed.copy()
    expected = np.array([brentq(lambda x, q=q, y=y, v=v: 2 * (x - y) / v + 0.03 * np.log(x / q), 1e-6, 10000)
                         for q, y, v in zip(prior, observed, variance)])
    got, certificate = fit_entropy_routes(csr_matrix(np.eye(2)), observed, variance, prior)
    np.testing.assert_allclose(got, expected, rtol=1e-7)
    assert certificate["success"] and certificate["relative_duality_gap"] < 1e-7
