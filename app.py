"""Streamlit dashboard for the AI Digital Twin for Urban Infrastructure.

Run with:  streamlit run app.py
"""
from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="Urban Digital Twin – Greater Noida", page_icon="🚦", layout="wide")

from src.ui import page_ai, page_compare, page_experiments, page_map, page_overview, page_scenario  # noqa: E402

pages = {
    "Digital twin": [
        st.Page(page_overview.render, title="Overview", icon="🏠", url_path="overview", default=True),
        st.Page(page_map.render, title="Network map", icon="🗺️", url_path="map"),
        st.Page(page_scenario.render, title="Scenario lab", icon="🧪", url_path="scenario"),
    ],
    "Analysis": [
        st.Page(page_ai.render, title="AI & optimisation", icon="🤖", url_path="ai"),
        st.Page(page_compare.render, title="Scenario comparison", icon="📊", url_path="compare"),
        st.Page(page_experiments.render, title="Experiments & reports", icon="📁", url_path="experiments"),
    ],
}
st.navigation(pages).run()
