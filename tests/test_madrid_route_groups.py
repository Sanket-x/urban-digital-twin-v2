import numpy as np
import pytest
from scipy.sparse import csr_matrix

from src.experiments.route_groups import route_group_expansion


def test_grouping_preserves_vehicle_mass_route_shares_and_link_counts():
    prior = np.array([2., 6., 5.])
    expansion, total = route_group_expansion(prior, [("o", "d"), ("o", "d"), ("x", "y")])
    np.testing.assert_allclose(total, [8., 5.])
    np.testing.assert_allclose(expansion @ total, prior)
    np.testing.assert_allclose(np.asarray(expansion.sum(axis=0)).ravel(), 1)
    assigned = expansion @ np.array([16., 15.])
    np.testing.assert_allclose(assigned, [4., 12., 15.])
    a = csr_matrix([[1., 0., 1.], [1., 1., 0.]])
    np.testing.assert_allclose((a @ expansion) @ [16., 15.], a @ assigned)
    assert assigned.sum() == 31


def test_individual_groups_are_exactly_the_original_route_problem():
    q = np.array([3., 7., 1.])
    expansion, total = route_group_expansion(q, [(0,), (1,), (2,)])
    np.testing.assert_array_equal(expansion.toarray(), np.eye(3))
    np.testing.assert_array_equal(total, q)


@pytest.mark.parametrize("prior,keys", [([0.], [(0,)]), ([float('nan')], [(0,)]), ([2.], [])])
def test_grouping_rejects_invalid_priors(prior, keys):
    with pytest.raises(ValueError):
        route_group_expansion(np.array(prior), keys)
