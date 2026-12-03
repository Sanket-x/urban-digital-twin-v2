"""Network map rendering (Plotly / MapLibre).

Edges are drawn as polylines in WGS84 (converted from SUMO's UTM projection
with sumolib + pyproj). Because a Plotly line trace has a single colour,
edges are grouped into colour classes (one trace per class).

Colour scales (documented in the dashboard legend):

* relative speed  = mean speed / speed limit over the interval:
  >= 0.7 free (green), 0.4-0.7 moderate (amber), < 0.4 heavy (red),
  no vehicles (grey). Values are SIMULATED, not observed.
* halting vehicles = mean number of vehicles with speed < 0.1 m/s.
"""
from __future__ import annotations

import functools
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go

SPEED_CLASSES = [  # (label, lower bound inclusive, upper bound exclusive, colour)
    ("heavy (< 0.4)", -1.0, 0.4, "#d62728"),
    ("moderate (0.4 - 0.7)", 0.4, 0.7, "#ff9f1c"),
    ("free (>= 0.7)", 0.7, 9.0, "#2ca02c"),
]
EMPTY_COLOUR = "#9aa0a6"
HALT_BINS = [(0, 0.5, "#c7e9c0"), (0.5, 2, "#fdd49e"), (2, 5, "#fc8d59"), (5, 1e9, "#b30000")]


@functools.lru_cache(maxsize=4)
def network_geometry(net_path: str) -> pd.DataFrame:
    """One row per normal edge with lon/lat polyline and static attributes."""
    import sumolib

    net = sumolib.net.readNet(net_path, withInternal=False, withPrograms=True)
    geo = net.hasGeoProj()
    rows = []
    for e in net.getEdges():
        if e.getFunction() != "":
            continue
        shape = e.getShape()
        if geo:
            pts = [net.convertXY2LonLat(x, y) for x, y in shape]
        else:
            pts = list(shape)
        lon = [p[0] for p in pts]
        lat = [p[1] for p in pts]
        rows.append({"edge": e.getID(), "lon": lon, "lat": lat, "type": e.getType().replace("highway.", ""),
                     "name": e.getName() or "", "lanes": e.getLaneNumber(), "length": e.getLength(),
                     "speed_limit": e.getSpeed(), "from": e.getFromNode().getID(), "to": e.getToNode().getID(),
                     "mid_lon": lon[len(lon) // 2], "mid_lat": lat[len(lat) // 2]})
    df = pd.DataFrame(rows)
    df.attrs["geo"] = geo
    tls = []
    for t in net.getTrafficLights():
        for nid in {c[0].getEdge().getToNode().getID() for c in t.getConnections()}:
            x, y = net.getNode(nid).getCoord()
            lon, lat = net.convertXY2LonLat(x, y) if geo else (x, y)
            tls.append({"tls": t.getID(), "node": nid, "lon": lon, "lat": lat})
    df.attrs["tls"] = pd.DataFrame(tls)
    return df


def edge_label(row) -> str:
    name = f"{row['name']} – " if row.get("name") else ""
    return f"{name}{row['type']} · {row['length']:.0f} m · {row['edge']}"


def _lines(geo: pd.DataFrame, edges: list[str]) -> tuple[list, list]:
    sub = geo.set_index("edge").loc[edges]
    lon, lat = [], []
    for a, b in zip(sub["lon"], sub["lat"]):
        lon += list(a) + [None]
        lat += list(b) + [None]
    return lon, lat


def network_figure(geo: pd.DataFrame, values: pd.Series | None = None, mode: str = "rel_speed",
                   closed: list[str] | None = None, highlight_routes: list[list[str]] | None = None,
                   show_tls: bool = True, basemap: bool = False, height: int = 620,
                   title: str | None = None) -> go.Figure:
    """Draw the network, optionally coloured by ``values`` (indexed by edge id).

    With ``basemap=True`` a MapLibre map with OpenStreetMap tiles is used (needs
    internet). Otherwise the network is drawn on plain lon/lat axes with a
    latitude aspect correction, which works offline and renders reliably.
    """
    is_geo = bool(geo.attrs.get("geo", True)) and basemap
    lonlat = bool(geo.attrs.get("geo", True))
    fig = go.Figure()
    Trace = go.Scattermap if is_geo else go.Scatter

    def add_line(edges, colour, name, width=3.0, dash=None, legend=True):
        if not edges:
            return
        lon, lat = _lines(geo, edges)
        if is_geo:
            fig.add_trace(go.Scattermap(lon=lon, lat=lat, mode="lines", line=dict(color=colour, width=width),
                                        name=name, hoverinfo="skip", showlegend=legend))
        else:
            fig.add_trace(go.Scatter(x=lon, y=lat, mode="lines", line=dict(color=colour, width=width, dash=dash),
                                     name=name, hoverinfo="skip", showlegend=legend))

    all_edges = list(geo["edge"])
    hover_val = {}
    if values is None:
        add_line(all_edges, "#4c78a8", "road network", 2.5)
    elif mode == "rel_speed":
        v = values.reindex(all_edges)
        add_line([e for e in all_edges if pd.isna(v.get(e))], EMPTY_COLOUR, "no vehicles", 1.8)
        for label, lo, hi, col in SPEED_CLASSES:
            add_line([e for e in all_edges if not pd.isna(v.get(e)) and lo <= v.get(e) < hi], col, label, 3.5)
        hover_val = {e: f"relative speed {v.get(e):.2f}" if not pd.isna(v.get(e)) else "no vehicles" for e in all_edges}
    else:
        v = values.reindex(all_edges).fillna(0)
        for lo, hi, col in HALT_BINS:
            add_line([e for e in all_edges if lo <= v.get(e) < hi], col,
                     f"{lo:g}–{hi:g}" if hi < 1e8 else f">= {lo:g}", 3.5)
        hover_val = {e: f"{mode} {v.get(e):.2f}" for e in all_edges}

    for i, route in enumerate(highlight_routes or []):
        add_line(route, ["#1f77b4", "#9467bd", "#17becf"][i % 3], f"alternative route {i + 1}", 7.0)
    if closed:
        add_line([c for c in closed if c in set(all_edges)], "#000000", "closed road", 8.0)
        cg = geo.set_index("edge").loc[[c for c in closed if c in set(all_edges)]]
        if len(cg):
            kw = dict(lon=cg["mid_lon"], lat=cg["mid_lat"]) if is_geo else dict(x=cg["mid_lon"], y=cg["mid_lat"])
            fig.add_trace(Trace(**kw, mode="markers+text", text=["CLOSED"] * len(cg), textposition="top right",
                                marker=dict(size=16, color="#000000", symbol="circle" if is_geo else "x"),
                                name="incident", showlegend=False))

    # invisible hover markers at edge midpoints
    texts = [edge_label(r) + (f"<br>{hover_val[r['edge']]}" if r["edge"] in hover_val else "")
             for r in geo.to_dict("records")]
    kw = dict(lon=geo["mid_lon"], lat=geo["mid_lat"]) if is_geo else dict(x=geo["mid_lon"], y=geo["mid_lat"])
    fig.add_trace(Trace(**kw, mode="markers", marker=dict(size=6, color="rgba(0,0,0,0.01)"), text=texts,
                        hovertemplate="%{text}<extra></extra>", showlegend=False))
    tls = geo.attrs.get("tls")
    if show_tls and tls is not None and len(tls):
        kw = dict(lon=tls["lon"], lat=tls["lat"]) if is_geo else dict(x=tls["lon"], y=tls["lat"])
        fig.add_trace(Trace(**kw, mode="markers", marker=dict(size=9, color="#e377c2"), name="traffic signal",
                            text=tls["tls"], hovertemplate="signal %{text}<extra></extra>"))

    if is_geo:
        fig.update_layout(map=dict(style="open-street-map",
                                   center=dict(lon=float(np.mean(geo["mid_lon"])), lat=float(np.mean(geo["mid_lat"]))),
                                   zoom=13.2))
    else:
        # 1 degree of latitude spans 1/cos(lat) times the ground distance of 1 degree of longitude
        ratio = 1.0 / np.cos(np.radians(float(np.mean(geo["mid_lat"])))) if lonlat else 1.0
        fig.update_yaxes(scaleanchor="x", scaleratio=ratio, visible=False)
        fig.update_xaxes(visible=False)
        fig.update_layout(plot_bgcolor="#f7f7f5")
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=30 if title else 0, b=0), title=title,
                      legend=dict(orientation="h", yanchor="bottom", y=0.0, xanchor="left", x=0.0,
                                  bgcolor="rgba(255,255,255,0.75)"))
    return fig


def interval_values(edge_states: pd.DataFrame, t: float, mode: str, geo: pd.DataFrame) -> pd.Series:
    """Per-edge value at interval ending ``t`` for the map colouring."""
    s = edge_states[edge_states["t"] == t].set_index("edge")
    if mode == "rel_speed":
        limits = geo.set_index("edge")["speed_limit"]
        rel = (s["mean_speed"] / limits.reindex(s.index)).where(s["mean_veh"] > 0)
        return rel.clip(0, 1.5)
    col = {"halting": "mean_halt", "vehicles": "mean_veh"}[mode]
    return s[col]


def network_path(networks_dir: Path, network_id: str) -> str:
    return str(Path(networks_dir) / network_id / "network.net.xml")
