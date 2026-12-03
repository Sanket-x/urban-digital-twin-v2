import numpy as np
import pandas as pd
import pytest

from src.experiments.common import ci95, paired_comparison
from src.metrics.extract import compare_metrics, compute_metrics, parse_statistics, parse_summary, parse_tripinfo

TRIPINFO = """<tripinfos>
<tripinfo id="v0" depart="0.00" departDelay="2.00" arrival="100.00" duration="100.00" routeLength="1000"
  waitingTime="5" timeLoss="20.00" rerouteNo="0" vaporized=""/>
<tripinfo id="v1" depart="10.00" departDelay="0.00" arrival="310.00" duration="300.00" routeLength="2000"
  waitingTime="50" timeLoss="100.00" rerouteNo="1" vaporized=""/>
<tripinfo id="v2" depart="50.00" departDelay="4.00" arrival="-1" duration="-1" routeLength="500"
  waitingTime="200" timeLoss="300.00" rerouteNo="0" vaporized=""/>
<tripinfo id="v4" depart="20.00" departDelay="0.00" arrival="80.00" duration="60.00" routeLength="400"
  waitingTime="30" timeLoss="40.00" rerouteNo="0" vaporized="traci"/>
</tripinfos>"""

SUMMARY = """<summary>
<step time="0.00" loaded="1" inserted="1" running="1" waiting="0" ended="0" arrived="0" halting="0" meanSpeed="10" meanWaitingTime="0" meanTravelTime="-1"/>
<step time="1.00" loaded="2" inserted="2" running="2" waiting="0" ended="0" arrived="0" halting="1" meanSpeed="6" meanWaitingTime="1" meanTravelTime="-1"/>
<step time="2.00" loaded="2" inserted="2" running="0" waiting="0" ended="2" arrived="2" halting="0" meanSpeed="-1" meanWaitingTime="0" meanTravelTime="5"/>
</summary>"""

STATS = """<statistics><vehicles loaded="4" inserted="3" running="1" waiting="0"/>
<teleports total="2" jam="1" yield="1" wrongLane="0"/></statistics>"""


@pytest.fixture
def parsed(tmp_path):
    (tmp_path / "t.xml").write_text(TRIPINFO)
    (tmp_path / "s.xml").write_text(SUMMARY)
    (tmp_path / "st.xml").write_text(STATS)
    return (parse_tripinfo(tmp_path / "t.xml"), parse_summary(tmp_path / "s.xml"),
            parse_statistics(tmp_path / "st.xml"))


def test_parsers(parsed):
    trips, summary, stats = parsed
    # v4 was removed by TraCI (stranded by a closure): it has an arrival time but did not finish
    assert list(trips["finished"]) == [True, True, False, False]
    assert len(summary) == 3
    assert stats["teleports.total"] == 2


def test_compute_metrics_hand_checked(parsed):
    trips, summary, stats = parsed
    demand = pd.DataFrame({"id": ["v0", "v1", "v2", "v3", "v4"], "depart": [0, 10, 50, 900, 20]})
    es = pd.DataFrame({"max_halt": [0, 3, 7]})
    m = compute_metrics(trips, summary, stats, es, loaded=5, demand=demand, demand_duration=300,
                        end_time=1000, stranded=1)
    assert m["trips_completed"] == 2                         # stranded v4 is not a completed trip
    assert m["stranded_trips"] == 1
    assert m["trips_unfinished"] == 2                        # v2 still driving + v3 never inserted
    assert m["trips_completed"] + m["trips_unfinished"] + m["stranded_trips"] == 5
    assert m["mean_travel_time_s"] == pytest.approx(200)
    assert m["median_travel_time_s"] == pytest.approx(200)
    # delay: timeLoss+departDelay = 22 + 100 + 304 + 40 (stranded v4), plus v3 never inserted: 100 s
    assert m["total_delay_veh_h"] == pytest.approx((22 + 100 + 304 + 40 + 100) / 3600)
    assert m["throughput_veh_h"] == pytest.approx(1 / (300 / 3600))   # only v0 arrived by t=300
    assert m["mean_network_speed_ms"] == pytest.approx(8)              # steps with running > 0
    assert m["max_halting_veh"] == 1
    assert m["max_edge_queue_veh"] == 7
    assert m["teleports"] == 2


def test_compare_metrics_direction():
    t = compare_metrics({"total_delay_veh_h": 10.0, "throughput_veh_h": 100.0},
                        {"total_delay_veh_h": 8.0, "throughput_veh_h": 90.0})
    d = t.set_index("key")
    assert d.at["total_delay_veh_h", "pct_change"] == pytest.approx(-20)
    assert bool(d.at["total_delay_veh_h", "improved"]) is True     # lower delay is better
    assert bool(d.at["throughput_veh_h", "improved"]) is False     # lower throughput is worse


def test_ci95_and_paired_comparison():
    lo, hi = ci95(np.array([1.0, 2.0, 3.0]))
    assert lo < 2.0 < hi
    df = pd.DataFrame({"g": ["x"] * 6, "arm": ["base"] * 3 + ["new"] * 3, "seed": [1, 2, 3] * 2,
                       "J": [10.0, 12.0, 11.0, 8.0, 10.0, 10.0]})
    r = paired_comparison(df, ["g"], "arm", "base", "J").iloc[0]
    assert r["mean_diff"] == pytest.approx(-5 / 3)
    assert r["wins"] == 3 and r["losses"] == 0
    assert r["diff_ci95_lo"] < r["mean_diff"] < r["diff_ci95_hi"]
