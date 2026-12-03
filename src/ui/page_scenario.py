"""Scenario lab: configure, validate and run simulations."""
from __future__ import annotations

import streamlit as st

from src.experiments.common import load_sites
from src.metrics.extract import compare_metrics
from src.simulation.runner import list_signal_plans
from src.simulation.scenario import Incident, Response, Scenario, ScenarioError
from src.ui.common import (KEY_METRICS, available_networks, fmt_metric, get_config, launch_run, load_geometry,
                           provenance_note)

PRESETS = {
    "Normal conditions (medium demand)": dict(level="medium"),
    "Peak hour": dict(level="peak"),
    "Peak hour + closure at Pari Chowk exit (no response)": dict(level="peak", site="severe", response="none"),
    "Peak hour + closure, congestion-aware rerouting": dict(level="peak", site="severe", response="dynamic"),
    "Peak hour with actuated signals": dict(level="peak", plan="actuated"),
    "Custom": {},
}


def _run_and_show(scenario: Scenario, force: bool) -> dict:
    bar = st.progress(0.0, text="Starting SUMO ...")

    def cb(p):
        frac = min(p["t"] / max(p["tmax"], 1), 1.0)
        bar.progress(frac, text=f"Simulating: t = {int(p['t']) // 60} min, {p.get('running', 0)} vehicles in network")

    res = launch_run(scenario.to_dict(), force=force, progress_cb=cb)
    bar.progress(1.0, text="Finished" if res.get("status") == "ok" else "Failed")
    return res


def render() -> None:
    cfg = get_config()
    st.title("Scenario lab")
    st.markdown("Configure a scenario and run it in SUMO. Results are stored in the experiment registry and can "
                "be compared on the *Scenario comparison* page. Identical scenarios are served from cache "
                "(SUMO is deterministic for a fixed seed).")
    nets = available_networks(cfg)
    if not nets:
        st.warning("No network available. Run `python cli.py build-network`.")
        return
    sites = {s["id"]: s for s in load_sites()}
    preset_name = st.selectbox("Preset", list(PRESETS), key="preset")
    preset = PRESETS[preset_name]

    with st.form("scenario_form"):
        c1, c2, c3 = st.columns(3)
        nid = c1.selectbox("Network", nets)
        levels = list(cfg.demand.levels) + ["custom"]
        level = c2.selectbox("Demand level (synthetic)", levels, index=levels.index(preset.get("level", "medium")),
                             format_func=lambda lv: f"{lv} ({cfg.demand.levels[lv]} veh/h, {cfg.demand.profiles[lv]})"
                             if lv in cfg.demand.levels else "custom")
        custom_vph = c3.number_input("Custom veh/h (if custom)", 50, 6000, 1500, step=100)
        c4, c5, c6 = st.columns(3)
        profile = c4.selectbox("Custom profile", ["uniform", "peaked"])
        seed = c5.number_input("Random seed", 0, 2**31 - 1, 1, step=1)
        duration_min = c6.slider("Demand duration (min)", 10, 120, cfg.simulation.demand_duration // 60, step=5)
        plans = [p for p in list_signal_plans(cfg, nid) if not p.startswith("_")]
        plan = st.selectbox("Signal plan", plans, index=plans.index(preset.get("plan", "default"))
                            if preset.get("plan", "default") in plans else 0,
                            help="default = netconvert fixed time; webster / actuated / cem_* from the E2 experiment")

        st.markdown("**Incident**")
        i1, i2, i3, i4 = st.columns([2, 2, 1, 1])
        geo = load_geometry(str(cfg.network_dir(nid) / "network.net.xml"))
        lab = geo.set_index("edge")
        site_opts = ["(no incident)"] + [f"site:{k}" for k in sites if nid == cfg.study_area.id] + ["custom edge"]
        default_site = f"site:{preset['site']}" if preset.get("site") and nid == cfg.study_area.id else "(no incident)"
        inc_choice = i1.selectbox("Closure location", site_opts, index=site_opts.index(default_site),
                                  format_func=lambda s: sites[s[5:]]["label"] + f" ({s[5:]})" if s.startswith("site:") else s)
        edge_opts = sorted(geo["edge"])
        custom_edge = i2.selectbox("Custom edge", edge_opts,
                                   format_func=lambda e: f"{lab.at[e, 'type']} · {lab.at[e, 'length']:.0f} m · {e}")
        start = i3.number_input("Start (min)", 0, 240, 10)
        end = i4.number_input("End (min)", 1, 240, 40)

        st.markdown("**Incident response** (only used when there is an incident)")
        r1, r2, r3, r4 = st.columns(4)
        responses = ["none", "broadcast", "dynamic", "predictive"]
        response = r1.selectbox("Strategy", responses, index=responses.index(preset.get("response", "none")),
                                help="none: drivers detour on arrival · broadcast: all affected vehicles rerouted "
                                     "at closure time · dynamic: periodic congestion-aware rerouting · predictive: "
                                     "dynamic with ML-forecast travel times")
        compliance = r2.slider("Compliant share", 0.0, 1.0, 0.5, 0.05)
        period = r3.select_slider("Rerouting period (s)", [30, 60, 120, 180, 300, 600], value=180)
        min_gain = r4.slider("Min. expected gain", 0.0, 0.5, 0.1, 0.05)
        force = st.checkbox("Re-run even if a cached result exists", value=False)
        submitted = st.form_submit_button("Validate and run", type="primary")

    if not submitted:
        provenance_note()
        return

    if level == "custom":
        vph, prof, lvl = int(custom_vph), profile, None
    else:
        vph, prof, lvl = cfg.demand.levels[level], cfg.demand.profiles[level], level
    incident = None
    if inc_choice != "(no incident)":
        edge = sites[inc_choice[5:]]["edge"] if inc_choice.startswith("site:") else custom_edge
        incident = Incident(edges=(str(edge),), start=int(start) * 60, end=int(end) * 60)
    dd = int(duration_min) * 60
    scenario = Scenario(name=f"UI {preset_name if preset_name != 'Custom' else 'custom'}"[:80], network_id=nid,
                        vehicles_per_hour=vph, seed=int(seed), demand_profile=prof, demand_level=lvl,
                        demand_duration=dd, max_duration=dd + (cfg.simulation.max_duration - cfg.simulation.demand_duration),
                        incident=incident, response=Response(response, float(compliance), int(period), float(min_gain)),
                        signal_plan=plan)
    try:
        scenario.validate(set(geo["edge"]))
        if incident and incident.start >= dd:
            raise ScenarioError("the closure must start before the end of the demand period")
        if incident and response == "predictive" and not (cfg.paths.models_dir / "congestion_model.joblib").exists():
            raise ScenarioError("the predictive strategy needs a trained model (python cli.py experiment ml)")
    except ScenarioError as exc:
        st.error(f"Invalid scenario: {exc}")
        return

    res = _run_and_show(scenario, force)
    if res.get("status") != "ok":
        st.error(f"Simulation failed: {res.get('error')}")
        if res.get("log"):
            st.code(res["log"])
        return
    st.success(f"Run `{res['run_id']}` finished in {res['runtime_s']:.1f} s"
               + (" (cached result)" if res.get("cached") else ""))
    st.session_state["last_run_id"] = res["run_id"]
    m = res["metrics"]
    cols = st.columns(5)
    for c, k in zip(cols * 2, KEY_METRICS):
        c.metric(k.replace("_", " "), fmt_metric(k, m.get(k)))

    # Matching baseline: same demand/seed/horizon, no incident, default signals
    if incident is not None or plan != "default":
        base = scenario.with_(name=f"UI baseline {vph} veh/h s{seed}", incident=None, response=Response(),
                              signal_plan="default")
        st.markdown("**Comparison with the matching baseline** (same demand and seed, no incident, default signals)")
        bres = _run_and_show(base, False)
        if bres.get("status") == "ok":
            tab = compare_metrics(bres["metrics"], m, KEY_METRICS)
            st.dataframe(tab[["metric", "unit", "baseline", "scenario", "abs_change", "pct_change", "improved"]]
                         .round(2), hide_index=True)
            st.session_state["compare_ids"] = [bres["run_id"], res["run_id"]]
            st.caption("Open *Scenario comparison* for charts; this pair is preselected there.")
    provenance_note()
