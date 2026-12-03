"""Shared pytest fixtures.

Simulation tests use a small synthetic grid network (SUMO netgenerate) built
into a temporary directory, so the suite is fast, offline and never touches
the real experiment registry.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config  # noqa: E402
from src.simulation.sumo_env import sumo_available  # noqa: E402

requires_sumo = pytest.mark.skipif(not sumo_available(), reason="SUMO not installed")


def make_cfg(base: Path):
    return load_config(overrides={"paths": {
        "networks_dir": str(base / "networks"), "experiments_dir": str(base / "experiments"),
        "registry_db": str(base / "experiments" / "registry.sqlite"), "models_dir": str(base / "models"),
        "reports_dir": str(base / "reports"), "synthetic_dir": str(base / "synthetic")}})


@pytest.fixture(scope="session")
def grid_cfg(tmp_path_factory):
    """Config pointing to a temp dir that contains a built 4x4 grid network."""
    if not sumo_available():
        pytest.skip("SUMO not installed")
    from src.data.network import build_grid_network

    base = tmp_path_factory.mktemp("udt")
    cfg = make_cfg(base)
    build_grid_network(cfg, "grid_demo", size=4, length=200.0)
    return cfg


@pytest.fixture
def tmp_cfg(tmp_path):
    return make_cfg(tmp_path)


def grid_scenario(**kw):
    from src.simulation.scenario import Scenario

    base = dict(name="test", network_id="grid_demo", vehicles_per_hour=600, seed=1, demand_duration=600,
                max_duration=1200)
    base.update(kw)
    return Scenario(**base)
