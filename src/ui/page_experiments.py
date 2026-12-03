"""Experiment history, tables, figures and exports."""
from __future__ import annotations


import pandas as pd
import streamlit as st

from src.ui.common import KEY_METRICS, get_config, get_registry, provenance_note

TABLE_DOCS = {
    "E0_levels_summary.csv": "E0 – baseline metrics per demand level (test seeds)",
    "E0_sweep_summary.csv": "E0 – demand sweep (delay/demand curve)",
    "E1_ml_metrics.csv": "E1 – forecasting metrics (validation and test)",
    "E1_ml_feature_importance.csv": "E1 – permutation feature importance",
    "E2_signal_summary.csv": "E2 – signal plans, mean ± 95% CI",
    "E2_signal_paired.csv": "E2 – signal plans, paired differences",
    "E2_cem_history_peak.csv": "E2 – CEM convergence history",
    "E3_tuning_grid.csv": "E3 – rerouting grid search (training seeds)",
    "E3_incident_impact.csv": "E3 – extra delay caused by each closure",
    "E3_incident_summary.csv": "E3 – incident response, mean ± 95% CI",
    "E3_incident_paired.csv": "E3 – incident response, paired differences",
}


def render() -> None:
    cfg = get_config()
    st.title("Experiments & reports")
    reg = get_registry()
    t1, t2, t3 = st.tabs(["Run history", "Experiment results", "Figures & report"])

    with t1:
        runs = reg.runs_with_metrics()
        if runs.empty:
            st.info("No runs stored yet.")
        else:
            c1, c2, c3 = st.columns(3)
            src = c1.multiselect("Source", sorted(runs["source"].dropna().unique()),
                                 default=[s for s in runs["source"].dropna().unique() if s != "optimizer"])
            status = c2.multiselect("Status", ["ok", "failed"], default=["ok", "failed"])
            text = c3.text_input("Name contains")
            f = runs[runs["source"].isin(src) & runs["status"].isin(status)]
            if text:
                f = f[f["name"].str.contains(text, case=False, na=False)]
            cols = ["created_at", "name", "run_id", "status", "vehicles_per_hour", "seed", "incident_edges", "response",
                    "signal_plan", "runtime_s"] + [k for k in KEY_METRICS if k in f.columns]
            st.dataframe(f[cols], hide_index=True, height=420)
            st.caption(f"{len(f)} of {len(runs)} runs shown. Per-run outputs: `experiments/runs/<run_id>/`.")
            st.download_button("Export shown runs (CSV)", f.to_csv(index=False).encode(), "runs.csv", "text/csv")
            failed = f[f["status"] == "failed"]
            if len(failed):
                st.warning(f"{len(failed)} failed run(s). Errors:")
                st.dataframe(failed[["run_id", "name", "error"]], hide_index=True)
        ex = reg.experiments()
        if len(ex):
            st.subheader("Experiments")
            st.dataframe(ex, hide_index=True)

    with t2:
        tdir = cfg.paths.reports_dir / "tables"
        found = [n for n in TABLE_DOCS if (tdir / n).exists()]
        if not found:
            st.info("No experiment tables yet. Run `python cli.py experiment all` and `python cli.py report`.")
        for name in found:
            df = pd.read_csv(tdir / name)
            with st.expander(TABLE_DOCS[name], expanded=name.endswith("paired.csv")):
                st.dataframe(df.round(4), hide_index=True)
                st.download_button(f"Download {name}", df.to_csv(index=False).encode(), name, "text/csv",
                                   key=f"dl_{name}")

    with t3:
        fdir = cfg.paths.reports_dir / "figures"
        figs = sorted(fdir.glob("*.png")) if fdir.exists() else []
        if not figs:
            st.info("No figures yet. Run `python cli.py report`.")
        for i in range(0, len(figs), 2):
            cols = st.columns(2)
            for c, p in zip(cols, figs[i:i + 2]):
                c.image(str(p), caption=p.stem)
        summary = cfg.paths.reports_dir / "results_summary.md"
        if summary.exists():
            st.download_button("Download results summary (Markdown)", summary.read_bytes(), "results_summary.md",
                               "text/markdown")
            with st.expander("Preview results summary"):
                st.markdown(summary.read_text(encoding="utf-8").replace("](figures/", "](reports/figures/"))
    provenance_note()
