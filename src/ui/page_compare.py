"""Scenario comparison: baseline vs. one or more completed runs."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from src.metrics.extract import METRIC_INFO, compare_metrics
from src.simulation.scenario import Scenario
from src.ui.common import KEY_METRICS, available_networks, get_config, get_registry, provenance_note, run_label
from src.visualization.charts import metric_bars, timeseries_figure, travel_time_figure


def comparability_warnings(base: Scenario, other: Scenario) -> list[str]:
    w = []
    if base.network_id != other.network_id:
        w.append("different road networks")
    if (base.vehicles_per_hour, base.demand_profile) != (other.vehicles_per_hour, other.demand_profile):
        w.append(f"different demand ({base.vehicles_per_hour} vs {other.vehicles_per_hour} veh/h, "
                 f"{base.demand_profile} vs {other.demand_profile})")
    if base.seed != other.seed:
        w.append(f"different random seeds ({base.seed} vs {other.seed}): differences include random variation")
    if (base.demand_duration, base.max_duration) != (other.demand_duration, other.max_duration):
        w.append("different simulation horizons")
    return w


def render() -> None:
    cfg = get_config()
    st.title("Scenario comparison")
    reg = get_registry()
    nets = available_networks(cfg)
    if not nets:
        st.warning("No network available.")
        return
    nid = st.selectbox("Network", nets, key="cmp_net")
    runs = reg.runs_with_metrics(nid)
    if runs.empty:
        st.info("No runs yet. Use the *Scenario lab* to run scenarios.")
        return
    runs = runs[runs["status"] == "ok"]
    show_opt = st.checkbox("Include optimiser candidate runs", value=False)
    if not show_opt:
        runs = runs[runs["source"] != "optimizer"]
    pre_all = st.session_state.get("compare_ids", [])
    flt = st.text_input("Filter runs by name (e.g. 'E3 eval severe peak s11', 'UI')", key="cmp_filter")
    if flt:
        runs = runs[runs["name"].str.contains(flt, case=False, na=False) | runs["run_id"].isin(pre_all)]
    labels = {r["run_id"]: run_label(r) for r in runs.to_dict("records")}
    ids = list(runs["run_id"])
    pre = [i for i in pre_all if i in ids]
    base_id = st.selectbox("Baseline run", ids, index=ids.index(pre[0]) if pre else 0,
                           format_func=lambda r: labels[r])
    others = st.multiselect("Compare with", [i for i in ids if i != base_id],
                            default=[i for i in pre[1:] if i != base_id], format_func=lambda r: labels[r],
                            max_selections=5)
    if not others:
        st.info("Select one or more runs to compare.")
        provenance_note()
        return

    by_id = runs.set_index("run_id")
    base_sc = Scenario.from_dict(json.loads(by_id.at[base_id, "scenario_json"]))
    base_m = {k: by_id.at[base_id, k] for k in METRIC_INFO if k in by_id.columns}
    for o in others:
        sc = Scenario.from_dict(json.loads(by_id.at[o, "scenario_json"]))
        warns = comparability_warnings(base_sc, sc)
        if warns:
            st.warning(f"**{labels[o]}** is not directly comparable with the baseline: " + "; ".join(warns))

    st.subheader("Metric comparison")
    tables = []
    for o in others:
        om = {k: by_id.at[o, k] for k in METRIC_INFO if k in by_id.columns}
        t = compare_metrics(base_m, om, [k for k in KEY_METRICS if k in base_m])
        t.insert(0, "run", labels[o][:60])
        tables.append(t)
    tab = pd.concat(tables, ignore_index=True)
    st.dataframe(tab[["run", "metric", "unit", "baseline", "scenario", "abs_change", "pct_change", "better_is", "improved"]],
                 hide_index=True, column_config={
                     "pct_change": st.column_config.NumberColumn("% change", format="%.1f %%"),
                     "abs_change": st.column_config.NumberColumn("abs. change", format="%.2f"),
                     "baseline": st.column_config.NumberColumn(format="%.2f"),
                     "scenario": st.column_config.NumberColumn(format="%.2f")})
    st.download_button("Download comparison (CSV)", tab.to_csv(index=False).encode(), "comparison.csv", "text/csv")

    sel = [base_id] + others
    short = {r: ("baseline · " if r == base_id else "") + labels[r][:45] for r in sel}
    mt = runs.set_index("run_id").loc[sel].rename(index=short)
    keys = st.multiselect("Metrics to plot", [k for k in KEY_METRICS if k in mt.columns],
                          default=["total_delay_veh_h", "mean_halting_veh"])
    if keys:
        st.plotly_chart(metric_bars(mt[keys], keys), key="cmp_bars")
    out_dirs = {short[r]: Path(by_id.at[r, "output_dir"]) for r in sel}
    c1, c2 = st.columns(2)
    col = c1.selectbox("Time series", ["halting", "running", "meanSpeed", "waiting"],
                       format_func={"halting": "halting vehicles", "running": "vehicles in network",
                                    "meanSpeed": "mean speed", "waiting": "insertion backlog"}.get)
    c1.plotly_chart(timeseries_figure(out_dirs, col), key="cmp_ts")
    c2.plotly_chart(travel_time_figure(out_dirs), key="cmp_tt")
    provenance_note()
