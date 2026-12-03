"""Matrix-free entropy-route dual, with the same primal/dual optimality certificate."""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix


def fit_entropy_routes(matrix, observed, variance, prior, regularization=0.03):
    a = csr_matrix(matrix)
    y, var, q = map(lambda value: np.asarray(value, float), (observed, variance, prior))
    if a.shape != (len(y), len(q)) or len(var) != len(y):
        raise ValueError("Route-fit dimensions do not agree")
    if (regularization <= 0 or (var <= 0).any() or (q <= 0).any() or (y < 0).any()
            or not all(np.isfinite(v).all() for v in (y, var, q))):
        raise ValueError("Need finite nonnegative observations and positive variance, prior and regularization")
    root_var, lam = np.sqrt(var), regularization
    cache = {}

    def calculate(u):
        if "u" not in cache or not np.array_equal(cache["u"], u):
            dual = 2 * u / root_var
            x = q * np.exp(np.clip(-np.asarray(a.T @ dual).ravel() / lam, -500, 500))
            value = float(u @ u + dual @ y + lam * (x - q).sum())
            gradient = 2 * u + 2 * (y - a @ x) / root_var
            cache.update(u=u.copy(), value=value, gradient=gradient, x=x)
        return cache

    def hessp(u, vector):
        x = calculate(u)["x"]
        return 2 * vector + 4 / lam / root_var * (a @ (x * (a.T @ (vector / root_var))))

    result = minimize(lambda u: calculate(u)["value"], np.zeros(len(y)),
                      jac=lambda u: calculate(u)["gradient"], hessp=hessp,
                      method="trust-krylov", options={"maxiter": 300, "gtol": 1e-6})
    calculated = calculate(result.x)
    x = calculated["x"]
    residual = a @ x - y
    primal = float(np.sum(residual ** 2 / var) + lam * np.sum(x * np.log(np.maximum(x, 1e-300) / q) - x + q))
    dual = -calculated["value"]
    gap = max(0.0, primal - dual) / max(1.0, abs(primal), abs(dual))
    return x, {"success": bool(gap < 1e-5), "primal_objective": primal, "dual_objective": dual,
               "relative_duality_gap": gap, "optimizer_message": str(result.message),
               "iterations": result.nit, "gradient_max": float(np.max(np.abs(calculated["gradient"]))),
               "solver": "matrix-free trust-krylov dual"}
