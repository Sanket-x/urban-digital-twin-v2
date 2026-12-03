from types import SimpleNamespace

from src.experiments.route_quality import legal_fastest_paths


def sample_network(shortcut_allowed):
    ends = {"entry": ("A", "B"), "detour_out": ("B", "C"), "detour_back": ("C", "B"), "exit": ("B", "D")}
    successors = {"entry": ["detour_out"], "detour_out": ["detour_back"], "detour_back": ["exit"], "exit": []}
    if shortcut_allowed:
        successors["entry"].append("exit")
    edges = {}
    for ident, (start, end) in ends.items():
        edges[ident] = SimpleNamespace(
            getID=lambda i=ident: i, allows=lambda _: True, getLength=lambda: 10., getSpeed=lambda: 10.,
            getFromNode=lambda n=start: SimpleNamespace(getID=lambda: n),
            getToNode=lambda n=end: SimpleNamespace(getID=lambda: n),
            getOutgoing=lambda i=ident: [edges[s] for s in successors[i]])
    return SimpleNamespace(getEdges=lambda: list(edges.values()), getEdge=lambda i: edges[i])


def test_shortening_preserves_exact_endpoint_roads_and_removes_avoidable_detour():
    repaired, audit = legal_fastest_paths(sample_network(True), ["entry detour_out detour_back exit"])
    assert repaired == ["entry exit"]
    assert audit[0]["node_cycle"]
    assert audit[0]["detour_ratio"] == 2


def test_shortening_cannot_invent_a_prohibited_turn():
    original = "entry detour_out detour_back exit"
    repaired, audit = legal_fastest_paths(sample_network(False), [original])
    assert repaired == [original]
    assert audit[0]["detour_ratio"] == 1
