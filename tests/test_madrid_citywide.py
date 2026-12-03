"""Protect outside-road isolation and matrix-free optimizer equivalence."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from scripts.madrid_citywide_inputs import edge_point_index, morning_rows, outside_reference_ids
from scripts.madrid_endpoint_fit import forbidden_endpoint
from scripts.madrid_sparse_route_fit import fit_entropy_routes
from src.experiments.entropy_routes import fit_entropy_routes as dense_fit
from scripts.madrid_boundary_counter_fit import auxiliary_counter_targets


def test_excluded_ids_and_core_road_aliases_cannot_enter_outside_inputs():
    mapping = pd.DataFrame({"id": [1, 2, 3, 4], "edge": ["core", "alias", "outside", None]})
    permitted = outside_reference_ids(mapping, {1}, {"core", "alias"})
    assert permitted == {3}
    raw = pd.DataFrame({"id": [1, 2, 3, 4], "fecha": ["2026-04-06 08:00:00"] * 4,
                        "intensidad": [100, 200, 300, 400], "error": ["N"] * 4})
    before = morning_rows(raw, permitted)
    raw.loc[raw.id.ne(3), "intensidad"] = 10**9
    pd.testing.assert_frame_equal(before, morning_rows(raw, permitted))
    assert before["count"].tolist() == [75]


def test_preparation_preserves_missingness_and_morning_weekday_boundaries():
    raw = pd.DataFrame({"id": [3] * 5, "fecha": ["2026-04-06 06:45:00", "2026-04-06 07:00:00",
                        "2026-04-06 08:45:00", "2026-04-06 09:00:00", "2026-04-05 08:00:00"],
                        "intensidad": [10, -1, 40, 10, 10], "error": ["N", "N", "E", "N", "N"]})
    actual = morning_rows(raw, {3})
    assert len(actual) == 2 and actual.valid.tolist() == [False, False]
    assert np.isnan(actual["count"].iloc[0])


def test_sparse_dual_matches_dense_solution_and_certificate_on_interacting_routes():
    matrix = csr_matrix([[1, 1, 0, 0], [0, 1, 1, 0], [1, 0, 0, 1]], dtype=float)
    observed, prior = np.array([300., 250., 140.]), np.array([50., 80., 100., 20.])
    expected, _ = dense_fit(matrix, observed, observed, prior)
    actual, certificate = fit_entropy_routes(matrix, observed, observed, prior)
    assert certificate["success"] and certificate["relative_duality_gap"] < 1e-7
    np.testing.assert_allclose(actual, expected, rtol=1e-5, atol=1e-6)


def test_endpoint_restriction_preserves_boundary_access_and_residential_origins():
    for road_type, fringe, expected in [("highway.motorway", True, False),
                                         ("highway.motorway", False, True),
                                         ("highway.residential", False, False)]:
        edge = SimpleNamespace(getType=lambda t=road_type: t, getIncoming=lambda: {}, getOutgoing=lambda: {},
                               is_fringe=lambda connections, f=fringe: f)
        assert forbidden_endpoint(edge, True, ("motorway", "trunk")) == expected


def test_spatial_index_keeps_nearby_positions_along_long_edges():
    edges = [SimpleNamespace(getShape=lambda: [(0, 0), (1000, 0)]),
             SimpleNamespace(getShape=lambda: [(0, 100), (1000, 100)])]
    tree, owners = edge_point_index(edges)
    assert set(owners[tree.query_ball_point([15, 19], 30)]) == {0}
    assert set(owners[tree.query_ball_point([995, 19], 30)]) == {0}


def test_auxiliary_current_counters_exclude_every_scored_road_and_alias():
    dates = [pd.Timestamp('2026-04-06 08:00') + pd.Timedelta(days=d, minutes=q * 15)
             for d in range(4) for q in range(4)]
    mapping = pd.DataFrame({'id': [1, 2, 3], 'edge': ['heldout', 'heldout', 'unscored']})
    raw = pd.concat([pd.DataFrame({'id': i, 'fecha': dates, 'count': float(i * 10), 'valid': True})
                     for i in (1, 2, 3)], ignore_index=True)
    before = auxiliary_counter_targets(raw, mapping, {'heldout'}, 2)
    raw.loc[raw.id.ne(3), 'count'] = 10**9
    pd.testing.assert_frame_equal(before, auxiliary_counter_targets(raw, mapping, {'heldout'}, 2))
    assert before.id.tolist() == [3] and before.hourly_vph.tolist() == [120]
