"""Digital twin map: network, simulated congestion over time, closures, alternatives."""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from src.simulation.detours import detour_routes
from src.ui.common import (available_networks, get_config, get_registry, load_geometry, load_router,
                           provenance_note, read_parquet, run_label)
from src.visualization.maps import SPEED_CLASSES, interval_values, network_figure


def render() -> None:
    cfg = get_config()
    st.title("Digital twin map")
    nets = available_networks(cfg)
    if not nets:
        st.warning("No network available. Run `python cli.py build-network`.")
        return
    nid = st.selectbox("Network", nets, key="map_net")
    net_path = str(cfg.network_dir(nid) / "network.net.xml")
    geo = load_geometry(net_path)
    runs = get_registry().runs(nid, status="ok")
    runs = runs[runs["source"] != "optimizer"] if len(runs) else runs

    flt = st.text_input("Filter runs by name (e.g. 'E3 eval', 'UI', 'peak')", key="map_filter")
    if flt and len(runs):
        runs = runs[runs["name"].str.contains(flt, case=False, na=False)]
    c1, c2, c3 = st.columns([3, 1, 1])
    options = ["(network only)"] + list(runs["run_id"]) if len(runs) else ["(network only)"]
    labels = {r["run_id"]: run_label(r) for r in runs.to_dict("records")} if len(runs) else {}
    run_id = c1.selectbox("Simulation run", options, format_func=lambda r: labels.get(r, r), key="map_run")
    mode = c2.selectbox("Colour edges by", ["rel_speed", "halting", "vehicles"],
                        format_func={"rel_speed": "relative speed", "halting": "halting vehicles",
                                     "vehicles": "vehicles on edge"}.get, key="map_mode")
    basemap = c3.toggle("OSM basemap", value=False, help="Needs internet; off = offline plain background")

    values, closed, title = None, [], None
    if run_id != "(network only)":
        row = runs.set_index("run_id").loc[run_id]
        out = Path(row["output_dir"])
        es = read_parquet(str(out / "edge_states.parquet"))
        times = sorted(es["t"].unique())
        sc = json.loads((out / "scenario.json").read_text(encoding="utf-8"))
        if not times:
            st.warning("This run has no edge-state samples.")
        else:
            # open on the incident (5 min after closure start) if there is one, else mid-run
            target = sc["incident"]["start"] + 300 if sc.get("incident") else 1800
            default_t = min(times, key=lambda x: abs(x - target))
            t = st.select_slider("Interval ending at (simulation time)", options=times, value=default_t,
                                 format_func=lambda x: f"{int(x) // 60:02d}:{int(x) % 60:02d} min")
            values = interval_values(es, t, mode, geo)
            closed = list(es[(es["t"] == t) & es["closed"]]["edge"])
            title = f"Simulated state at {int(t) // 60} min"
            if sc.get("incident") and not closed:
                st.caption(f"Closure {sc['incident']['edges']} is scheduled for "
                           f"{sc['incident']['start'] // 60}–{(sc['incident']['end'] or 0) // 60} min (not active now).")

    with st.expander("Highlight a road closure and its alternative routes"):
        edge_opts = [""] + sorted(geo["edge"])
        lab = geo.set_index("edge")
        sel = st.selectbox("Edge", edge_opts, index=edge_opts.index(closed[0]) if closed else 0,
                           format_func=lambda e: "(none)" if not e else f"{lab.at[e, 'type']} · {lab.at[e, 'length']:.0f} m · {e}")
    routes = []
    if sel:
        closed = sorted(set(closed) | {sel})
        routes = detour_routes(load_router(net_path), geo, [sel])
        if not routes:
            st.info("No detour exists between the upstream and downstream neighbours of this edge "
                    "(it may be a boundary or a dead-end connector).")

    st.plotly_chart(network_figure(geo, values, mode=mode, closed=closed, highlight_routes=routes,
                                   basemap=basemap, height=650, title=title), key="twin_map")
    if mode == "rel_speed":
        st.caption("Colour scale – relative speed = mean simulated speed / speed limit over the 60 s interval: "
                   + ", ".join(f"**{lbl}**" for lbl, *_ in SPEED_CLASSES)
                   + ", grey = no vehicles. Edges approaching roundabouts and signals are slower by design.")
    else:
        st.caption("Colour scale – mean number of simulated vehicles (halting: speed < 0.1 m/s) on the edge "
                   "during the 60 s interval.")
    if routes:
        lens = [sum(geo.set_index('edge').loc[r, 'length']) for r in routes]
        st.markdown("**Alternative routes around the closure** (free-flow shortest first): " +
                    "; ".join(f"route {i + 1}: {n} edges, {L / 1000:.2f} km" for i, (n, L) in
                              enumerate(zip([len(r) for r in routes], lens))))
    provenance_note()
