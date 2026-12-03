import pytest

from src.experiments.junction_signals import exclusive_merge_phases


def test_merge_approaches_are_never_green_together_and_have_clearance():
    result = exclusive_merge_phases({"main": [0, 1], "entry": [2]}, {"main": 35, "entry": 17})
    assert sum(result["durations"]) == 60
    for state in result["states"]:
        assert not ("G" in state[:2] and state[2] == "G")
    assert result["states"].count("rrr") == 2
    assert len([s for s in result["states"] if "y" in s]) == 2


def test_ambiguous_link_ownership_is_rejected():
    with pytest.raises(ValueError, match="one approach owner"):
        exclusive_merge_phases({"main": [0, 1], "entry": [1]}, {"main": 35, "entry": 17})
