import numpy as np
import pandas as pd
import pytest

from scripts.madrid_structural_retry import ambiguous_roads
from src.experiments.movement_counts import route_measurements


def test_turn_counter_requires_contiguous_passage_and_counts_repeated_visits():
    paths = ["a b c", "a b d", "a x b c", "a b c a b c", "b c"]
    measured = route_measurements(paths, [("a",), ("a", "b", "c"), ("a", "b", "d")])
    np.testing.assert_array_equal(measured.toarray(), [[1, 1, 1, 2, 0], [1, 0, 0, 2, 0], [0, 1, 0, 0, 0]])


def test_duplicate_counter_definitions_remain_separate_observations():
    a = route_measurements(["a b", "a c"], [("a", "b"), ("a", "b")])
    np.testing.assert_array_equal(a.toarray(), [[1, 0], [1, 0]])
    with pytest.raises(ValueError):
        route_measurements(["a"], [()])


def test_ambiguous_counter_audit_uses_metadata_not_counts():
    data = pd.DataFrame({"edge": ["a", "b", "c", "d"], "nombre": ["GIRO IZQUIERDA", "giro a calle", None, "S-N"],
                         "count": [1., 2., 3., 4.]})
    assert ambiguous_roads(data) == {"a", "b"}
    data["count"] = [100000, -999, float("nan"), 0]
    assert ambiguous_roads(data) == {"a", "b"}
