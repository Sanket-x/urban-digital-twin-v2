"""Overview page: project, study area, status, key metrics, provenance."""
from __future__ import annotations


import pandas as pd
import streamlit as st

from src.simulation.sumo_env import SumoNotFoundError, find_sumo
from src.ui.common import (available_networks, get_config, get_registry, load_geometry, network_info,
                           provenance_note)
from src.visualization.maps import network_figure


@st.cache_data(show_spinner=False)
def _sumo_status() -> tuple[bool, str]:
    try:
        s = find_sumo()
        return True, s.version
    except SumoNotFoundError as exc:
        return False, str(exc)


def render() -> None:
    cfg = get_config()
    st.title("AI Digital Twin for Urban Infrastructure")
    st.markdown("**Traffic simulation, congestion prediction and intelligent intervention optimisation** — "
                "a simulation-based digital twin prototype of an arterial road network in Greater Noida, India.")

    ok, sumo_msg = _sumo_status()
    nets = available_networks(cfg)
    reg = get_registry()
    runs = reg.runs()
    model_ok = (cfg.paths.models_dir / "congestion_model.joblib").exists()

    c = st.columns(4)
    c[0].metric("Simulator", "SUMO ready" if ok else "SUMO missing", help=sumo_msg)
    c[1].metric("Networks available", len(nets))
    c[2].metric("Simulation runs stored", len(runs))
    c[3].metric("Congestion model", "trained" if model_ok else "not trained")
    if not ok:
        st.error(sumo_msg)
    if not nets:
        st.warning("No network built yet. Run `python cli.py build-network` (see README).")
        return

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Study area")
        nid = cfg.study_area.id if cfg.study_area.id in nets else nets[0]
        net_path = str(cfg.network_dir(nid) / "network.net.xml")
        geo = load_geometry(net_path)
        basemap = st.toggle("OpenStreetMap basemap (needs internet)", value=False, key="ov_basemap")
        st.plotly_chart(network_figure(geo, basemap=basemap, height=460), key="ov_map")
        provenance_note()
    with right:
        info = network_info(str(cfg.network_dir(nid)))
        st.subheader("Network")
        st.markdown(f"**{cfg.study_area.name}**")
        st.table(pd.DataFrame({
            "property": ["edges (road segments)", "junctions", "traffic signals", "road length", "lane length",
                         "extent", "left-hand traffic", "source"],
            "value": [info.get("edges"), info.get("junctions"), info.get("traffic_lights"),
                      f"{info.get('road_km')} km", f"{info.get('lane_km')} km",
                      f"{info.get('extent_m', ['?', '?'])[0]} m × {info.get('extent_m', ['?', '?'])[1]} m",
                      str(info.get("lefthand")), info.get("source")]}).set_index("property"))
        st.subheader("Key results (held-out seeds)")
        tab = cfg.paths.reports_dir / "tables" / "E0_levels_summary.csv"
        if tab.exists():
            s = pd.read_csv(tab)
            s = s[s["metric"].isin(["total_delay_veh_h", "mean_travel_time_s", "throughput_veh_h"])]
            piv = s.pivot(index="demand_level", columns="metric", values="mean").reindex(["low", "medium", "peak"])
            piv.columns = [{"total_delay_veh_h": "total delay (veh·h)", "mean_travel_time_s": "mean travel time (s)",
                            "throughput_veh_h": "throughput (veh/h)"}[c] for c in piv.columns]
            st.table(piv.round(1))
            st.caption("Baseline (default signals, no incident), mean over 10 test seeds. "
                       "See *Experiments & reports* for confidence intervals.")
        else:
            st.info("Run `python cli.py experiment baseline` to populate baseline metrics.")

    st.divider()
    a, b = st.columns(2)
    with a:
        st.subheader("What this digital twin does")
        st.markdown("""
1. **Represents** a real road network imported from OpenStreetMap (edges, junctions, lanes, roundabouts,
   left-hand traffic) in the SUMO microscopic simulator.
2. **Drives** it with reproducible, seeded *synthetic* traffic demand at low / medium / peak levels.
3. **Injects** incidents (road closures) and interventions (rerouting strategies, signal plans) while the
   simulation runs, through the libsumo/TraCI control interface.
4. **Measures** travel time, delay, throughput, queues, teleports (gridlock) from simulation outputs.
5. **Predicts** edge congestion 5 minutes ahead with machine learning trained on simulation data.
6. **Optimises** signal timings (Cross-Entropy Method) and incident rerouting policies against baselines,
   using held-out random seeds for evaluation.
""")
    with b:
        st.subheader("Limitations (read before interpreting results)")
        st.markdown("""
- **No live data:** the twin is *not* synchronised with real traffic; it is a simulation-based prototype.
- **Synthetic demand:** no openly licensed traffic counts were found for this area; demand is generated, not measured.
- **Inferred attributes:** OSM lacks signals, most lane counts and speed limits here. Signals are placed by
  an explicit rule; speeds use assumed urban defaults (see Dataset inventory).
- **Homogeneous fleet:** passenger cars only; India's mixed, lane-less traffic is not modelled.
- **ML validity:** models are validated on simulated traffic only, not on real-world observations.
""")
        st.subheader("SDG alignment")
        st.markdown("- **SDG 11 (Target 11.2)** – tools to analyse and improve urban road-network performance.\n"
                    "- **SDG 9 (Target 9.1)** – resilient infrastructure: quantifying disruption impact and "
                    "evaluating responses before deploying them.\n\n"
                    "The prototype supports *analysis*; it does not claim measured real-world impact.")
