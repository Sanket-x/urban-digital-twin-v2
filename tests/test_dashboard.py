"""Dashboard smoke tests with Streamlit's AppTest (pages render without exceptions)."""
from pathlib import Path

import pytest

from tests.conftest import ROOT

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

PAGES = ["page_overview", "page_map", "page_scenario", "page_ai", "page_compare", "page_experiments"]
STUDY_NET = ROOT / "networks" / "greater_noida" / "network.net.xml"


def _script(tmp_path: Path, page: str) -> Path:
    p = tmp_path / f"run_{page}.py"
    p.write_text(f"import sys\nsys.path.insert(0, r'{ROOT}')\nfrom src.ui import {page}\n{page}.render()\n",
                 encoding="utf-8")
    return p


@pytest.mark.skipif(not STUDY_NET.exists(), reason="study network not built")
@pytest.mark.parametrize("page", PAGES)
def test_page_renders(tmp_path, page):
    at = AppTest.from_file(str(_script(tmp_path, page)), default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.title) == 1


@pytest.mark.skipif(not STUDY_NET.exists(), reason="study network not built")
def test_scenario_form_validation_blocks_bad_input(tmp_path):
    """Submitting a closure that ends before it starts is rejected before any simulation starts."""
    at = AppTest.from_file(str(_script(tmp_path, "page_scenario")), default_timeout=120)
    at.run()
    at.selectbox(key="preset").set_value("Peak hour + closure at Pari Chowk exit (no response)").run()
    at.number_input[2].set_value(30)      # start (min)
    at.number_input[3].set_value(20)      # end (min) < start
    at.button[0].click().run()
    assert not at.exception
    assert any("Invalid scenario" in e.value for e in at.error)


def test_app_entrypoint_imports():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "st.navigation" in src
