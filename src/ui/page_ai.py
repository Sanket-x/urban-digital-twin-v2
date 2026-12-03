"""AI & optimisation: congestion forecasting, signal optimisation, incident response."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.features.build import HORIZON
from src.ui.common import (get_config, get_registry, launch_cli, load_geometry, provenance_note, read_parquet,
                           run_label)
from src.visualization.maps import interval_values, network_figure


@st.cache_resource(show_spinner="Loading congestion model ...")
def _predictor(path: str, mtime: float):
    from src.models.congestion import CongestionPredictor

    return CongestionPredictor.load(Path(path))


def _table(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path) if path.exists() else None


def forecasting_tab(cfg) -> None:
    mdir = cfg.paths.models_dir
    rep_p = mdir / "training_report.json"
    st.markdown(f"""
**Task.** For every road segment that currently carries traffic, predict its *mean relative speed*
(vehicle-weighted mean speed ÷ speed limit) **over the next {HORIZON} minutes** from information available now:
recent speeds and densities on the segment and its neighbours, network-wide load, known closures, and
static road attributes. Edges without traffic in that window count as free flow (1.0).

**Data and split.** Training data are SUMO runs with synthetic demand. Train, validation and test sets are
different simulation runs (different random seeds), and the test runs use closure locations that never appear
in training. Rows are never split at random, which would leak information between nearly identical
consecutive intervals.

**Baselines.** *Persistence* (the next 5 minutes look like the last 5) and a *historical average* per
segment and 10-minute time bin.
Candidate models: ridge regression, random forest and histogram gradient boosting. The model is selected on
validation MAE, and the test set is used once.
""")
    if not rep_p.exists():
        st.info("No model trained yet. Run `python cli.py experiment ml` (about 5 minutes).")
        return
    rep = json.loads(rep_p.read_text(encoding="utf-8"))
    best = rep["best_model"]
    rows = []
    for split in ("validation", "test"):
        for model, m in rep[split].items():
            rows.append({"split": split, "model": model + (" ✅ selected" if model == best else ""),
                         "MAE": m["mae"], "RMSE": m["rmse"], "R²": m["r2"], "macro-F1 (3 classes)": m["macro_f1"],
                         "MAE where speed changes ≥0.1": m["mae_changing"], "MAE ≤2 hops from closure": m["mae_near_incident"]})
    st.dataframe(pd.DataFrame(rows).round(4), hide_index=True)
    iv = rep["interval"]
    c = st.columns(4)
    c[0].metric("Selected model", best)
    c[1].metric("Test rows", f"{rep['data']['test_rows']:,}")
    c[2].metric("80 % interval coverage (test)", f"{iv['coverage']:.1%}")
    c[3].metric("Mean interval width", f"{iv['mean_width']:.3f}")
    st.caption("Uncertainty: the 80% prediction interval comes from 10% and 90% quantile gradient-boosting models. "
               "Coverage near 80% means the intervals are calibrated *on simulated data*.")
    imp = pd.DataFrame(rep["importance"]).head(12)
    fig = go.Figure(go.Bar(x=imp["importance"][::-1], y=imp["feature"][::-1], orientation="h",
                           error_x=dict(type="data", array=imp["std"][::-1])))
    fig.update_layout(title="Permutation importance (increase in test MAE)", height=380,
                      margin=dict(l=10, r=10, t=40, b=10))
    st.plotly_chart(fig, key="imp")

    st.subheader("Try the forecaster on a stored run")
    nid = cfg.study_area.id
    runs = get_registry().runs(nid, status="ok")
    runs = runs[runs["source"] != "optimizer"]
    if runs.empty:
        return
    test_runs = runs[runs["name"].str.startswith("E1 ml-test", na=False)]
    st.caption("Default selection: a held-out E1 test run (never used for training or model selection).")
    runs = pd.concat([test_runs, runs[~runs["run_id"].isin(test_runs["run_id"])]])
    labels = {r["run_id"]: run_label(r) for r in runs.to_dict("records")}
    rid = st.selectbox("Run", list(runs["run_id"]), format_func=lambda r: labels[r], key="fc_run")
    out = Path(runs.set_index("run_id").at[rid, "output_dir"])
    es = read_parquet(str(out / "edge_states.parquet"))
    times = sorted(es["t"].unique())
    valid_t = [t for t in times[4:] if t + HORIZON * 60 in set(times)]
    if not valid_t:
        st.info("Run too short for a 5-minute forecast.")
        return
    t = st.select_slider("Forecast issued at", valid_t, value=valid_t[len(valid_t) // 2],
                         format_func=lambda x: f"{int(x) // 60} min")
    model_path = mdir / "congestion_model.joblib"
    pred = _predictor(str(model_path), model_path.stat().st_mtime).predict_frame(es[es["t"] <= t])
    geo = load_geometry(str(cfg.network_dir(nid) / "network.net.xml"))
    now = interval_values(es, t, "rel_speed", geo)
    win = es[(es["t"] > t) & (es["t"] <= t + HORIZON * 60)].merge(geo[["edge", "speed_limit"]], on="edge")
    win = win[win["mean_veh"] > 0]
    future = ((win["mean_speed"] * win["mean_veh"]).groupby(win["edge"]).sum()
              / win.groupby("edge")["mean_veh"].sum() / win.groupby("edge")["speed_limit"].first()).clip(0, 1.5)
    fc = pred.set_index("edge")["pred_rel_speed"].reindex(now.index)
    c1, c2, c3 = st.columns(3)
    c1.plotly_chart(network_figure(geo, now, show_tls=False, height=380, title=f"Simulated state at {int(t)//60} min"), key="fc1")
    c2.plotly_chart(network_figure(geo, fc, show_tls=False, height=380, title=f"ML forecast, mean of next {HORIZON} min"), key="fc2")
    c3.plotly_chart(network_figure(geo, future, show_tls=False, height=380, title=f"Simulated mean, {int(t)//60}–{int(t)//60 + HORIZON} min"), key="fc3")
    cmp = pred.set_index("edge").join(future.rename("actual")).fillna({"actual": 1.0})
    if len(cmp):
        mae_m = float(np.mean(np.abs(cmp["pred_rel_speed"] - cmp["actual"])))
        mae_p = float(np.mean(np.abs(cmp["rel_speed_roll5"] - cmp["actual"])))
        st.markdown(f"On this snapshot ({len(cmp)} occupied edges): model MAE **{mae_m:.3f}**, "
                    f"persistence MAE **{mae_p:.3f}**. Edges with no traffic in the window count as free flow (1.0).")
    st.caption("Left and right: simulated measurements. Middle: model prediction. If this run was part of the "
               "training data, this view is not an independent test; the independent test is in the table above.")


def signals_tab(cfg) -> None:
    tables = cfg.paths.reports_dir / "tables"
    st.markdown("""
**Decision variables:** one common cycle length *C* (40 to 150 s, so the signals can be coordinated), one offset
per signal, and one split weight per green phase.
**Constraints (guaranteed by the decoder):** every green is at least the configured minimum (7 s), yellow and
all-red phases keep their default durations, phases sum to *C*, and 0 ≤ offset < *C*.
**Objective (minimised):** *J* = total delay (veh·h, including unfinished vehicles) + 300 s × teleports,
averaged over the **training seeds** at peak demand.
**Algorithm:** Cross-Entropy Method. Sample candidate plans from a Gaussian, simulate each one in SUMO, refit
the Gaussian to the best 25%, and repeat. The search starts from the default plan.
**Baselines:** the netconvert default fixed-time plan, Webster's method (SUMO `tlsCycleAdaptation`), and SUMO
actuated control. Evaluation uses 10 held-out seeds.
""")
    hist = _table(tables / "E2_cem_history_peak.csv")
    if hist is not None:
        fig = go.Figure()
        for col, name in (("best_so_far", "best so far"), ("iter_mean", "population mean"),
                          ("mean_candidate", "distribution mean")):
            fig.add_trace(go.Scatter(x=hist["iteration"], y=hist[col], mode="lines+markers", name=name))
        fig.update_layout(title="CEM convergence on training seeds (J, veh·h)", height=330,
                          xaxis_title="iteration", margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, key="cem")
    meta_p = cfg.network_dir(cfg.study_area.id) / "signal_plans" / "cem_peak.json"
    if meta_p.exists():
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        st.markdown(f"**Recommendation (optimiser output):** plan `cem_peak` with a common cycle of **{meta['cycle']} s**, "
                    f"found with {meta['evaluations']} simulation runs ({meta['dimension']} decision variables). "
                    f"Training objective: {meta['objective_train_mean']:.1f} veh·h.")
    paired = _table(tables / "E2_signal_paired.csv")
    if paired is not None:
        st.markdown("**Held-out evaluation:** paired differences in *J* against each reference plan, same seeds. "
                    "Negative values mean less delay.")
        st.dataframe(paired[["demand_level", "baseline", "arm", "n_pairs", "baseline_mean", "arm_mean", "mean_diff",
                             "diff_ci95_lo", "diff_ci95_hi", "mean_pct_change", "t_test_p", "wins", "losses"]].round(3),
                     hide_index=True)
    else:
        st.info("Run `python cli.py experiment signals` to produce the evaluation.")
    with st.expander("Run a quick optimisation now (small budget, about 2 to 5 min)"):
        st.markdown("Runs the CEM with population 8, 3 iterations and 1 training seed at peak demand, and saves the "
                    "plan as `cem_quick` so you can select it in the Scenario lab. The budget is far too small "
                    "for a reliable result; use it to demonstrate the method.")
        if st.button("Start quick optimisation"):
            with st.spinner("Optimising (each candidate is a full SUMO run) ..."):
                code, out = launch_cli(["optimize-signals", "--population", "8", "--iterations", "3",
                                        "--seeds", "1", "--name", "cem_quick"])
            (st.success if code == 0 else st.error)("Finished" if code == 0 else "Failed")
            st.code(out)


def incidents_tab(cfg) -> None:
    tables = cfg.paths.reports_dir / "tables"
    st.markdown("""
**Question:** after a road closure, which response reduces network delay compared with doing nothing?

| strategy | type | description |
|---|---|---|
| `none` | baseline | drivers learn about the closure only when they reach it, then take the free-flow detour |
| `broadcast` | rule-based | when the closure starts, every affected vehicle (and every later departure) is rerouted on free-flow times |
| `dynamic` | proposed and optimised | a compliant share of vehicles is rerouted every *period* s on measured, smoothed travel times, and only switches if the expected gain ≥ *min_gain* |
| `predictive` | proposed + ML | as `dynamic`, but edge costs are the ML forecasts for 5 minutes ahead |
| `site_tuned` | contingency plan | for each closure site and demand level, the best option on the training seeds (including "do nothing") is pre-selected and then applied |

The `dynamic` parameters (compliance, period, min_gain) are chosen by **grid search on training seeds**. The
objective is the mean ratio *J / J(none)* over 3 closure sites × 2 demand levels × 3 seeds. One setting is used
for every site, because an operator cannot tune per incident in advance.
""")
    grid = _table(tables / "E3_tuning_grid.csv")
    if grid is not None:
        st.markdown("**Grid search (training seeds)**: the lowest ratio is selected.")
        st.dataframe(grid.round(3), hide_index=True, height=260)
    plans = _table(tables / "E3_site_plans.csv")
    if plans is not None:
        st.markdown("**Site-specific contingency plans** (recommendation selected on training seeds)")
        st.dataframe(plans, hide_index=True)
    impact = _table(tables / "E3_incident_impact.csv")
    if impact is not None:
        st.markdown("**Extra delay caused by each closure** (`none` vs. no incident, held-out seeds, veh·h)")
        st.dataframe(impact.round(2), hide_index=True)
    paired = _table(tables / "E3_incident_paired.csv")
    if paired is not None:
        st.markdown("**Held-out evaluation** (10 test seeds, paired): difference in *J* vs `none`. "
                    "Negative values are better.")
        st.dataframe(paired[["site", "demand_level", "arm", "baseline_mean", "arm_mean", "mean_diff", "diff_ci95_lo",
                             "diff_ci95_hi", "mean_pct_change", "t_test_p", "wins", "losses"]].round(3), hide_index=True)
    else:
        st.info("Run `python cli.py experiment incidents` to produce the evaluation.")


def render() -> None:
    cfg = get_config()
    st.title("AI & optimisation")
    st.caption("Three kinds of output appear here, each labelled: **simulated measurements** (SUMO outputs), "
               "**predictions** (ML model estimates of future simulated states), and **recommendations** "
               "(optimiser outputs, always checked on held-out seeds).")
    t1, t2, t3 = st.tabs(["Congestion forecasting (ML)", "Signal-timing optimisation", "Incident response"])
    with t1:
        forecasting_tab(cfg)
    with t2:
        signals_tab(cfg)
    with t3:
        incidents_tab(cfg)
    provenance_note()
