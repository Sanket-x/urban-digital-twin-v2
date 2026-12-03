# Results and interpretation

All numbers come from `reports/tables/*.csv`, written by the experiment code (`python cli.py experiment ...`);
figures are in `reports/figures/` (`python cli.py report`). **Traffic demand is synthetic**: every result describes
the behaviour of the simulation model of the Greater Noida network under the stated assumptions, not observed
traffic. "J" is the objective (total delay in veh·h + 300 s per teleport, see `METHODOLOGY.md` §3). "Paired" means
same random seed for both arms; CIs are 95 % t-intervals of the paired differences; Wilcoxon p = 0.002 is the
smallest attainable value with 10 pairs.

## Summary: answer to the research question

> *Can simulation-driven AI and optimisation methods reduce traffic delay or improve network performance compared
> with a clearly defined baseline under controlled urban traffic scenarios?*

| Hypothesis | Verdict | Key evidence (held-out data) |
|---|---|---|
| H1 – ML forecasts congestion better than simple baselines | **Supported (modestly), on simulated data** | MAE 0.063 vs 0.084 persistence (−25 %) and 0.066 historical average (−4 %); R² 0.67 vs 0.41/0.62; calibrated 80 % intervals (80.5 % coverage). Not better than the historical average on rows where speed changes (0.121 vs 0.118) |
| H2 – Simulation-based signal optimisation (CEM) reduces delay | **Not supported against strong baselines** | CEM beat the default plan at low/medium demand (−14 %, 10/10 seeds) but at peak gridlocked on 2/10 seeds (mean +73 %); a robust variant also gridlocked on 2/10 fresh seeds. Classical **actuated control** reduced peak J by 33 % (10/10) and was never beaten |
| H3 – Tuned congestion-aware rerouting reduces delay after a closure | **Rejected as a general policy; site-dependent** | No dynamic setting beat "no response" on average across training runs (best ratio 1.21). On test seeds it mostly increased delay and gridlock, e.g. +207 % at the severe site at peak (0/10) |
| H3b – ML-predictive costs improve rerouting | **Partly supported** | At the moderate site, predictive rerouting cut J vs no response by 5.2 % (medium) and 23.5 % (peak), 10/10 seeds each; vs measured-cost rerouting −21 % at peak (9/10, Wilcoxon p = 0.006, t-CI crosses 0). Harmful at the severe site |

The answer is therefore **"yes, in specific, well-characterised situations, and no as a blanket claim"**. The
most reliable improvements came from classical adaptive control and from forecast-informed rerouting at a site
with a short detour. Black-box optimisation tuned on few random seeds repeatedly produced plans/policies that
looked good in training and **failed by gridlock on unseen seeds**, which is the most important methodological
finding of the project.

---

## E0 – Baseline characterisation (default signals, no incident, test seeds 11–20)

| Level | Demand | Total delay (veh·h) | Mean travel time (s) | Throughput (veh/h) | Mean halting veh | Teleports |
|---|---|---|---|---|---|---|
| low | 1,000 veh/h | 14.9 [14.5, 15.3] | 413 | 887 | 3.4 | 0.1 |
| medium | 2,000 veh/h | 35.9 [34.4, 37.4] | 423 | 1,770 | 8.2 | 0.2 |
| peak | 2,750 veh/h (peaked) | 70.1 [63.8, 76.4] | 450 | 2,480 | 21.2 | 0.5 |

Demand sweep (`E0_demand_sweep.png`): delay grows smoothly to 54 veh·h at 2,500 veh/h and 70 at 2,750, then the
network becomes **unstable**: at 3,000 veh/h the mean is 133 veh·h with SD 97 (2 of 10 seeds gridlocked), at
3,500 veh/h 268 veh·h. "Peak" was placed just below this onset of stochastic breakdown.

## E1 – Short-term congestion forecasting

Task: mean relative speed over the next 5 minutes for every occupied edge. Data: 35 simulation runs; 241,652
training, 67,453 validation and 144,524 test rows; test runs use unseen seeds **and unseen closure locations**.

| Model (test) | MAE | RMSE | R² | macro-F1 | MAE where speed changes ≥ 0.1 (n = 39,066) | MAE ≤ 2 hops from a closure (n = 309) |
|---|---|---|---|---|---|---|
| persistence (last 5 min) | 0.0839 | 0.1318 | 0.409 | 0.711 | 0.1996 | 0.1002 |
| historical average | 0.0656 | 0.1059 | 0.618 | 0.700 | **0.1181** | 0.1018 |
| ridge | 0.0742 | 0.1123 | 0.570 | 0.663 | 0.1501 | 0.1136 |
| random forest | 0.0633 | 0.0988 | 0.667 | 0.734 | 0.1222 | 0.0886 |
| **hist. gradient boosting (selected on validation)** | **0.0627** | **0.0981** | **0.672** | **0.746** | 0.1210 | **0.0856** |

- 80 % prediction interval (quantile boosting): **80.5 % empirical coverage**, mean width 0.20.
- Most important features (permutation): approach to a signal (0.026), last-5-minute relative speed (0.015),
  edge length (0.010), betweenness (0.007), approach to a roundabout (0.003): the model mostly learns
  *where* congestion forms (junction approaches) plus recent state.
- **Design iteration (reported):** v1 predicted a single 1-minute interval at t+5. On test that gave MAE 0.0828
  (GBM) vs 0.0826 (historical) vs 0.1392 (persistence), R² 0.43; the target was mostly noise and the model only
  tied the historical average. The target was changed to the 5-minute mean on the basis of validation behaviour
  (`reports/tables/E1_ml_metrics_v1_single_interval_target.csv`).
- Limitation: all data are simulated from synthetic demand; no claim about real Greater Noida traffic.

## E2 – Signal timing (10 signals; CEM: 31 variables, 384 simulations, training seeds 1–3)

Held-out seeds 11–20, objective J (veh·h), mean:

| Plan | low | medium | peak (SD) |
|---|---|---|---|
| default (netconvert, 90 s) | 14.9 | 35.9 | 70.2 (8.8) |
| Webster | 11.7 | 28.0 | 49.0 (6.9) |
| **actuated** | **11.3** | **27.7** | **46.9 (5.2)** |
| CEM (cycle 61 s) | 12.9 | 31.0 | 123.2 (150.3) |

Paired vs default: actuated −24.1 % / −22.7 % / **−32.8 %**, Webster −21.6 % / −22.0 % / −29.5 % (all 10/10
seeds); CEM −13.8 % / −13.8 % (10/10) at low/medium but **+73 % at peak** (8 seeds better, 2 gridlocked at 386
and 429 veh·h with 69–94 teleports). Paired vs actuated, CEM was worse on every seed at every level; Webster was
statistically indistinguishable from actuated at medium and peak.

**Why it failed** (`E2_signal_per_seed_peak.png`): the optimiser shortened the common cycle to 61 s with almost
equal splits. That minimises delay when traffic is smooth but leaves no capacity margin; in roughly one run in
five a queue spills back and the network locks up. None of the 3 training seeds happened to contain such a
breakdown, so a mean-delay objective could not "see" the risk.

### E2b – Robust CEM (post-hoc, fresh seeds 21–30)

6 training seeds, 1,800 s teleport penalty, warm start from Webster (576 simulations). All plans re-evaluated on
**never-used seeds 21–30**:

| Plan | low | medium | peak | peak gridlock seeds |
|---|---|---|---|---|
| default | 14.7 | 34.7 | 65.9 | 0 |
| Webster | 11.5 | 27.5 | 46.2 | 0 |
| **actuated** | **11.1** | **27.1** | **46.1** | 0 |
| CEM (E2) | 12.6 | 30.6 | 62.5 | 1 |
| robust CEM (cycle 40 s) | 11.9 | 29.0 | 119.0 | 2 (585 and 220 veh·h) |

The robust variant improved low/medium (−16.5 % vs default at medium, 10/10) but drove the cycle to its 40 s lower
bound and **still gridlocked on 2/10 peak seeds**; its training runs again contained no breakdown. Conclusion: for
fixed-time plans on this network, minimising average delay over a handful of seeds is not a safe design
procedure; adaptive (actuated) control is the robust choice. Future work: chance-constrained objectives,
many more seeds, or optimising actuated-controller parameters instead of fixed splits. No further iterations
were run on the test seeds, to avoid test-set fishing.

## E3 – Incident response (closures 10–40 min; 3 sites × 2 demand levels × 10 test seeds)

**Closure impact** (baseline "none" vs no incident, extra J, veh·h): mild 4.6 (medium) / 27.3 (peak, very wide CI);
moderate 3.2 / 21.5; **severe 15.7 / 89.0**. Shortest free-flow detours: mild 0.9 km, moderate 2.5 km, severe
(secondary road leaving the Pari Chowk roundabout) **6.7 km**.

**Tuning** (training seeds): of 24 congestion-aware settings none beat "no response" on average across sites; the
least-bad (compliance 0.75, period 180 s, min gain 0.1) had mean ratio 1.21 and worst 2.60.

**Paired results vs "none"** (mean % change of J, wins/10; bold = CI excludes 0):

| Site / demand | Broadcast | Congestion-aware | ML-predictive | Contingency plan |
|---|---|---|---|---|
| mild / medium | +0.3 % (3) | −0.3 % (9) | −1.2 % (7) | +4.1 % (7) |
| mild / peak | −5.7 % (5) | +85.8 % (5) | −0.6 %* (9) | +79.6 % (6) |
| moderate / medium | −0.7 % (7) | −1.8 % (7) | **−5.2 % (10)** | −0.6 % (7) |
| moderate / peak | −0.0 % (5) | +22.3 % (7) | **−23.5 % (10)** | +70.5 % (6) |
| severe / medium | **−10.3 % (9)** | +66.1 % (2) | +93.0 % (4) | **−10.3 % (9)** (= broadcast) |
| severe / peak | **+105 % (5)** | **+207 % (0)** | **+189 % (0)** | 0 (= none) |

\* mean of per-seed % changes; the mean absolute difference is +14.5 veh·h because one seed gridlocked.

Gridlock indicator at the severe site at peak (mean teleports / unfinished trips): none 6.2 / 33,
broadcast 74 / 275, congestion-aware 118 / 455, predictive 109 / 352.

**Interpretation**
1. **Detour length decides.** Where a short alternative exists (moderate site, 2.5 km), forecast-informed
   rerouting of 75 % of vehicles every 3 minutes reduced peak delay by about a quarter on every seed. At the Pari Chowk
   exit (6.7 km detour through several roundabouts) every rerouting strategy pushed traffic into the roundabout
   network and caused gridlock; leaving drivers queued at the closure effectively *metered* demand and was best.
2. **Forecasts beat current measurements for routing** at the moderate site (−21 % vs congestion-aware at peak,
   9/10 seeds), consistent with avoiding "chasing" momentary queues (route flapping). Elsewhere the difference was
   not significant.
3. **Contingency plans chosen on 3 training seeds were unreliable**: for mild/moderate at peak the selected
   dynamic settings produced gridlock outliers on test seeds (6/4 wins). Only the severe-site choices (broadcast at
   medium, do nothing at peak) were right, the same small-sample, heavy-tail problem as in E2.

## Computational cost

| Item | Value |
|---|---|
| One 1-h peak simulation (libsumo, single process) | ≈ 4–9 s |
| Throughput with 8 workers | ≈ 8 runs per 11 s (medium demand) |
| E1 dataset + training | ≈ 1 min (35 runs) + 30 s training |
| E2 CEM / E2b robust CEM | 384 / 576 simulations, ≈ 12 / 20 min |
| E3 tuning + evaluation | ≈ 760 simulations, ≈ 30 min |
| Total stored runs | ≈ 1,800 |

Two engineering issues dominated early runtimes and were fixed: a Windows DLL clash silently forced the ~10×
slower TraCI interface (see `METHODOLOGY.md` §6), and laptop sleep paused one experiment for ~8 h (no effect on
results; runs are deterministic and cached).

## Failures and caveats (summary)

- CEM and robust CEM: gridlock on unseen seeds; never better than actuated control.
- Congestion-aware rerouting: harmful on average; gridlock at the severe site.
- Site-specific plans selected on 3 seeds: unreliable.
- ML: modest gain over historical averages; no gain on changing rows; small sample near closures (n = 309).
- A metric-accounting bug (stranded vehicles counted as completed) was found during E3 and fixed; affected runs
  were recomputed from stored trip records (`python cli.py repair-metrics`). Delay and J were never affected.
- Everything rests on synthetic demand, inferred signals and a passenger-car-only fleet.

---

# Version 2 results

Version 2 adds a mixed Indian fleet (two-wheelers, cars, autos, buses, trucks; sub-lane model), a 24-hour
day, weather, events, demand policies, adaptive signal control, ambulance pre-emption and several planning
tools (design: `METHODOLOGY.md` §4, features: `FEATURES_V2.md`). The rules are unchanged: tuning on training
seeds 1–3, evaluation on held-out seeds 11–20, paired comparisons, failures reported. **Demand, fleet shares,
event sizes and policy compliance are assumptions**, so every number below describes the model, not observed
Greater Noida traffic.

## Version-2 summary

| Question | Answer (held-out seeds, paired) |
|---|---|
| E0b – Where does the mixed fleet break down? | 3,500 veh/h: no breakdown (0/10); 4,000 veh/h: 3/10 seeds break down. Peak set to **3,600 veh/h** |
| E4 – Is max-pressure control better than fixed plans? | Medium demand: **−19 % delay, 10/10 seeds**. Peak: 9/10 seeds better but one gridlock, mean **+36 % (not significant)**. Actuated control stays best (−33 % at peak) |
| E5 – Does a green corridor help ambulances? | **−6.2 % travel time on the longest route (10/10, −50 s)**; −1.9 % to −3.0 % on the three shorter routes (not significant). Other traffic's delay unchanged |
| E7 – How much does weather add? | Peak delay **+24 % heavy rain, +17 % fog** (10/10); light rain +2.6 % (n.s.). Medium: +11 %, +10 %, +4.8 % (all 10/10) |
| E8 – What if everyone takes the detour? | Moderate site at peak: sending **50–75 %** of drivers to the detour cuts delay **11–16 %**; sending **100 %** has mean **+22 %** (n.s., one gridlock). Severe site: any share makes it **3–10× worse** |
| E9 – Odd-even and bus shift | Odd-even (30 % fewer car trips): **−31 % delay, −17 % CO₂**; 20 % of car trips to buses: **−20 % delay, −9.5 % CO₂** (10/10 each; optimistic, see caveat) |
| E1b – Forecast 15 and 30 min ahead | ML beats "no change" at every horizon (MAE −25 % / −24 % / −32 % at 5 / 15 / 30 min) but **not the historical average from 15 min on** (0.063 vs 0.063; 0.069 vs 0.066). It catches more jams than the historical average (61 % vs 56 % at 15 min) |
| E6 – How many sensors does the twin need? | **Negative result:** with synthetic demand the twin is no better than knowing each road's usual speed (MAE 0.092 vs 0.092), for 5 to 80 sensors. The question needs real day-to-day variation |
| E10 – Incident playbook (exploratory, 3 seeds) | Sensor-actuated signals were best for 7 of 12 roads; congestion-aware rerouting was never best (worst on 10 of 12). On 2 roads "do nothing" looked best only because it abandoned 80–130 more trips |

## E0b – Mixed-traffic capacity sweep (india_mixed, peaked hour, seeds 11–20)

| Demand (veh/h) | Total delay (veh·h), mean [95 % CI] | Breakdown runs (≥ 10 teleports) |
|---|---|---|
| 2,500 | 46.3 [44.4, 48.2] | 0/10 |
| 3,000 | 67.3 [61.9, 72.7] | 0/10 |
| 3,500 | 101.1 [93.7, 108.6] | 0/10 |
| 4,000 | 262.0 [105.7, 418.4] | 3/10 |
| 4,500 | 484.9 [341.4, 628.4] | 8/10 |
| 5,000+ | 723–1,784 | 8–10/10 |

Breakdown starts at 4,000 veh/h, so the mixed peak was set about 10 % lower, at 3,600 veh/h (same rule as E0 for
cars). Vehicles per hour are not comparable with the car-only E0 numbers: a two-wheeler uses much less road.
The fleet shares (45 % two-wheelers, 35 % cars, 10 % autos, 3 % buses, 7 % trucks) and the driver parameters
are assumptions, not calibrated (`FIELD_SURVEY_GUIDE.md` describes how to calibrate them).

## E4 – Max-pressure adaptive control

**Tuning (training seeds 1–3, peak).** 36 settings of minimum green, decision period and switching threshold.
The default (7 s minimum green, decision every second) gridlocked; the best setting was 15 s minimum green,
1 s period, no threshold: mean J 46.8 vs 60.8 for the default rule.

**Evaluation (test seeds 11–20, total delay veh·h, paired against the default fixed plan):**

| Demand | Plan | Default | Plan | Change | Wins/losses |
|---|---|---|---|---|---|
| medium | Webster | 35.9 | 28.0 | −22.0 % | 10/0 |
| medium | actuated | 35.9 | 27.7 | −22.7 % | 10/0 |
| medium | **max-pressure** | 35.9 | 29.0 | **−19.3 %** | 10/0 |
| peak | Webster | 70.2 | 49.0 | −29.5 % | 10/0 |
| peak | actuated | 70.2 | 46.9 | −32.8 % | 10/0 |
| peak | **max-pressure** | 70.2 | 93.2 | **+35.7 %** (t-test p = 0.60) | 9/1 |

Max-pressure beat the fixed plan on 19 of 20 test runs, but on one peak seed it gridlocked, which outweighed
all the gains in the mean. Against actuated control it lost on 8/10 (medium) and 9/10 (peak) seeds. Possible
causes are that max-pressure needs signals at every junction (the network has 10), and that the inferred signal
phases do not have the protected movements the method assumes. **Conclusion:** a textbook adaptive method
works in the normal case but is less robust than simple actuated control on this network, the same pattern as
CEM in E2.

## E5 – Ambulance green corridor (peak, ambulance leaves at minute 25)

Four hospital trips that pass at least two signals, 10 test seeds each, pre-emption on vs off. "Hospital" is the
OSM tag; one of the four destinations is a naturopathy institute tagged as a hospital.

| Destination | Route | Free-flow time | Without corridor | With corridor | Change | Wins/losses | Signals pre-empted |
|---|---|---|---|---|---|---|---|
| Bakson Hospital | 6.6 km | 586 s | 808 s | 758 s | **−6.2 %** (p = 0.001) | 10/0 | 4 |
| Kailash Hospital | 4.5 km | 393 s | 463 s | 452 s | −2.3 % (t-test p = 0.057) | 6/1 | 2 |
| Kailash Institute | 5.3 km | 461 s | 598 s | 581 s | −3.0 % (p = 0.065) | 6/1 | 2 |
| Nimt Hospital | 4.4 km | 389 s | 458 s | 448 s | −1.9 % (p = 0.074) | 5/0 | 1 |

Total delay of all other traffic did not change significantly on any route (−0.5 % to +3.4 %, all p > 0.2).
Most of the ambulance's lost time is in queues, not at red lights, so a green light alone recovers only part of
it; the gain grows with the number of signals on the route.

**Failure found and fixed.** The first version greened only the ambulance's own movement. Vehicles queued in
front of it that wanted to turn then had red, and the ambulance was stuck behind them: corridor runs were
3–5× slower and total delay rose about 550 %. The fixed version greens the whole approach (maximum hold 45 s)
and the experiment was re-run; the faulty runs stay in the registry (`METHODOLOGY.md` §5).

## E7 – Weather (published speed/capacity factors, calibrated at a test signal)

Paired against clear weather, 10 test seeds; mixed fleet.

| Demand | Weather | Total delay | Mean trip time | CO₂ | Wins/losses (delay, worse = loss) |
|---|---|---|---|---|---|
| medium | light rain | +4.8 % | +3.4 % | +1.1 % | 0/10 |
| medium | heavy rain | +11.2 % | +7.2 % | +1.9 % | 0/10 |
| medium | fog | +10.0 % | +6.1 % | +1.8 % | 0/10 |
| peak | light rain | +2.6 % (n.s., p = 0.38) | +3.0 % | +0.9 % (n.s.) | 3/7 |
| peak | heavy rain | **+24.0 %** | +10.1 % | +4.1 % | 0/10 |
| peak | fog | **+17.4 %** | +7.9 % | +3.1 % | 0/10 |

The factors are US freeway values (HCM 2010, FHWA/SHRP 2) transferred to urban arterials (stated
approximation). Heavy rain reduces capacity at the test signal by 14.2 % after calibration; the network effect
at peak is larger (+24 % delay) because queues grow non-linearly near capacity. Waterlogging (roads closed or
slowed by flooding) is a separate disruption type and not part of these factors.

## E8 – Detour overload: what if everyone takes the detour?

Closure 10–40 min at the three E3 sites. A share of affected drivers is sent to the best detour as soon as the
road closes; the rest find out when they arrive. Total delay, paired against 0 % sent, 10 test seeds.

| Site | Demand | 25 % | 50 % | 75 % | 100 % |
|---|---|---|---|---|---|
| mild | medium | −0.9 % | −0.5 % | −0.1 % | −0.5 % (all n.s.) |
| mild | peak | −5.5 % | −8.1 % | −8.0 % | −7.5 % (all n.s.; one 0 % run broke down) |
| moderate | medium | −0.7 % | −0.9 % | +1.8 % | −1.1 % (all n.s.) |
| moderate | peak | −4.2 % (8/2) | **−10.7 % (10/0)** | **−15.9 % (9/1)** | +21.5 % (n.s., 8/2; two runs broke down) |
| severe | medium | +15 % | +389 % | +748 % | +920 % (all 0/10) |
| severe | peak | +212 % | +369 % | +536 % | +626 % (all 0/10) |

**Answer to the question.** Where a usable detour exists (moderate site), sending some but not all drivers is
best: 75 % gave the largest mean gain, while 100 % made the detour itself the bottleneck and two of ten runs
broke down (98 and 21 teleports). Where the detour is long and already loaded (severe site), every share is much worse than
letting drivers find their own way. This is why the Detour Advisor recommends a split and always tests it on
several seeds.

## E9 – Demand policies (mixed fleet, peak hour)

| Policy | Total delay | Mean trip time | CO₂ | Wins/losses |
|---|---|---|---|---|
| Odd-even (30 % fewer car trips) | 115.4 → 78.1 veh·h (**−31.0 %**) | −5.7 % | 2,268 → 1,875 kg (**−17.3 %**) | 10/0 |
| 20 % of car trips moved to buses | 115.4 → 90.3 veh·h (**−20.2 %**) | −3.7 % | −9.5 % | 10/0 |

**Caveat (optimistic).** Removed car trips are assumed to disappear. In reality some people would switch to
two-wheelers, autos or other times, and some cars are exempt (CNG, women drivers, emergency services), so the
real effect would be smaller. Bus shift assumes 40 passengers per added bus and no extra waiting time for the
people who switch. Policy compliance is an assumption.

## E1b – Forecast horizons (E1 runs, held-out test runs)

Target at every horizon: the mean speed ratio in the 5 minutes that end *h* minutes ahead (for 5 min this is the
E1 target). All three horizons are scored on the same 97,011 test rows, so they are comparable. One
gradient-boosting model per horizon with the E1 features; no tuning on test runs.

| Horizon | ML (gradient boosting) MAE | Historical average | Persistence ("no change") | ML jam recall / precision | Historical jam recall / precision |
|---|---|---|---|---|---|
| 5 min | **0.060** | 0.062 | 0.081 | 69 % / 86 % | 58 % / 89 % |
| 15 min | 0.063 | **0.063** | 0.084 | 61 % / 84 % | 56 % / 89 % |
| 30 min | 0.069 | **0.066** | 0.101 | 60 % / 79 % | 49 % / 90 % |

A jam is a speed ratio below 0.4. The ML model beats "no change" by a wide margin at every horizon. From 15
minutes on it is no better than the historical average on average error (worse at 30 min), because in a
synthetic day the usual pattern dominates. Its remaining advantage is early warning: it catches 5–11
percentage points more jams than the historical average, at slightly lower precision. The Live Twin shows
the 5, 15 and 30-minute models.

**Correction.** A first version of this experiment used the mean over the *whole* horizon as the target and
scored each horizon on different rows. Its error appeared to *fall* with the horizon (0.063 → 0.043 → 0.036),
which is a smoothing artefact, not better forecasting. It was replaced by the design above before reporting.

## E6 – Sensor study ("shadow twin")

The E1 runs play "reality"; the twin sees only K sensor roads and estimates the current speed ratio of every
other road (gradient boosting on the readings of the 3 nearest sensors, network-wide sensor statistics and
road attributes). Random placement: mean of 3 draws.

| Sensors | Twin MAE (random / busiest / coverage) | No sensors: each road's usual speed | Copy nearest sensor (best) | Twin jam recall (coverage) | No-sensor jam recall |
|---|---|---|---|---|---|
| 5 | 0.093 / 0.092 / 0.092 | 0.092–0.093 | 0.171 | 47 % | 43 % |
| 10 | 0.093 / 0.092 / 0.092 | 0.091–0.093 | 0.165 | 52 % | 44 % |
| 20 | 0.092 / 0.092 / 0.092 | 0.092–0.094 | 0.146 | 53 % | 44 % |
| 40 | 0.093 / 0.094 / 0.092 | 0.093–0.095 | 0.158 | 55 % | 47 % |
| 80 | 0.092 / 0.097 / 0.095 | 0.093–0.099 | 0.141 | 55 % | 54 % |

**Negative result.** The twin is no better than the no-sensor baseline on average error, and more sensors do
not help. Near closures (roads within 2 links of a closed road; only 210–309 test rows) the twin and the
no-sensor baseline are within ±0.01 of each other. The reason is the data, not the method: every synthetic
run repeats the same demand pattern and jams form on the same structural bottlenecks, so a road's usual speed
already explains most of its current speed. **The question "how many sensors does a city need?" cannot be
answered with synthetic demand**; it needs real data with day-to-day variation (`DATASET_INVENTORY.md`).

**Defect found before reporting.** The first version of the no-sensor baseline averaged arrays with gaps
using a plain mean, so every road with any empty interval fell back to "free flow". That baseline had MAE
0.164 and made the twin look 44 % better. With the correct mean (ignoring gaps) the baseline is 0.092.

## E10 – Incident playbook (exploratory; peak, closure 10–40 min, 3 test seeds)

The 12 busiest roads (excluding roundabouts, motorways and roads under 80 m) were closed one at a time and five
responses simulated. Mean total delay in veh·h:

| Road | Extra delay from the closure | Do nothing | Broadcast | Congestion-aware | Split 50 % | Actuated signals | Recommended |
|---|---|---|---|---|---|---|---|
| 63223282 (secondary) | +107 | 174 | 86 | 224 | 113 | **80** | actuated signals (−54 %) |
| 652138105 (tertiary) | +72 | 140 | 79 | 171 | **75** | 137 | split 50 % (−47 %) |
| 63608428#2 | +21 | 88 | 76 | 197 | 81 | **68** | actuated signals (−24 %) |
| 63223279 (secondary) | +19 | 86 | 83 | 166 | 82 | **62** | actuated signals (−28 %) |
| 63608438 | +19 | 86 | 85 | 126 | 88 | **64** | actuated signals (−26 %) |
| 63608413#0 | +16 | 83 | 82 | 167 | 84 | **64** | actuated signals (−24 %) |
| 652138106 | +11 | 78 | **74** | 198 | 76 | 197 | broadcast (−5 %) |
| 63608437#0 | +10 | 78 | 176 | 233 | 101 | **56** | actuated signals (−28 %) |
| 652138108 | +6 | **73** | 75 | 149 | 73 | 160 | do nothing |
| -652138107 | +5 | 72 | 75 | 141 | 72 | **58** | actuated signals (−20 %) |
| 63564308#1 | −2 | 66 (143 abandoned) | **145** (14 abandoned) | 273 | 70 (86 abandoned) | 48 (143 abandoned) | broadcast (+121 % delay, 129 fewer abandoned trips) |
| 87159138#7 | −3 | 65 (89 abandoned) | **70** (10 abandoned) | 196 | 487 | 51 (89 abandoned) | broadcast (+8 % delay, 79 fewer abandoned trips) |

**Abandoned trips.** When a destination can only be reached through the closed road, drivers who arrive at the
closure abandon the trip and leave the network; their delay is not counted. On the last two roads, "do nothing"
and actuated signals look cheapest only because 80–130 more drivers gave up. The playbook therefore recommends
the lowest-delay option among those that abandon at most max(5, 10 %) more trips than the best option. The
Control Room applies the same rule.

**Reading.** Congestion-aware rerouting (E3 settings) was never the best option and the worst on 10 of 12 roads,
consistent with E3.
Actuated signals were best on 7 roads but made two others much worse (652138106, 652138108: about +150 %). These
are 3-seed results and are labelled exploratory; the Control Room re-runs any road on more seeds before acting.

## Showcase runs (for the demo; single seed, illustrative)

| Run | Run id | Content |
|---|---|---|
| 24-hour weekday | `greater_noida-e7c21dff8846` | 47,827 trips (21,512 two-wheelers, 16,747 cars, 4,881 autos, 1,357 buses, 3,330 trucks); 2 teleports; ≈ 28 t CO₂; 9.7 min CPU |
| Ambulance green corridor | `greater_noida-6b2d0e04ffd0` | peak (car fleet), ambulance 162 s |
| Monsoon evening | `greater_noida-0875da98e137` | mixed fleet, heavy rain, 11,608 vehicles, 479 veh·h delay |
| Trade fair at India Expo Mart | `greater_noida-ddaafe740f90` | mixed fleet plus event traffic, 12,761 vehicles, 2,523 veh·h delay (the event overloads the network) |

Showcase runs are single examples for the replay; they are not evidence. The evidence is in the paired
experiments above.

---

# Madrid results (real detector counts, not yet calibrated)

Second study area: a 2 × 2 km area of Madrid (`madrid_core`, `config/madrid.yaml`). Its demand is estimated from
the city's own 15-minute detector counts (Ayuntamiento de Madrid open data, CC BY 4.0; see `REAL_DATA.md`). **The
calibration has not passed yet** (GEH < 5 on 12 % of held-out detectors, target 85 %; the simulated network breaks
down at about 7,000 veh/h while the detectors measure up to 28,570 veh/h at peak), so every Madrid number below
describes the simulation model, not observed Madrid traffic, and is labelled indicative. Methods, seeds and code
are the same as for Greater Noida; only the city changes. Tables: `reports/madrid_core/tables/`; models:
`experiments/models/madrid_core/`; commands: `scripts/madrid_ml.py`.

What changes compared with Greater Noida:

- **Demand levels.** The E1 runs use the same fractions of the breakdown onset as Greater Noida
  (2,300–7,000 veh/h, `ml_levels_vph`), taken from the M0 demand sweep (`M0_madrid_sweep_summary.csv`: delay
  rises from 70 veh·h at 3,000 veh/h to 426 at 7,000 and 1,030 at 10,000, with 86 teleports).
- **Routes.** The trips follow the route table estimated from the counts (fixed). The E1 runs vary the demand
  level, profile, seed and closures, not the day of the year.
- **Held-out roads.** The showcase closure and the 12 busiest roads (`scenarios/incident_sites_madrid_core.yaml`)
  are never closed in the training runs, so E10 tests the forecasting model on roads it has not seen closed.

## Madrid E1 – Short-term congestion forecasting

35 runs (20 training, 5 validation, 10 test); 475,996 training, 135,155 validation and 296,932 test rows.

| Model (test) | MAE | RMSE | R² | macro-F1 | MAE where speed changes ≥ 0.1 (n = 88,750) | MAE ≤ 2 hops from a closure (n = 128) |
|---|---|---|---|---|---|---|
| persistence | 0.0974 | 0.1645 | 0.613 | 0.728 | 0.2399 | 0.0943 |
| historical average | 0.0833 | 0.1392 | 0.723 | 0.721 | **0.1482** | **0.0850** |
| ridge | 0.0962 | 0.1467 | 0.693 | 0.720 | 0.1953 | 0.1093 |
| random forest | 0.0828 | 0.1326 | 0.749 | 0.742 | 0.1708 | 0.0915 |
| **hist. gradient boosting (selected on validation)** | **0.0788** | **0.1255** | **0.775** | **0.763** | 0.1598 | 0.0918 |

- 80 % prediction interval: **81.2 % empirical coverage**, mean width 0.27.
- Most important features: last-5-minute relative speed (0.059), approach to a signal (0.024), last-5-minute density
  (0.012), edge length (0.011), betweenness (0.010).
- **Same picture as Greater Noida:** the ML model beats "no change" (−19 %) and the historical average (−5 %) on
  average, but not on the rows where the speed changes or near closures, where the historical average is better.

## Madrid E1b – Forecast horizons

| Horizon | ML MAE | Historical average | Persistence | ML jam recall / precision | Historical jam recall / precision |
|---|---|---|---|---|---|
| 5 min | **0.078** | 0.082 | 0.095 | 67 % / 88 % | 53 % / 91 % |
| 15 min | **0.078** | 0.080 | 0.116 | 61 % / 87 % | 50 % / 91 % |
| 30 min | **0.064** | 0.065 | 0.155 | 58 % / 87 % | 45 % / 91 % |

276,596 test rows at every horizon. Unlike Greater Noida, the ML model stays slightly ahead of the historical
average at 15 and 30 minutes, but only by 0.001–0.002 (a tie in practice). Its real advantage is again early
warning: 12–14 percentage points more jams caught, at 3–5 points lower precision. The Live Twin uses these models
when Madrid is selected.

## Madrid E6 – Sensor study, including the city's real detector roads

Same design as E6, plus one fixed placement: the **178 roads of the study area that carry a real Madrid detector**
(`city_detectors`), compared with the other placements at the same number of sensors.

| Placement (178 sensors) | Twin MAE | No sensors (same roads) | Copy nearest sensor | Twin jam recall | No-sensor jam recall |
|---|---|---|---|---|---|
| **city's real detector roads** | 0.105 | 0.108 | 0.239 | **60 %** | 52 % |
| random (mean of 3) | 0.104 | 0.105 | 0.231 | 55 % | 49 % |
| busiest roads | 0.097 | 0.097 | 0.297 | 57 % | 54 % |
| greedy coverage | 0.095 | 0.098 | 0.249 | 55 % | 52 % |

MAEs of different placements are measured on different roads (the roads without a sensor), so compare each row
with its own no-sensor column. The real detector roads give the best jam recall of all placements (+8 points over
no sensors) and an MAE gain (−3 %) similar to greedy coverage. Near closures the twin is worse than the no-sensor
value (0.083 vs 0.073, 123 rows). With 5–80 sensors the twin is within ±0.003 of the no-sensor baseline, as in
Greater Noida, for the same reason: the runs repeat one estimated route table, so a road's usual speed explains
most of its current speed. The real-detector result is therefore indicative only.

## Madrid E10 – Incident playbook (peak, closure 10–40 min, 3 test seeds)

The 12 busiest roads were closed one at a time and six responses simulated, including **ML-predictive rerouting
with the Madrid forecasting model** (these roads were held out of its training data). Reference without a closure:
about 333 veh·h at peak with the default signals. Mean total delay in veh·h; in brackets, trips stranded
(abandoned because the destination could only be reached through the closed road; at least 5 shown). The
eligibility rule of E10 applies.

| Road | Extra delay from the closure | Do nothing | Broadcast | Congestion-aware | ML-predictive | Split 50 % | Actuated signals | Recommended |
|---|---|---|---|---|---|---|---|---|
| Calle del Padre Claret (267650993#1) | +26 | 359 | 363 | 298 | 295 | 390 | **66** | actuated signals (−82 %) |
| Av. de Alberto Alcocer (44334521) | +14 | 347 | 349 | 279 | 282 | 349 | **63** | actuated signals (−82 %) |
| Calle de Nicaragua (13026108#2) | +5 | 338 | 187 | 173 | **170** | 339 | 331 | ML-predictive (−50 %) |
| C. del Príncipe de Vergara (43798334#1) | +1 | 334 (68) | 334 | 275 | **272** | 334 (31) | 62 (70) | ML-predictive (−19 %, 68 fewer stranded) |
| Calle de Costa Rica (43798328) | −3 | 330 | 339 | 276 | 275 | 334 | **63** | actuated signals (−81 %) |
| Calle de Costa Rica (43798329#1) | −3 | 330 (172) | 346 | 278 | **278** | 331 (90) | 61 (174) | ML-predictive (−16 %, 172 fewer stranded) |
| Av. de Ramón y Cajal (44168192#1) | −3 | 330 (124) | 330 (9) | 279 (9) | **274** (9) | 337 (68) | 61 (127) | ML-predictive (−17 %, 114 fewer stranded) |
| Calle de Costa Rica (11102353) | −5 | 328 (132) | 348 | 282 | **281** | 336 (69) | 61 (132) | ML-predictive (−14 %, 129 fewer stranded) |
| Av. de Ramón y Cajal (4683661#2) | −7 | 326 (158) | 326 (158) | 270 (158) | 268 (157) | 326 (158) | **60** (161) | actuated signals (−81 %) |
| Calle de Costa Rica (43798322) | −116 | 217 | 219 | 177 | 176 | 219 | **62** | actuated signals (−71 %) |
| Puente de Costa Rica (4297189) | −122 | 211 (277) | 211 (277) | 174 (277) | 172 (277) | 211 (277) | **59** (277) | actuated signals (−72 %) |
| Calle de Costa Rica (219295615) | −180 | 152 (279) | 151 (103) | 144 (103) | **143** (103) | 152 (187) | 58 (279) | ML-predictive (−6 %, 176 fewer stranded) |

**Reading.**

1. **Actuated signals win because of the signals, not the closure.** With actuated signals the delay is 58–66
   veh·h on 11 of the 12 roads, whichever road is closed, against about 333 veh·h with the default fixed programs
   and no closure. The gain comes from replacing the default signal programs of the whole area (Madrid E2 below),
   not from handling the incident. On Calle de Nicaragua actuated signals did not help (331).
2. **Without changing the signals, ML-predictive rerouting was the best response on 11 of 12 roads**
   (congestion-aware on the other, by 3 veh·h), with 6–50 % less delay than doing nothing. It beat
   congestion-aware rerouting with measured costs on 11 of 12 roads, but only by 0.1–2 %. Rerouting was never
   harmful here, unlike in Greater Noida (E3, E10).
3. **Part of the rerouting gain is not about the closure.** On roads where the closure itself added almost no
   delay (−7 to +1 veh·h), rerouting still cut delay by 14–19 %. This suggests it mainly spreads the general peak
   load (not checked with a no-closure rerouting run).
4. **Negative "extra delay".** Closing three roads lowered the total delay. On two of them about 280 trips were
   stranded, and their delay is not counted. On Calle de Costa Rica (43798322) no trip was stranded: closing it
   removed a recurring jam (unfinished trips at the end fell from about 120 to 14, teleports from about 9 to 1).
   This is a Braess-type effect of the simulation and has not been checked against reality.

3 seeds per road: exploratory, as in Greater Noida.

## Madrid E2 – Signal timing (96 signals; CEM: 309 variables, 144 simulations, training seeds 1–2)

CEM at peak demand with the robust settings of E2b (1,800 s teleport penalty, warm start from Webster),
12 candidates × 6 iterations. All plans evaluated on held-out seeds 11–20; objective J (veh·h), mean (SD):

| Plan | low (2,300 veh/h) | medium (4,600) | peak (6,300, peaked) | peak teleports (mean / max) |
|---|---|---|---|---|
| default (netconvert, fixed 90 s cycles) | 44.3 (1.3) | 166.8 (22.0) | 349.7 (32.4) | 11.7 / 35 |
| Webster (per-signal cycles 37–52 s) | 23.7 (0.7) | 49.8 (1.0) | 72.2 (0.8) | 0 |
| actuated | 20.1 (0.6) | 42.9 (1.0) | 63.0 (1.0) | 0 |
| **max-pressure** | **16.8 (0.4)** | **39.4 (1.0)** | **60.5 (1.1)** | 0 |
| CEM (common cycle 50 s) | 26.3 (0.8) | 55.1 (1.1) | 79.7 (1.1) | 0 |

Paired vs default: every plan was better on all 10 seeds at every level (peak: max-pressure −82.6 %, actuated
−81.9 %, Webster −79.2 %, CEM −77.1 %). Paired vs actuated: **max-pressure −16.4 % / −8.1 % / −4.0 %** (10/10 at
every level), Webster +15 to +18 %, CEM +27 to +30 % (worse on every seed).

**Reading.**

1. **The default programs are the problem.** netconvert gives every Madrid signal a fixed 90 s cycle with no
   information on demand. On 96 signals in 4 km² that wastes a lot of green time: at peak the network nearly
   breaks down (349.7 veh·h, up to 35 teleports). Any demand-based or adaptive control removes most of the delay.
   This is why actuated signals dominate the Madrid playbook (E10).
2. **Max-pressure is the best plan here,** unlike in Greater Noida (E4: −19 % at medium, one gridlock at peak).
   It beat actuated control at every level, with no teleports. A possible reason, not tested, is Madrid's
   dense grid of short links. Whether this holds on the real network is unverified (generated signal phases,
   demand not calibrated).
3. **CEM did not beat its own starting point.** It improved its training objective (82.3 → 78.8 veh·h on
   seeds 1–2) but ended 10 % worse than Webster on the held-out seeds. One cause is structural: the CEM plan
   space uses one common cycle of 50–150 s (as in Greater Noida), so the Webster plan with its per-signal 37–52 s
   cycles can only be approximated (all cycles 50 s). This confirms H2 on a second city: a black-box optimiser
   with a small budget (144 simulations for 309 variables) does not beat classical or adaptive control.

Real Madrid signal timing plans were not available (`TODO_ROADMAP.md`, C), so "default" is a generated baseline,
not the city's current control.
