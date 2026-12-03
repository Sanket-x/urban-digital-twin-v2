import pytest

from src.config import ConfigError, load_config, validate_bbox


def test_default_config_loads():
    cfg = load_config()
    assert cfg.study_area.lefthand is True
    assert cfg.demand.levels["low"] < cfg.demand.levels["medium"] < cfg.demand.levels["peak"]
    assert set(cfg.demand.profiles) == set(cfg.demand.levels)
    assert not set(cfg.seeds["train"]) & set(cfg.seeds["test"])
    assert cfg.signals.min_green > 0


@pytest.mark.parametrize("bbox", [[1, 2, 3], [77.5, 28.5, 77.4, 28.6], [0, 0, 1, 1], ["a", 0, 1, 1]])
def test_invalid_bbox_rejected(bbox):
    with pytest.raises(ConfigError):
        validate_bbox(bbox)


def test_overrides_are_merged_and_validated():
    cfg = load_config(overrides={"simulation": {"max_duration": 4000}})
    assert cfg.simulation.max_duration == 4000
    assert cfg.simulation.demand_duration == 3600          # untouched keys survive the merge
    with pytest.raises(ConfigError):
        load_config(overrides={"simulation": {"max_duration": 100}})


def test_signal_join_can_be_disabled():
    from src.data.network import tls_join_args

    cfg = load_config(overrides={"study_area": {"tls_join_dist": 0, "junctions_minimal_shape": True}})
    assert cfg.study_area.tls_join_dist == 0 and cfg.study_area.junctions_minimal_shape
    assert tls_join_args(0) == [] and tls_join_args(20) == ["--tls.join", "--tls.join-dist", "20"]
    with pytest.raises(ConfigError):
        load_config(overrides={"study_area": {"tls_join_dist": -1}})


def test_overlapping_seeds_rejected():
    with pytest.raises(ConfigError, match="overlap"):
        load_config(overrides={"seeds": {"train": [1, 11], "test": [11, 12]}})


def test_bad_demand_rejected():
    with pytest.raises(ConfigError):
        load_config(overrides={"demand": {"levels": {"low": -5}}})
    with pytest.raises(ConfigError):
        load_config(overrides={"demand": {"profiles": {"low": "sinusoidal"}}})


def test_missing_file():
    with pytest.raises(ConfigError):
        load_config("does/not/exist.yaml")


def test_models_and_tables_are_kept_per_city():
    from pathlib import Path

    gn = load_config()
    md = load_config(Path(__file__).resolve().parents[1] / "config" / "madrid.yaml")
    assert gn.models_dir_for() == gn.paths.models_dir
    assert gn.models_dir_for("madrid_core") == md.models_dir_for() != gn.models_dir_for()
    assert gn.tables_dir_for("madrid_core") == md.tables_dir_for() != gn.tables_dir_for()
    assert md.raw["ml_levels_vph"][-1] > max(gn.demand.levels.values())
    assert gn.demand_label() == "synthetic demand"
    if (md.network_dir("madrid_core") / "observed_demand.json").exists():
        assert "real detector counts" in md.demand_label()


def test_incident_sites_per_network():
    from src.experiments.common import SITES_FILE, load_sites

    assert load_sites() == load_sites(network_id="greater_noida")      # no own file: the default sites
    if SITES_FILE.with_name("incident_sites_madrid_core.yaml").exists():
        assert load_sites(network_id="madrid_core") != load_sites()


def test_static_paths_per_city():
    from src.export_static import static_path

    assert static_path("/api/runs?network_id=madrid_core&limit=50") == "static-api/runs__network_id_madrid_core.json"
    assert static_path("/api/runs") == "static-api/runs.json"
    assert static_path("/api/config?network_id=madrid_core") == "static-api/config__network_id_madrid_core.json"
    assert static_path("/api/runs/x/trajectories?t0=0&t1=60") == "static-api/runs/x/trajectories_0_60.bin"
    assert static_path("/api/ml/forecast?run_id=a-1&t=300&horizon=5") == "static-api/ml/forecast__run_id_a_1_t_300_horizon_5.json"


def test_static_windows_match_the_replay():
    """The export writes exactly the trajectory windows the replay asks for."""
    import re

    from src.config import PROJECT_ROOT
    from src.export_static import CHUNK_S, LONG_RUN_S

    ts = (PROJECT_ROOT / "frontend" / "src" / "lib" / "useReplay.ts").read_text(encoding="utf-8")
    assert re.search(r"LONG_RUN_S = 3 \* 3600", ts) and LONG_RUN_S == 3 * 3600
    assert re.search(rf"CHUNK_S = {CHUNK_S};", ts)
    assert "w0 + CHUNK_S + 600" in ts and "* CHUNK_S - 300" in ts
