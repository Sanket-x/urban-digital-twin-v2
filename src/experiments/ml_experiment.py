"""E1 - Short-term congestion forecasting (ML).

Data generation: one SUMO run per seed with randomised (but seeded) demand
level, profile, optional closure and incident response. Splits are by run:

* train      seeds ``ml_train``      closures drawn from the TRAIN edge pool
* validation seeds ``ml_validation`` closures drawn from the TRAIN edge pool
* test       seeds ``ml_test``       closures drawn from the HELD-OUT edge pool

The held-out pool contains the three experiment incident sites, so the model
is never trained on the closure locations used in E3.
"""
from __future__ import annotations

import json
import logging
import zlib

import numpy as np
import pandas as pd
import sumolib

from src.config import AppConfig
from src.data.network import NET_FILE
from src.experiments.common import load_sites
from src.features.build import static_network, supervised_rows
from src.models.congestion import save_training_outputs, train_and_evaluate
from src.simulation.parallel import run_many
from src.simulation.scenario import Incident, Response, Scenario

log = logging.getLogger(__name__)
LEVELS_VPH = [1000, 1500, 2000, 2500, 3000]


def closure_pools(net, held_out: set[str]) -> tuple[list[str], list[str]]:
    """Deterministically split eligible closure edges into train / held-out pools."""
    from src.data.network import network_graph
    import networkx as nx

    g = network_graph(net)
    core = max(nx.strongly_connected_components(g), key=len)
    roundabout = {e for r in net.getRoundabouts() for e in r.getEdges()}
    eligible = sorted(e.getID() for e in net.getEdges()
                      if e.getFunction() == "" and e.getID() in core and e.getLength() >= 60
                      and e.getID() not in roundabout and not e.getType().startswith("highway.motorway"))
    test_pool = [e for e in eligible if e in held_out or zlib.crc32(e.encode()) % 10 < 3]
    train_pool = [e for e in eligible if e not in test_pool]
    return train_pool, test_pool


def ml_scenarios(cfg: AppConfig, split: str, pool: list[str]) -> list[Scenario]:
    levels = cfg.raw.get("ml_levels_vph") or LEVELS_VPH     # other cities set their own (config)
    out = []
    for seed in cfg.seeds[f"ml_{split}"]:
        rng = np.random.default_rng(seed)
        vph = int(rng.choice(levels))
        profile = str(rng.choice(["uniform", "peaked"]))
        incident, response = None, Response()
        if rng.random() < 0.6:
            start = int(rng.integers(5, 26)) * 60
            dur = int(rng.choice([600, 1200, 1800]))
            incident = Incident(edges=(str(rng.choice(pool)),), start=start, end=start + dur)
            response = Response(str(rng.choice(["none", "broadcast"])))
        out.append(Scenario(name=f"E1 ml-{split} s{seed}", network_id=cfg.study_area.id, vehicles_per_hour=vph,
                            seed=seed, demand_profile=profile, demand_duration=cfg.simulation.demand_duration,
                            max_duration=cfg.simulation.max_duration, incident=incident, response=response))
    return out


def build_dataset(cfg: AppConfig, workers: int | None = None) -> pd.DataFrame:
    net = sumolib.net.readNet(str(cfg.network_dir(cfg.study_area.id) / NET_FILE), withInternal=False)
    held_out = {str(s["edge"]) for s in load_sites(network_id=cfg.study_area.id)}
    train_pool, test_pool = closure_pools(net, held_out)
    static = static_network(net)
    frames = []
    for split, pool in (("train", train_pool), ("validation", train_pool), ("test", test_pool)):
        results = run_many(ml_scenarios(cfg, split, pool), cfg=cfg, workers=workers, experiment="E1-ml-dataset",
                           role_fn=lambda sc, s=split: s)
        for r in results:
            if r.status != "ok":
                log.warning("ML run %s failed: %s", r.run_id, r.error)
                continue
            rows = supervised_rows(pd.read_parquet(r.output_dir / "edge_states.parquet"), static)
            rows["run_id"], rows["split"], rows["seed"] = r.run_id, split, r.scenario.seed
            rows["vehicles_per_hour"] = r.scenario.vehicles_per_hour
            frames.append(rows)
    df = pd.concat(frames, ignore_index=True)
    meta = {"train_pool_size": len(train_pool), "test_pool_size": len(test_pool),
            "held_out_sites": sorted(held_out)}
    out = cfg.paths.models_dir
    out.mkdir(parents=True, exist_ok=True)
    (out / "dataset_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return df


def run(cfg: AppConfig, workers: int | None = None) -> dict:
    df = build_dataset(cfg, workers)
    train, val, test = (df[df["split"] == s] for s in ("train", "validation", "test"))
    assert set(train["run_id"]).isdisjoint(test["run_id"]) and set(train["run_id"]).isdisjoint(val["run_id"])
    models, report, preds = train_and_evaluate(train, val, test)
    path = save_training_outputs(models, report, preds, cfg.paths.models_dir,
                                 cfg.network_dir(cfg.study_area.id) / NET_FILE,
                                 trained_on=f"SUMO simulations with {cfg.demand_label()}")
    tables = cfg.paths.reports_dir / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    rows = []
    for split_name, block in (("validation", report.validation), ("test", report.test)):
        for model, m in block.items():
            rows.append({"split": split_name, "model": model, **{k: v for k, v in m.items() if k != "confusion"}})
    pd.DataFrame(rows).to_csv(tables / "E1_ml_metrics.csv", index=False)
    log.info("E1 outputs: %s, %s", cfg.paths.models_dir, tables)
    pd.DataFrame(report.importance).to_csv(tables / "E1_ml_feature_importance.csv", index=False)
    return {"model_path": path, "report": report}
