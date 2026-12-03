"""Signal experiments must not change phase safety states or learn from held-out counts."""
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

from scripts.madrid_calibration_search import rebalance_plan


def test_rebalance_preserves_clearance_and_green_budget(tmp_path):
    net = tmp_path / "net.xml"
    net.write_text('<net><connection tl="j" linkIndex="0" from="a"/>'
                   '<connection tl="j" linkIndex="1" from="b"/></net>')
    base = tmp_path / "base.xml"
    base.write_text('<additional><tlLogic id="j" programID="base" type="actuated" offset="0">'
                    '<phase duration="20" state="Gr" minDur="5" maxDur="60"/>'
                    '<phase duration="3" state="yr"/>'
                    '<phase duration="20" state="rG" minDur="5" maxDur="60"/>'
                    '<phase duration="3" state="ry"/></tlLogic></additional>')
    calib = pd.DataFrame({"edge": ["a", "b"], "observed_vph": [150, 100],
                          "simulated_vph": [100, 100], "set": "calibration"})
    output = tmp_path / "plan.xml"
    assert rebalance_plan(net, base, calib, 1, output) == 1
    phases = list(ET.parse(output).getroot().iter("phase"))
    assert [p.get("state") for p in phases] == ["Gr", "yr", "rG", "ry"]
    assert phases[1].attrib == {"duration": "3", "state": "yr"}
    assert phases[3].attrib == {"duration": "3", "state": "ry"}
    assert sum(int(p.get("duration")) for p in phases) == 46
    assert int(phases[0].get("duration")) > 20
    assert all(int(p.get("duration")) >= int(p.get("minDur", 0)) for p in phases)
    assert int(phases[0].get("maxDur")) > int(phases[2].get("maxDur"))
    calib.loc[0, "set"] = "validation"
    with pytest.raises(ValueError, match="Only calibration"):
        rebalance_plan(net, base, calib, 1, output)


def test_incompatible_time_step_is_rejected_before_simulating(tmp_path):
    from scripts.madrid_micro_timestep import run_case

    with pytest.raises(ValueError, match="tau"):
        run_case({"tau": 0.7, "step_length": 1.0}, tmp_path)


def test_report_rejects_stale_evidence(tmp_path, monkeypatch):
    import json

    from scripts import madrid_evidence_report as report
    from src.experiments.madrid_validation import sha256

    monkeypatch.setattr(report, "ROOT", tmp_path)
    data = tmp_path / "counts.bin"
    data.write_bytes(b"original")
    evidence = tmp_path / "evidence.json"
    evidence.write_text(json.dumps({"inputs": {"counts.bin": sha256(data)}}))
    assert report.verified_json(evidence)["inputs"]
    data.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Stale"):
        report.verified_json(evidence)
