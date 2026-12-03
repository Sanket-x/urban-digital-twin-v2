"""Result wording that must not over-claim: the AI report's delay sentence and the Work Zone headline.
Pure functions, no simulation needed."""
import pytest

pytest.importorskip("fastapi")

from src.api.features import delay_finding, workzone_summary  # noqa: E402

ROW = {"scenario": 80.0, "baseline": 100.0, "pct": -20.0}


def test_lower_delay_from_removed_trips_is_not_called_an_improvement():
    text = delay_finding(ROW, {"stranded_trips": 40}, {"stranded_trips": 5})
    assert text.startswith("Total delay is -20 % against the reference (80.0 vs 100.0 vehicle-hours).")
    assert "not a real improvement" in text and "35 more trips" in text


def test_delay_sentence_without_extra_removals_has_no_caveat():
    assert "not a real improvement" not in delay_finding(ROW, {"stranded_trips": 5}, {"stranded_trips": 5})
    assert "not a real improvement" not in delay_finding(ROW, {}, None)
    # higher delay: removals do not hide anything, no caveat either
    worse = {"scenario": 120.0, "baseline": 100.0, "pct": 20.0}
    assert "not a real improvement" not in delay_finding(worse, {"stranded_trips": 40}, {"stranded_trips": 0})


def _best(total, dmax, n=2):
    return {"option": "work_day_with_diversion", "total_person_hours": total, "days_total": 30,
            "extra_delay_max": dmax, "n": n}


def test_workzone_positive_extra_delay():
    s = workzone_summary(_best(1234.4, 2.0))
    assert s == ("Least harmful option over the whole project: full closure + early diversion "
                 "(about 1,234 extra person-hours in 30 days).")


def test_workzone_negative_mean_with_disagreeing_seeds_is_noise():
    s = workzone_summary(_best(-275.0, 0.5))
    assert "within run-to-run noise" in s and "seeds disagree" in s
    assert "extra person-hours in" not in s


def test_workzone_negative_in_every_seed_is_not_a_saving():
    s = workzone_summary(_best(-500.0, -0.2, n=3))
    assert "In all 3 seed(s)" in s and "500 person-hours less" in s
    assert "not a saving caused by the works" in s


def test_workzone_no_options():
    assert workzone_summary(None) == ""
