"""Entropy route fit with one-sided penalties on independently estimated entry capacities."""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix


def fit_capacity_routes(matrix: csr_matrix, observed: np.ndarray, variance: np.ndarray,
                        prior: np.ndarray, capacity_rows: np.ndarray,
                        regularization: float = .03) -> tuple[np.ndarray, dict]:
    a = csr_matrix(matrix)
    y, var, q = (np.asarray(v, float) for v in (observed, variance, prior))
    capped = np.asarray(capacity_rows, bool)
    if a.shape != (len(y), len(q)) or len(var) != len(y) or len(capped) != len(y):
        raise ValueError("Route fit dimensions must agree")
    if (var <= 0).any() or (q <= 0).any() or (y < 0).any() or regularization <= 0:
        raise ValueError("Need positive variance/prior/regularization and nonnegative observations")
    if not all(np.isfinite(v).all() for v in (y, var, q)):
        raise ValueError("Route fit inputs must be finite")
    root_var, lam = np.sqrt(var), regularization

    def evaluate(u):
        dual = 2 * u / root_var
        exponent = -np.asarray(a.T @ dual).ravel() / lam
        x = q * np.exp(np.clip(exponent, -500, 500))
        objective = float(u @ u + dual @ y + lam * (x - q).sum())
        gradient = 2 * u + 2 * (y - a @ x) / root_var
        return objective, gradient, x

    bounds = [(0, None) if c else (None, None) for c in capped]
    result = minimize(lambda u: evaluate(u)[:2], np.zeros(len(y)), jac=True, bounds=bounds,
                      method="L-BFGS-B", options={"maxiter": 4000, "ftol": 1e-14, "gtol": 1e-7, "maxls": 50})
    value, gradient, x = evaluate(result.x)
    residual = a @ x - y
    residual[capped] = np.maximum(residual[capped], 0)
    primal = float(np.sum(residual ** 2 / var) + lam * np.sum(x * np.log(np.maximum(x, 1e-300) / q) - x + q))
    gap = max(0., primal + value)
    relative_gap = gap / max(1., abs(primal), abs(value))
    return x, {"success": bool(relative_gap < 1e-5), "relative_duality_gap": relative_gap,
               "primal_objective": primal, "dual_objective": -value,
               "optimizer_message": str(result.message), "iterations": result.nit,
               "max_capacity_excess_vph": float(residual[capped].max()) if capped.any() else 0.,
               "capacity_roads_exceeded": int((residual[capped] > .01).sum()),
               "scope": "Soft capacity penalty, not proof of insertability in SUMO"}
