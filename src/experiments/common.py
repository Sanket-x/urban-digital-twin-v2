"""Shared helpers for experiments: scenario factories and statistics."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy import stats

from src.config import PROJECT_ROOT, AppConfig
from src.simulation.scenario import Incident, Scenario

SITES_FILE = PROJECT_ROOT / "scenarios" / "incident_sites.yaml"


def level_scenario(cfg: AppConfig, level: str, seed: int, network_id: str | None = None,
                   name: str | None = None, **kw) -> Scenario:
    """Scenario for a named demand level (low/medium/peak) from the config."""
    if level not in cfg.demand.levels:
        raise ValueError(f"unknown demand level '{level}'")
    return Scenario(name=name or f"{level}-s{seed}", network_id=network_id or cfg.study_area.id,
                    vehicles_per_hour=cfg.demand.levels[level], demand_profile=cfg.demand.profiles[level],
                    demand_level=level, seed=seed, demand_duration=cfg.simulation.demand_duration,
                    max_duration=cfg.simulation.max_duration, **kw)


def load_sites(path: Path = SITES_FILE, network_id: str | None = None) -> list[dict]:
    """Incident sites; ``scenarios/incident_sites_<network_id>.yaml`` when it exists (other cities)."""
    own = SITES_FILE.with_name(f"incident_sites_{network_id}.yaml") if network_id else None
    if own is not None and own.exists():
        path = own
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)["sites"]


def site_incident(site: dict) -> Incident:
    return Incident(edges=(str(site["edge"]),), start=int(site["start"]), end=int(site["end"]))


def ci95(x: np.ndarray) -> tuple[float, float]:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 2:
        return (float("nan"), float("nan"))
    h = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / math.sqrt(len(x))
    return float(x.mean() - h), float(x.mean() + h)


def summarize(df: pd.DataFrame, by: list[str], metric: str) -> pd.DataFrame:
    rows = []
    for key, g in df.groupby(by, sort=False):
        v = g[metric].to_numpy(dtype=float)
        lo, hi = ci95(v)
        rows.append({**dict(zip(by, key if isinstance(key, tuple) else (key,))), "n": len(v),
                     "mean": float(np.mean(v)), "sd": float(np.std(v, ddof=1)) if len(v) > 1 else 0.0,
                     "ci95_lo": lo, "ci95_hi": hi})
    return pd.DataFrame(rows)


def paired_comparison(df: pd.DataFrame, group: list[str], arm_col: str, baseline_arm: str,
                      metric: str, pair_col: str = "seed") -> pd.DataFrame:
    """Paired (same seed) differences of every arm against ``baseline_arm``.

    Reports mean difference, its 95 % CI, mean % change, paired t-test and
    Wilcoxon signed-rank p-values, and how often the arm beat the baseline.
    """
    rows = []
    for key, g in df.groupby(group, sort=False):
        key = key if isinstance(key, tuple) else (key,)
        base = g[g[arm_col] == baseline_arm].set_index(pair_col)[metric]
        for arm, ga in g.groupby(arm_col, sort=False):
            if arm == baseline_arm:
                continue
            a = ga.set_index(pair_col)[metric]
            common = base.index.intersection(a.index)
            if len(common) == 0:
                continue
            b_v, a_v = base.loc[common].to_numpy(float), a.loc[common].to_numpy(float)
            d = a_v - b_v
            lo, hi = ci95(d)
            pct = 100.0 * d / np.where(b_v != 0, np.abs(b_v), np.nan)
            t_p = stats.ttest_rel(a_v, b_v).pvalue if len(d) > 1 and np.std(d) > 0 else float("nan")
            try:
                w_p = stats.wilcoxon(d).pvalue if len(d) > 1 and np.any(d != 0) else float("nan")
            except ValueError:
                w_p = float("nan")
            rows.append({**dict(zip(group, key)), "arm": arm, "baseline": baseline_arm, "n_pairs": len(d),
                         "baseline_mean": float(b_v.mean()), "arm_mean": float(a_v.mean()),
                         "mean_diff": float(d.mean()), "diff_ci95_lo": lo, "diff_ci95_hi": hi,
                         "mean_pct_change": float(np.nanmean(pct)), "t_test_p": float(t_p),
                         "wilcoxon_p": float(w_p), "wins": int((d < 0).sum()), "losses": int((d > 0).sum())})
    return pd.DataFrame(rows)


def results_frame(results) -> pd.DataFrame:
    """Flatten RunResults into a DataFrame of scenario fields + metrics."""
    rows = []
    for r in results:
        sc = r.scenario
        row = {"run_id": r.run_id, "status": r.status, "name": sc.name, "seed": sc.seed,
               "vehicles_per_hour": sc.vehicles_per_hour, "demand_level": sc.demand_level,
               "signal_plan": sc.signal_plan,
               "incident_edge": ",".join(sc.incident.edges) if sc.incident else None,
               "response": sc.response.name if sc.incident else None,
               "compliance": sc.response.compliance if sc.incident else None,
               "period": sc.response.period if sc.incident else None,
               "min_gain": sc.response.min_gain if sc.incident else None}
        row.update(r.metrics)
        rows.append(row)
    return pd.DataFrame(rows)
