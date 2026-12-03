"""Convex dual solver for count-fitting with an entropy route-flow prior.

The primal has one variable per route. Its dual has one variable per counter, which avoids the
poor convergence of the earlier log-route-flow optimisation when the route pool is large.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix


def fit_entropy_routes(matrix: csr_matrix, observed: np.ndarray, variance: np.ndarray,
                       prior: np.ndarray, regularization: float = 0.03) -> tuple[np.ndarray, dict]:
    a = csr_matrix(matrix)
    y, var, q = map(lambda x: np.asarray(x, float), (observed, variance, prior))
    if a.shape != (len(y), len(q)) or len(var) != len(y):
        raise ValueError("Route matrix, observations, variance and prior shapes do not agree")
    if regularization <= 0 or (var <= 0).any() or (q <= 0).any() or (y < 0).any():
        raise ValueError("Need positive variance/prior/regularization and nonnegative observations")
    if not all(np.isfinite(v).all() for v in (y, var, q)):
        raise ValueError("Solver inputs must be finite")
    root_var = np.sqrt(var)
    lam = regularization
    cache = {}

    def calculate(u):
        if "u" not in cache or not np.array_equal(cache["u"], u):
            dual = 2 * u / root_var
            exponent = -np.asarray(a.T @ dual).ravel() / lam
            x = q * np.exp(np.clip(exponent, -500, 500))
            value = float(u @ u + dual @ y + lam * (x - q).sum())
            gradient = 2 * u + 2 * (y - a @ x) / root_var
            hessian = 2 * np.eye(len(y)) + (4 / lam) * ((a.multiply(x) @ a.T).toarray() /
                                                      np.outer(root_var, root_var))
            cache.update(u=u.copy(), value=value, gradient=gradient, hessian=hessian, x=x)
        return cache

    result = minimize(lambda u: calculate(u)["value"], np.zeros(len(y)),
                      jac=lambda u: calculate(u)["gradient"], hess=lambda u: calculate(u)["hessian"],
                      method="trust-exact", options={"maxiter": 200, "gtol": 1e-6, "max_trust_radius": 100})
    calculated = calculate(result.x)
    x = calculated["x"]
    residual = a @ x - y
    primal = float(np.sum(residual ** 2 / var) + lam * np.sum(x * np.log(np.maximum(x, 1e-300) / q) - x + q))
    dual_value = -calculated["value"]
    gap = max(0.0, primal - dual_value)
    relative_gap = gap / max(1.0, abs(primal), abs(dual_value))
    return x, {"success": bool(relative_gap < 1e-5), "primal_objective": primal, "dual_objective": dual_value,
               "relative_duality_gap": relative_gap, "optimizer_message": str(result.message),
               "iterations": result.nit, "gradient_max": float(np.max(np.abs(calculated["gradient"])))}
