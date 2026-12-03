import xml.etree.ElementTree as ET

import pytest

from src.data.osm import clip_osm, osm_tag_summary
from tests.conftest import requires_sumo

OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6">
 <node id="1" lat="0.5" lon="0.5"/>
 <node id="2" lat="0.6" lon="0.6"/>
 <node id="3" lat="2.0" lon="2.0"/>
 <node id="4" lat="0.7" lon="0.7"/>
 <node id="5" lat="0.8" lon="0.8"/>
 <node id="6" lat="0.9" lon="0.9"><tag k="highway" v="traffic_signals"/></node>
 <way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="5"/>
   <tag k="highway" v="tertiary"/><tag k="lanes" v="2"/></way>
 <way id="11"><nd ref="5"/><nd ref="6"/><tag k="highway" v="footway"/></way>
 <way id="12"><nd ref="1"/><nd ref="3"/><tag k="highway" v="secondary"/></way>
 <relation id="99"><member type="way" ref="10" role="from"/><member type="node" ref="2" role="via"/>
   <member type="way" ref="12" role="to"/><tag k="type" v="restriction"/></relation>
</osm>"""


def test_clip_splits_ways_at_boundary(tmp_path):
    src = tmp_path / "in.osm"
    src.write_text(OSM, encoding="utf-8")
    out = tmp_path / "out.osm"
    stats = clip_osm(src, out, (0.0, 0.0, 1.0, 1.0), highway_types=("tertiary", "secondary"))
    root = ET.parse(out).getroot()
    ways = {w.get("id"): [n.get("ref") for n in w.findall("nd")] for w in root.iter("way")}
    # way 10 leaves the box at node 3 -> two runs: (1,2) and (4,5)
    assert ways["10"] == ["1", "2"]
    assert ways["10001"] == ["4", "5"]
    assert "11" not in ways                                  # footway filtered out
    assert "12" not in ways                                  # only one node inside -> dropped
    assert stats["ways_split"] == 1
    assert stats["restrictions_out"] == 0                    # member way 12 was removed
    node_ids = {n.get("id") for n in root.iter("node")}
    assert "3" not in node_ids


def test_tag_summary(tmp_path):
    src = tmp_path / "in.osm"
    src.write_text(OSM, encoding="utf-8")
    s = osm_tag_summary(src)
    assert s["road_ways"] == 3
    assert s["traffic_signal_nodes"] == 1
    assert s["tag_coverage"]["lanes"] == pytest.approx(1 / 3)


@requires_sumo
def test_grid_network_valid(grid_cfg):
    from src.data.network import validate_network

    rep = validate_network(grid_cfg.network_dir("grid_demo") / "network.net.xml")
    assert rep["edges"] > 20 and rep["traffic_lights"] > 0
    assert rep["strongly_connected_share"] == 1.0


def test_validate_missing_network(tmp_path):
    from src.data.network import validate_network

    with pytest.raises(FileNotFoundError):
        validate_network(tmp_path / "missing.net.xml")


@requires_sumo
def test_study_network_signal_rule():
    """The committed study network satisfies the documented signal rule."""
    from src.config import load_config
    from src.data.network import _read_net, green_phase_count, trivial_signal_junctions

    cfg = load_config()
    p = cfg.network_dir(cfg.study_area.id) / "network.net.xml"
    if not p.exists():
        pytest.skip("study network not built")
    net = _read_net(p)
    assert trivial_signal_junctions(net) == []
    roundabout_nodes = {n for r in net.getRoundabouts() for n in r.getNodes()}
    for tls in net.getTrafficLights():
        prog = next(iter(tls.getPrograms().values()))
        assert green_phase_count(prog) >= 2
        nodes = {c[0].getEdge().getToNode().getID() for c in tls.getConnections()}
        assert not nodes & roundabout_nodes
