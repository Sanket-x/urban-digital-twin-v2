"""Run many scenarios in parallel worker processes.

libsumo supports one simulation per process, so each worker process runs its
scenarios sequentially. Results are registered in SQLite by the parent
process only (avoids concurrent writers).
"""
from __future__ import annotations

import logging
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Iterable

from src.config import load_config
from src.simulation.runner import RunResult, run_scenario
from src.simulation.scenario import Scenario
from src.storage.registry import Registry

log = logging.getLogger(__name__)

_PREDICTOR = None


def default_workers() -> int:
    return max(1, min((os.cpu_count() or 2) - 2, 8))


def _init_worker(predictor_path: str | None) -> None:
    global _PREDICTOR
    logging.basicConfig(level=logging.WARNING)
    if predictor_path:
        from src.models.congestion import CongestionPredictor

        _PREDICTOR = CongestionPredictor.load(Path(predictor_path))


def _work(args) -> RunResult:
    config_path, overrides, sc_dict, force = args
    cfg = load_config(config_path, overrides)
    sc = Scenario.from_dict(sc_dict)
    return run_scenario(cfg, sc, force=force, predictor=_PREDICTOR)


def run_many(scenarios: Iterable[Scenario], cfg=None, config_path: str | None = None,
             overrides: dict | None = None,
             workers: int | None = None, force: bool = False, predictor_path: Path | None = None,
             experiment: str | None = None, role_fn: Callable[[Scenario], str] | None = None,
             source: str = "experiment", on_done: Callable[[int, int, RunResult], None] | None = None
             ) -> list[RunResult]:
    """Run scenarios (cached ones return immediately) and register results."""
    scenarios = list(scenarios)
    if cfg is not None:
        config_path, overrides = cfg.source, cfg.overrides
    else:
        cfg = load_config(config_path, overrides)
    reg = Registry(cfg.paths.registry_db)
    workers = workers or default_workers()
    results: list[RunResult | None] = [None] * len(scenarios)
    tasks = [(config_path, overrides, sc.to_dict(), force) for sc in scenarios]
    done = 0
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                             initargs=(str(predictor_path) if predictor_path else None,)) as ex:
        futs = {ex.submit(_work, t): i for i, t in enumerate(tasks)}
        for fut in as_completed(futs):
            i = futs[fut]
            try:
                res = fut.result()
            except Exception as exc:  # worker crashed (e.g. SUMO abort)
                log.error("Scenario %s crashed: %s", scenarios[i].name, exc)
                raise
            results[i] = res
            reg.record_run(res, source=source, experiment=experiment,
                           role=role_fn(scenarios[i]) if role_fn else "")
            done += 1
            if on_done:
                on_done(done, len(scenarios), res)
    return [r for r in results if r is not None]
