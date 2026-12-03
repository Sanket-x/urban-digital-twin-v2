"""Static report figures (matplotlib) and a Markdown results summary.

Everything here is generated from the CSV tables written by the experiment
modules in ``reports/tables`` - no numbers are typed in by hand.
"""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.config import AppConfig  # noqa: E402

COLORS = ["#4c78a8", "#f58518", "#54a24b", "#e45756", "#72b7b2", "#b279a2"]


def _save(fig, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path.name


def _md_table(df: pd.DataFrame, floatfmt: str = "{:.2f}") -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            if isinstance(v, (float, np.floating)):
                cells.append("" if pd.isna(v) else floatfmt.format(v))
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def fig_demand_sweep(tables: Path, figs: Path) -> str | None:
    p = tables / "E0_sweep_summary.csv"
    if not p.exists():
        return None
    s = pd.read_csv(p)
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
    for a, metric, label in ((ax[0], "total_delay_veh_h", "Total delay (veh·h)"),
                             (ax[1], "mean_travel_time_s", "Mean travel time (s)")):
        d = s[s["metric"] == metric]
        a.errorbar(d["vehicles_per_hour"], d["mean"], yerr=[d["mean"] - d["ci95_lo"], d["ci95_hi"] - d["mean"]],
                   marker="o", color=COLORS[0], capsize=3)
        a.set_xlabel("Synthetic demand (veh/h, peaked profile)")
        a.set_ylabel(label)
        a.grid(alpha=0.3)
    fig.suptitle("E0: network response to demand (mean ± 95% CI over 10 test seeds)")
    return _save(fig, figs / "E0_demand_sweep.png")


def fig_signals(tables: Path, figs: Path, tag: str = "E2", title_extra: str = "") -> list[str]:
    out = []
    p = tables / f"{tag}_signal_summary.csv"
    if p.exists():
        s = pd.read_csv(p)
        d = s[s["metric"] == "objective"]
        levels = list(dict.fromkeys(d["demand_level"]))
        plans = list(dict.fromkeys(d["signal_plan"]))
        fig, ax = plt.subplots(figsize=(8.5, 3.8))
        w = 0.8 / len(plans)
        for i, pl in enumerate(plans):
            g = d[d["signal_plan"] == pl].set_index("demand_level").reindex(levels)
            x = np.arange(len(levels)) + i * w
            ax.bar(x, g["mean"], w, yerr=[g["mean"] - g["ci95_lo"], g["ci95_hi"] - g["mean"]], capsize=3,
                   label=pl, color=COLORS[i % len(COLORS)])
        ax.set_xticks(np.arange(len(levels)) + w * (len(plans) - 1) / 2, levels)
        ax.set_ylabel("Objective J (veh·h)")
        ax.set_title(f"{tag}: signal plans on held-out seeds (mean ± 95% CI){title_extra}")
        ax.legend(ncol=len(plans), fontsize=7)
        ax.grid(axis="y", alpha=0.3)
        out.append(_save(fig, figs / f"{tag}_signal_plans.png"))
    r = tables / f"{tag}_signal_runs.csv"
    if r.exists():
        runs = pd.read_csv(r)
        pk = runs[runs["demand_level"] == "peak"]
        plans = list(dict.fromkeys(pk["signal_plan"]))
        fig, ax = plt.subplots(figsize=(7.5, 3.6))
        rng = np.random.default_rng(0)
        for i, pl in enumerate(plans):
            v = pk[pk["signal_plan"] == pl]["objective"].to_numpy()
            ax.scatter(i + rng.uniform(-0.12, 0.12, len(v)), v, color=COLORS[i % len(COLORS)], s=28, alpha=0.85)
            ax.plot([i - 0.25, i + 0.25], [np.median(v)] * 2, color="k", lw=1.5)
        ax.set_xticks(range(len(plans)), plans)
        ax.set_yscale("log")
        ax.set_ylabel("J per seed (veh·h, log scale)")
        ax.set_title(f"{tag}: peak demand, one dot per held-out seed (line = median)")
        ax.grid(axis="y", alpha=0.3)
        out.append(_save(fig, figs / f"{tag}_signal_per_seed_peak.png"))
    for hist_name, label in ((f"{tag}_cem_history_peak.csv", "peak"), (f"{tag}_cem_history_cem_robust_peak.csv", "robust")):
        h = tables / hist_name
        if not h.exists():
            continue
        hist = pd.read_csv(h)
        fig, ax = plt.subplots(figsize=(6, 3.5))
        ax.plot(hist["iteration"], hist["best_so_far"], marker="o", label="best so far", color=COLORS[0])
        ax.plot(hist["iteration"], hist["iter_mean"], marker=".", label="population mean", color=COLORS[1])
        ax.plot(hist["iteration"], hist["mean_candidate"], marker="s", label="distribution mean", color=COLORS[2])
        ax.set_xlabel("CEM iteration")
        ax.set_ylabel("J on training seeds (veh·h)")
        ax.set_title(f"Cross-Entropy Method convergence ({label})")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
        out.append(_save(fig, figs / f"E2_cem_convergence_{label}.png"))
    return out


def fig_incidents(tables: Path, figs: Path) -> list[str]:
    out = []
    p = tables / "E3_incident_summary.csv"
    if p.exists():
        s = pd.read_csv(p)
        d = s[s["metric"] == "objective"]
        arms = [a for a in ["none", "broadcast", "dynamic", "predictive", "site_tuned"] if a in set(d["arm"])]
        groups = list(dict.fromkeys(zip(d["site"], d["demand_level"])))
        fig, ax = plt.subplots(figsize=(10, 4))
        w = 0.8 / len(arms)
        for i, arm in enumerate(arms):
            g = d[d["arm"] == arm].set_index(["site", "demand_level"]).reindex(groups)
            x = np.arange(len(groups)) + i * w
            ax.bar(x, g["mean"], w, yerr=[g["mean"] - g["ci95_lo"], g["ci95_hi"] - g["mean"]], capsize=2,
                   label=arm, color=COLORS[i % len(COLORS)])
        ax.set_xticks(np.arange(len(groups)) + w * (len(arms) - 1) / 2, [f"{a}\n{b}" for a, b in groups])
        ax.set_ylabel("Objective J (veh·h)")
        ax.set_yscale("log")
        ax.set_title("E3: incident response on held-out seeds (mean ± 95% CI, log scale)")
        ax.legend(ncol=len(arms), fontsize=8)
        ax.grid(axis="y", alpha=0.3)
        out.append(_save(fig, figs / "E3_incident_response.png"))
    g = tables / "E3_tuning_grid.csv"
    if g.exists():
        t = pd.read_csv(g)
        fig, axes = plt.subplots(1, len(t["min_gain"].unique()), figsize=(9, 3.4), sharey=True)
        axes = np.atleast_1d(axes)
        for a, (mg, sub) in zip(axes, t.groupby("min_gain")):
            piv = sub.pivot(index="compliance", columns="period", values="mean_ratio")
            im = a.imshow(piv.to_numpy(), cmap="RdYlGn_r", vmin=0.7, vmax=1.5, aspect="auto")
            a.set_xticks(range(len(piv.columns)), piv.columns)
            a.set_yticks(range(len(piv.index)), piv.index)
            a.set_xlabel("rerouting period (s)")
            a.set_title(f"min_gain = {mg}")
            for (i, j), v in np.ndenumerate(piv.to_numpy()):
                a.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=8)
        axes[0].set_ylabel("compliance share")
        fig.colorbar(im, ax=axes, label="J / J(none), mean over training runs")
        fig.suptitle("E3: grid search for dynamic rerouting (training seeds)")
        out.append(_save(fig, figs / "E3_tuning_grid.png"))
    return out


def fig_ml(cfg: AppConfig, tables: Path, figs: Path) -> list[str]:
    out = []
    p = tables / "E1_ml_metrics.csv"
    if p.exists():
        m = pd.read_csv(p)
        t = m[m["split"] == "test"]
        fig, ax = plt.subplots(figsize=(7, 3.4))
        ax.bar(t["model"], t["mae"], color=COLORS[0], label="all test rows")
        ax.bar(t["model"], t["mae_changing"], color=COLORS[1], alpha=0.7, width=0.4, label="rows where speed changes ≥ 0.1")
        ax.set_ylabel("MAE of relative speed (t+5 min)")
        ax.set_title("E1: congestion forecasting on held-out runs")
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)
        out.append(_save(fig, figs / "E1_ml_mae.png"))
    fi = tables / "E1_ml_feature_importance.csv"
    if fi.exists():
        f = pd.read_csv(fi).head(12).iloc[::-1]
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.barh(f["feature"], f["importance"], xerr=f["std"], color=COLORS[2])
        ax.set_xlabel("Permutation importance (MAE increase)")
        ax.set_title("E1: top features (best model, test runs)")
        out.append(_save(fig, figs / "E1_feature_importance.png"))
    preds = cfg.paths.models_dir / "test_predictions.parquet"
    if preds.exists():
        pr = pd.read_parquet(preds).sample(n=min(20000, len(pd.read_parquet(preds))), random_state=0)
        rep = json.loads((cfg.paths.models_dir / "training_report.json").read_text(encoding="utf-8"))
        best = rep["best_model"]
        fig, ax = plt.subplots(1, 2, figsize=(9, 3.8), sharey=True)
        for a, col, label in ((ax[0], "pred_persistence", "persistence"), (ax[1], f"pred_{best}", best)):
            a.hexbin(pr["target"], pr[col], gridsize=40, cmap="Blues", bins="log")
            a.plot([0, 1.2], [0, 1.2], "r--", lw=1)
            a.set_xlabel("simulated relative speed at t+5 min")
            a.set_title(label)
        ax[0].set_ylabel("predicted")
        out.append(_save(fig, figs / "E1_pred_vs_actual.png"))
    return out


def fig_network(cfg: AppConfig, figs: Path) -> str | None:
    """Static overview of the study network with signals and the E3 closure sites."""
    import yaml

    from src.visualization.maps import network_geometry

    net = cfg.network_dir(cfg.study_area.id) / "network.net.xml"
    if not net.exists():
        return None
    geo = network_geometry(str(net))
    lat0 = float(np.mean(geo["mid_lat"]))
    fig, ax = plt.subplots(figsize=(7, 7))
    colours = {"secondary": "#e45756", "motorway": "#222222", "tertiary": "#4c78a8"}
    for r in geo.to_dict("records"):
        c = next((v for k, v in colours.items() if r["type"].startswith(k)), "#9aa0a6")
        ax.plot(r["lon"], r["lat"], color=c, lw=0.6 + 0.6 * r["lanes"])
    tls = geo.attrs.get("tls")
    if tls is not None and len(tls):
        ax.scatter(tls["lon"], tls["lat"], s=40, facecolors="none", edgecolors="#b279a2", lw=1.6,
                   label="traffic signal (rule-based)", zorder=3)
    sites_file = Path(__file__).resolve().parents[2] / "scenarios" / "incident_sites.yaml"
    if sites_file.exists():
        sites = yaml.safe_load(sites_file.read_text(encoding="utf-8"))["sites"]
        for s in sites:
            ax.scatter([s["lon"]], [s["lat"]], marker="X", s=140, color="#f58518", edgecolors="k", zorder=4)
            ax.annotate(f"closure: {s['id']}", (s["lon"], s["lat"]), xytext=(6, 6), textcoords="offset points",
                        fontsize=8, fontweight="bold")
    ax.plot([], [], color="#e45756", label="secondary")
    ax.plot([], [], color="#4c78a8", label="tertiary")
    ax.plot([], [], color="#222222", label="motorway")
    ax.set_aspect(1 / np.cos(np.radians(lat0)))
    ax.set_xlabel("longitude")
    ax.set_ylabel("latitude")
    ax.legend(loc="lower right", fontsize=8)
    ax.set_title("Study network: Greater Noida, Pari Chowk and sector grid\n"
                 "Road data © OpenStreetMap contributors (ODbL)", fontsize=10)
    return _save(fig, figs / "network_overview.png")


def build_report(cfg: AppConfig) -> Path:
    tables = cfg.paths.reports_dir / "tables"
    figs = cfg.paths.reports_dir / "figures"
    produced = [f for f in (fig_network(cfg, figs),) if f]
    for f in (fig_demand_sweep(tables, figs),):
        if f:
            produced.append(f)
    produced += (fig_ml(cfg, tables, figs) + fig_signals(tables, figs)
                 + fig_signals(tables, figs, "E2b", " – fresh seeds 21-30") + fig_incidents(tables, figs))

    md = [f"# Experiment results summary (auto-generated {_dt.date.today().isoformat()})", "",
          "All numbers below come from `reports/tables/*.csv`, written by the experiment code. "
          "Traffic demand is SYNTHETIC; results describe the simulation model, not observed traffic.", ""]
    p = tables / "E0_levels_summary.csv"
    if p.exists():
        s = pd.read_csv(p)
        md += ["## E0 - Baseline per demand level (test seeds, default signals, no incident)", "",
               _md_table(s[s["metric"].isin(["total_delay_veh_h", "mean_travel_time_s", "throughput_veh_h",
                                             "mean_halting_veh", "teleports"])]
                         [["demand_level", "metric", "n", "mean", "sd", "ci95_lo", "ci95_hi"]]), ""]
    p = tables / "E1_ml_metrics.csv"
    if p.exists():
        m = pd.read_csv(p)
        md += ["## E1 - Congestion forecasting (mean relative speed over the next 5 min)", "",
               _md_table(m[["split", "model", "mae", "rmse", "r2", "macro_f1", "mae_changing", "mae_near_incident"]],
                         "{:.4f}"), ""]
        rp = cfg.paths.models_dir / "training_report.json"
        if rp.exists():
            rep = json.loads(rp.read_text(encoding="utf-8"))
            md += [f"Selected model (validation MAE): **{rep['best_model']}**. 80% prediction interval coverage on "
                   f"test: {rep['interval']['coverage']:.3f} (mean width {rep['interval']['mean_width']:.3f}).", ""]
    p = tables / "E2_signal_paired.csv"
    if p.exists():
        d = pd.read_csv(p)
        md += ["## E2 - Signal plans, paired differences on test seeds (objective J, veh·h)", "",
               _md_table(d[["demand_level", "baseline", "arm", "n_pairs", "baseline_mean", "arm_mean", "mean_diff",
                            "diff_ci95_lo", "diff_ci95_hi", "mean_pct_change", "t_test_p", "wins", "losses"]]), ""]
    p = tables / "E2b_signal_paired.csv"
    if p.exists():
        d = pd.read_csv(p)
        md += ["## E2b - Robust CEM (post-hoc), paired differences on FRESH seeds 21-30 (objective J, veh·h)", "",
               _md_table(d[["demand_level", "baseline", "arm", "n_pairs", "baseline_mean", "arm_mean", "mean_diff",
                            "diff_ci95_lo", "diff_ci95_hi", "mean_pct_change", "t_test_p", "wins", "losses"]]), ""]
    p = tables / "E3_tuning_grid.csv"
    if p.exists():
        d = pd.read_csv(p).head(8)
        md += ["## E3 - Rerouting grid search on training seeds (best 8 of 24 settings)", "", _md_table(d, "{:.3f}"), ""]
    p = tables / "E3_incident_impact.csv"
    if p.exists():
        d = pd.read_csv(p)
        md += ["## E3 - Extra delay caused by each closure (baseline response vs. no incident)", "",
               _md_table(d), ""]
    p = tables / "E3_incident_paired.csv"
    if p.exists():
        d = pd.read_csv(p)
        md += ["## E3 - Incident response vs. baseline 'none', paired on test seeds (objective J, veh·h)", "",
               _md_table(d[["site", "demand_level", "arm", "n_pairs", "baseline_mean", "arm_mean", "mean_diff",
                            "diff_ci95_lo", "diff_ci95_hi", "mean_pct_change", "t_test_p", "wins", "losses"]]), ""]
    if produced:
        md += ["## Figures", ""] + [f"![{f}](figures/{f})" for f in produced] + [""]
    out = cfg.paths.reports_dir / "results_summary.md"
    out.write_text("\n".join(md), encoding="utf-8")
    return out
