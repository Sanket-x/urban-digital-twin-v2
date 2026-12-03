"""Feature construction (incl. leakage checks), model training, persistence."""
import numpy as np
import pandas as pd
import pytest

from src.features.build import FEATURES, congestion_class
from tests.conftest import grid_scenario, requires_sumo


def test_congestion_classes():
    assert list(congestion_class([1.0, 0.7, 0.69, 0.4, 0.39, 0.0])) == [0, 0, 1, 1, 2, 2]


@pytest.fixture(scope="module")
def grid_dataset(grid_cfg):
    import sumolib

    from src.features.build import static_network, supervised_rows
    from src.simulation.runner import run_scenario

    static = static_network(sumolib.net.readNet(str(grid_cfg.network_dir("grid_demo") / "network.net.xml")))
    frames, states = [], {}
    for seed in (11, 12, 13):
        r = run_scenario(grid_cfg, grid_scenario(seed=seed, vehicles_per_hour=1500, demand_duration=900,
                                                 max_duration=1500))
        assert r.status == "ok"
        es = pd.read_parquet(r.output_dir / "edge_states.parquet")
        states[seed] = es
        rows = supervised_rows(es, static)
        rows["run_id"], rows["seed"] = r.run_id, seed
        frames.append(rows)
    return static, pd.concat(frames, ignore_index=True), states


@requires_sumo
def test_features_complete_and_bounded(grid_dataset):
    _, df, _ = grid_dataset
    assert len(df) > 100
    assert not df[FEATURES].isna().any().any()
    assert df["target"].between(0, 1.5).all()
    assert df["occupied"].all()


@requires_sumo
def test_no_future_leakage(grid_dataset):
    """Changing data after time t must not change the features computed at t."""
    from src.features.build import feature_matrix, pivot_states

    static, _, states = grid_dataset
    es = states[11]
    A = pivot_states(es, static)
    ti = len(A["t"]) // 2
    X1 = feature_matrix(A, static, [ti])
    future = es["t"] > A["t"][ti]
    es2 = es.copy()
    es2.loc[future, "mean_veh"] = 99.0
    es2.loc[future, "mean_speed"] = 0.1
    X2 = feature_matrix(pivot_states(es2, static), static, [ti])
    pd.testing.assert_frame_equal(X1[FEATURES], X2[FEATURES])


@requires_sumo
def test_training_and_persistence(grid_dataset, grid_cfg, tmp_path):
    from src.models.congestion import CongestionPredictor, save_training_outputs, train_and_evaluate

    static, df, states = grid_dataset
    train, val, test = df[df["seed"] == 11], df[df["seed"] == 12], df[df["seed"] == 13]
    models, report, preds = train_and_evaluate(train, val, test, max_rf_rows=5000)
    assert report.best_model in ("ridge", "random_forest", "hist_gbm")
    assert set(report.test) == {"persistence", "historical", "ridge", "random_forest", "hist_gbm"}
    # the persistence baseline really is "the next 5 minutes look like the last 5"
    assert np.allclose(preds["pred_persistence"], test["rel_speed_roll5"])
    assert 0.0 <= report.interval["coverage"] <= 1.0
    net_path = grid_cfg.network_dir("grid_demo") / "network.net.xml"
    path = save_training_outputs(models, report, preds, tmp_path / "model", net_path)
    loaded = CongestionPredictor.load(path)
    assert loaded.model_name == report.best_model and loaded.version
    # online prediction from the latest intervals of a run (as used by predictive rerouting)
    pred = loaded.predict_frame(states[13])
    assert len(pred) > 0 and pred["pred_rel_speed"].between(0.02, 1.5).all()


def test_historical_average_fallbacks():
    from src.models.congestion import HistoricalAverage

    tr = pd.DataFrame({"edge": ["a", "a", "b"], "t": [60, 120, 60], "target": [0.5, 0.7, 0.9]})
    h = HistoricalAverage().fit(tr)
    te = pd.DataFrame({"edge": ["a", "b", "c"], "t": [60, 5000, 60]})
    assert np.allclose(h.predict(te), [0.6, 0.9, 0.7])      # cell mean, edge mean, global mean
