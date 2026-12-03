import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from src.experiments import local_route_problem


def test_excluded_local_labels_cannot_change_fit_targets_scaling_or_year_bridge(monkeypatch):
    problem = local_route_problem.LocalRouteProblem.__new__(local_route_problem.LocalRouteProblem)
    problem.calib, problem.held = ["a", "b"], ["held"]
    problem.cy = np.array([100., 200.])
    problem.observed = pd.Series({"a": 100., "b": 200., "held": 999.})
    problem.old_q, problem.new_q = np.array([10., 20.]), np.array([8., 22.])
    problem.ei = {"a": 0, "b": 1, "held": 2, "tmp": 3}
    problem.matrix = csr_matrix([[1., 0.], [0., 1.], [1., 1.], [.5, .5]])
    problem.new = pd.DataFrame({"edge": ["tmp"], "h08": [5.], "year": [2024]})
    problem.overlap = pd.DataFrame({"edge": ["a", "b"], "h08": [50., 77.], "year": [2024, 2024]})
    captured = []

    def inspect(matrix, observed, variance, prior, regularization):
        captured.append((matrix.toarray(), observed.copy(), variance.copy(), prior.copy()))
        return prior, {"success": True}

    monkeypatch.setattr(local_route_problem, "fit_entropy_routes", inspect)
    arguments = (np.array([0]), np.array([1]), np.array([42.]), .5, 30.)
    problem.fit(*arguments)
    problem.cy[1] = 100000.
    problem.observed.loc[["b", "held"]] = [-10000., 9999999.]
    problem.fit(*arguments)
    for before, after in zip(captured[0], captured[1]):
        np.testing.assert_array_equal(before, after)
