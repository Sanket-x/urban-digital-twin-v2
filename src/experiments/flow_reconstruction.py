"""Nonnegative link-flow reconstruction from calibration counts and network conservation.

This is an estimation layer, not simulated evidence. Observations of held-out roads are not inputs.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import lsq_linear
from scipy.sparse import csr_matrix, diags, vstack


def reconstruct(prior: np.ndarray, incidence: csr_matrix, observed_indices: np.ndarray,
                observed: np.ndarray, prior_weight: float, balance_weight: float) -> tuple[np.ndarray, dict]:
    prior = np.asarray(prior, dtype=float)
    observed = np.asarray(observed, dtype=float)
    idx = np.asarray(observed_indices, dtype=int)
    if len(idx) != len(observed) or len(np.unique(idx)) != len(idx):
        raise ValueError("Observation indices must be unique and match observations")
    if len(idx) == 0 or prior_weight <= 0 or balance_weight < 0:
        raise ValueError("Need observations, a positive prior weight and nonnegative balance weight")
    if not np.isfinite(prior).all() or not np.isfinite(observed).all() or (prior < 0).any() or (observed < 0).any():
        raise ValueError("Prior and observations must be finite and nonnegative")
    if incidence.shape[1] != len(prior):
        raise ValueError("Incidence matrix has the wrong number of edges")
    var = np.maximum(observed, 25)
    p = prior[idx]
    scale = float(np.sum(p * observed / var) / max(np.sum(p * p / var), 1e-9))
    base = np.maximum(scale * prior, 0.0)
    obs_matrix = csr_matrix((1 / np.sqrt(var), (np.arange(len(idx)), idx)), shape=(len(idx), len(prior)))
    prior_scale = np.sqrt(prior_weight / np.maximum(base, 25))
    node_variance = np.maximum(abs(incidence) @ base, 50)
    balance = diags(np.sqrt(balance_weight / node_variance)) @ incidence
    matrix = vstack([obs_matrix, diags(prior_scale), balance], format="csr")
    rhs = np.concatenate([observed / np.sqrt(var), base * prior_scale, np.zeros(incidence.shape[0])])
    fit = lsq_linear(matrix, rhs, bounds=(0, np.inf), method="trf", tol=1e-6, lsmr_tol=1e-6,
                     max_iter=150, lsmr_maxiter=400)
    return fit.x, {"success": bool(fit.success), "status": int(fit.status), "iterations": fit.nit,
                   "cost": float(fit.cost), "prior_scale": scale,
                   "node_imbalance_l1": float(np.abs(incidence @ fit.x).sum())}
