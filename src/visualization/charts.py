"""Plotly charts built from actual run outputs (no synthetic placeholder data)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from src.metrics.extract import METRIC_INFO

PALETTE = ["#4c78a8", "#f58518", "#54a24b", "#e45756", "#72b7b2", "#b279a2", "#ff9da6", "#9d755d"]


def timeseries_figure(runs: dict[str, Path], column: str = "halting", title: str | None = None) -> go.Figure:
    labels = {"halting": "Halting vehicles (queue proxy)", "running": "Vehicles in network",
              "meanSpeed": "Mean speed of running vehicles (m/s)", "waiting": "Vehicles waiting for insertion"}
    fig = go.Figure()
    for i, (label, d) in enumerate(runs.items()):
        ts = pd.read_parquet(Path(d) / "timeseries.parquet")
        if column == "meanSpeed":
            ts = ts[ts["running"] > 0]
        fig.add_trace(go.Scatter(x=ts["time"] / 60, y=ts[column], mode="lines", name=label,
                                 line=dict(color=PALETTE[i % len(PALETTE)], width=2)))
    fig.update_layout(title=title or labels.get(column, column), xaxis_title="simulation time (min)",
                      yaxis_title=labels.get(column, column), height=360, margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", y=-0.25))
    return fig


def travel_time_figure(runs: dict[str, Path]) -> go.Figure:
    frames = []
    for label, d in runs.items():
        t = pd.read_parquet(Path(d) / "trips.parquet")
        t = t[t["finished"]]
        frames.append(pd.DataFrame({"run": label, "travel time (s)": t["duration"]}))
    df = pd.concat(frames, ignore_index=True)
    fig = px.box(df, x="run", y="travel time (s)", color="run", points=False, color_discrete_sequence=PALETTE)
    fig.update_layout(height=360, showlegend=False, margin=dict(l=10, r=10, t=40, b=10),
                      title="Travel-time distribution of completed trips")
    return fig


def metric_bars(table: pd.DataFrame, keys: list[str]) -> go.Figure:
    """Bar chart of selected metrics for several runs (``table``: index=run label)."""
    fig = go.Figure()
    for i, k in enumerate(keys):
        label, unit, _ = METRIC_INFO.get(k, (k, "", ""))
        fig.add_trace(go.Bar(name=f"{label} ({unit})", x=table.index, y=table[k],
                             marker_color=PALETTE[i % len(PALETTE)]))
    fig.update_layout(barmode="group", height=360, margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", y=-0.25))
    return fig


def ci_bar_figure(summary: pd.DataFrame, x: str, color: str, title: str, y_title: str) -> go.Figure:
    """Mean with 95 % CI error bars from a summarize() table."""
    fig = go.Figure()
    for i, (name, g) in enumerate(summary.groupby(color, sort=False)):
        fig.add_trace(go.Bar(name=str(name), x=g[x], y=g["mean"],
                             error_y=dict(type="data", symmetric=False, array=g["ci95_hi"] - g["mean"],
                                          arrayminus=g["mean"] - g["ci95_lo"]),
                             marker_color=PALETTE[i % len(PALETTE)]))
    fig.update_layout(barmode="group", title=title, yaxis_title=y_title, height=380,
                      margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=-0.2))
    return fig
