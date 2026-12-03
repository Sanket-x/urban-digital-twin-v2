"""Local route-fit problem with actual held-out labels kept outside fitting and scaling."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, vstack

from src.experiments.entropy_routes import fit_entropy_routes


class LocalRouteProblem:
    def __init__(self, root: Path, updated_prior: Path):
        m = root / "experiments/madrid/milestones/m1_2026-11-03"
        sets = json.loads((m / "targets/sets.json").read_text())
        self.calib, self.held = sorted(sets["calibration"]), sorted(sets["validation"])
        targets = pd.read_csv(m / "targets/targets.csv")
        self.observed = targets[targets.k.between(4, 7)].groupby("edge")["count"].sum()
        self.cy = self.observed.reindex(self.calib).to_numpy(float)
        sensor = root / "reports/madrid_core/wide_sensor_fit"
        self.cv = pd.read_csv(sensor / "crossvalidated_counts.csv").set_index("edge").reindex(self.calib)
        self.estimates = pd.read_csv(sensor / "estimates.csv").set_index("edge").estimated_vph
        if self.cv.isna().any().any():
            raise ValueError("Every calibration road needs a matched out-of-fold pseudo-count")
        temp = pd.read_csv(root / "experiments/madrid/edm/aforos_np_core.csv").dropna(subset=["edge", "h08"])
        temp = temp[temp.h08 >= 0].sort_values("year").groupby("edge").tail(1).copy()
        self.new = temp[~temp.edge.isin(self.calib + self.held)].copy()
        self.overlap = temp[temp.edge.isin(self.calib)].copy()
        old = {}
        for r in ET.parse(m / "demand/edm2018_prior_pool.rou.xml").getroot().iter("route"):
            old[r.get("edges")] = old.get(r.get("edges"), 0) + float(r.get("probability", 1)) / 2
        new = {}
        for r in ET.parse(updated_prior).getroot().iter("route"):
            new[r.get("edges")] = new.get(r.get("edges"), 0) + float(r.get("probability", 1)) / 2
        if set(new) != set(old):
            raise ValueError("Regional update must preserve the complete original local route support")
        extra = {}
        for v in ET.parse(root / "experiments/madrid/v6/base_wa/pool.rou.xml").getroot().iter("vehicle"):
            path = v.find("route").get("edges")
            if path not in old:
                extra[path] = extra.get(path, 0) + 1
        factor = sum(old.values()) * .3 / .7 / max(sum(extra.values()), 1)
        for path, amount in extra.items():
            old[path] = new[path] = amount * factor
        self.paths = list(old)
        self.old_q = np.array([old[p] for p in self.paths], float)
        self.new_q = np.array([new[p] for p in self.paths], float)
        self.edges = self.calib + self.held + sorted(set(self.new.edge))
        self.ei = {e: i for i, e in enumerate(self.edges)}
        rr, cc = [], []
        for j, path in enumerate(self.paths):
            for edge in path.split():
                if edge in self.ei:
                    rr.append(self.ei[edge])
                    cc.append(j)
        self.matrix = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(self.edges), len(self.paths)))

    def fit(self, train: np.ndarray, pseudo_idx: np.ndarray, pseudo_y: np.ndarray,
            regional_share: float, pseudo_weight: float) -> tuple[np.ndarray, dict]:
        if not 0 <= regional_share <= 1 or pseudo_weight <= 0:
            raise ValueError("Need a valid prior mixture and positive pseudo-count weight")
        q = (1 - regional_share) * self.old_q + regional_share * self.new_q
        a, y = self.matrix[train], self.cy[train]
        variance = np.maximum(y, 25)
        pq = a @ q
        scale = np.sum(pq * y / variance) / max(np.sum(pq ** 2 / variance), 1e-9)
        q0 = np.maximum(q * scale, 1e-6)
        permitted = {self.calib[i] for i in train}
        ratios = self.overlap[self.overlap.edge.isin(permitted)].copy()
        ratios["ratio"] = ratios.edge.map(self.observed) / ratios.h08.clip(lower=25)
        by_year = ratios.groupby("year").ratio.median()
        fallback = float(ratios.ratio.median()) if len(ratios) else 1.
        ty = self.new.h08.to_numpy() * self.new.year.map(by_year).fillna(fallback).to_numpy()
        ti = np.array([self.ei[e] for e in self.new.edge])
        combined = vstack([a, self.matrix[ti], self.matrix[pseudo_idx]], format="csr")
        combined_y = np.r_[y, ty, pseudo_y]
        combined_var = np.r_[variance, np.maximum((.5 * ty) ** 2, np.maximum(ty, 25)),
                             np.maximum((.5 * pseudo_y) ** 2, np.maximum(pseudo_y, 25)) / pseudo_weight]
        return fit_entropy_routes(combined, combined_y, combined_var, q0, .03)
