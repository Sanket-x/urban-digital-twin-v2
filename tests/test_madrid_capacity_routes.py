import numpy as np
from scipy.optimize import brentq
from scipy.sparse import csr_matrix

from src.experiments.capacity_routes import fit_capacity_routes


def test_active_capacity_penalty_matches_independent_scalar_optimum():
    a = csr_matrix([[1.], [1.]])
    x, info = fit_capacity_routes(a, np.array([100., 40.]), np.ones(2), np.array([10.]), np.array([False, True]))
    optimum = brentq(lambda v: 2 * (v - 100) + 2 * max(0, v - 40) + .03 * np.log(v / 10), 1, 110)
    assert info["success"]
    np.testing.assert_allclose(x, [optimum], rtol=1e-6)


def test_inactive_capacity_does_not_raise_flow_toward_capacity():
    a = csr_matrix([[1.], [1.]])
    x, info = fit_capacity_routes(a, np.array([10., 100.]), np.ones(2), np.array([10.]), np.array([False, True]))
    assert info["success"]
    np.testing.assert_allclose(x, [10.], atol=1e-7)
    assert info["capacity_roads_exceeded"] == 0
