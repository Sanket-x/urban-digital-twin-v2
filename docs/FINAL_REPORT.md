# AI Digital Twin for Urban Infrastructure: Traffic Simulation, Congestion Prediction, and Intelligent Intervention Optimization

**Final capstone report** · CSET400C Capstone Project · B.Tech CSE, Semester VII · Bennett University · 2026–27
**Team / enrollment numbers / guide:** _to be filled by the students_
**Repository:** `urban-digital-twin/` · **SDGs:** 11 (primary), 9 (secondary)

---

## Abstract

We built a simulation-based digital-twin prototype of a real 3.9 × 3.9 km arterial network in Greater Noida, India
(Pari Chowk and the Alpha/Beta/Gamma sector grid), imported from OpenStreetMap into the Eclipse SUMO microscopic
simulator. Because no openly licensed traffic counts were found, demand is synthetic, seeded and calibrated on the
model. The twin injects road closures at run time, applies interventions through the libsumo control interface,
measures delay, travel time, throughput, queues and gridlock, and is operated through an animated React/deck.gl
web application. We tested three hypotheses on held-out random seeds with paired statistics.

(1) A gradient-boosting model forecasts 5-minute edge congestion with 25 % lower error than persistence and 4 %
lower than historical averages, with calibrated 80 % prediction intervals, on unseen runs and closure locations.
(2) A Cross-Entropy-Method signal optimiser looked strong on training seeds but gridlocked on 2 of 10 unseen
seeds at peak; a robust variant failed the same way on fresh seeds, while classical actuated control reduced
peak delay by 33 % on every seed.
(3) After a closure, forecast-informed rerouting cut peak delay by 23.5 % (10/10 seeds) where a short detour
existed, but every rerouting strategy worsened a closure at the Pari Chowk exit, where the detour is 6.7 km.

The main contribution is a reproducible, laptop-scale experimental framework, and the finding that policies tuned
on few seeds can fail through rare gridlock, which only held-out evaluation reveals. All results describe the
simulation model, not observed traffic.

## 1. Introduction

Fast-growing planned cities such as Greater Noida rely on wide arterials and roundabouts. Planners need low-cost
ways to ask "what if?" (a road closes at peak hour, signals are re-timed, drivers are rerouted) before acting.
Field trials are risky, commercial simulators are licensed, and city data feeds are closed. A digital twin, a
virtual counterpart of the physical system used to anticipate its behaviour (Grieves & Vickers, 2017), offers
such a sandbox. Its credibility, however, depends on honest data provenance and rigorous evaluation (Batty, 2018).

**Research question.** Can simulation-driven AI and optimisation methods reduce traffic delay or improve network
performance compared with a clearly defined baseline under controlled urban traffic scenarios?
Hypotheses H1 to H3b are defined in `METHODOLOGY.md` §1.

**Scope.** Arterial roads (tertiary and above), passenger cars, one-hour scenarios, full closures, signal plans,
rerouting policies and short-term forecasting. Live data integration, mixed and lane-less traffic, public transport
and deployment are out of scope.

## 2. SDG alignment

| SDG | Target | Link to the implemented system | Not claimed |
|---|---|---|---|
| 11 | 11.2 sustainable transport systems | Quantifies congestion and incident impact on a real city network and compares mitigation strategies before deployment | No measured real-world improvement |
| 9 | 9.1 resilient infrastructure | Measures network degradation under disruption and which responses restore performance (and which make it worse) | No deployment or policy uptake |

## 3. Background and related work (summary of `LITERATURE_REVIEW.md`)

SUMO (Alvarez Lopez et al., 2018) with TraCI (Wegener et al., 2008) is the standard open simulator and the basis of
transport digital twins such as the Geneva motorway twin (Kušić et al., 2023), which adds live counter data.
Urban twins range from planning platforms (Dembski et al., 2020) to simulation sandboxes. Short-term forecasting
is mature on motorway sensor data (Vlahogianni et al., 2014; Li et al., 2018); simple baselines remain hard to beat.
Signal control spans Webster's method (Webster, 1958), actuated and adaptive control (Papageorgiou et al., 2003;
Varaiya, 2013), and black-box simulation optimisation such as the Cross-Entropy Method (de Boer et al., 2005).
Heterogeneous Indian traffic needs specific calibration (Mathew & Radhakrishnan, 2010), which is a limitation here.

**Gap and contribution.** The parts exist; missing for a city like Greater Noida is a reproducible framework that
integrates them on the real network with documented assumptions, held-out evaluation, paired statistics and
honest reporting of failures. No algorithm or tool is claimed as novel.

## 4. Requirements

Functional requirements FR1–FR12 and non-functional requirements NFR1–NFR8 are listed in
`MILESTONE1_PROPOSAL.md` §6, with the implementing modules. All functional requirements are implemented.

| NFR | Target | Achieved |
|---|---|---|
| NFR3 performance | 1-h peak scenario < 30 s | 4–9 s single run (libsumo); 8 runs per 11 s in parallel |
| NFR2 reproducibility | same scenario → same result | hash-based run ids + deterministic SUMO; tested |
| NFR4 robustness | simulator failure cannot crash the UI | subprocess isolation; tested |
| NFR8 offline | demo without internet | committed network; basemap optional |

## 5. System design

The architecture (`ARCHITECTURE.md`) has six layers:
1. **Data:** OSM acquisition and clipping, network build and validation, synthetic demand.
2. **Digital-twin core:** scenario model, SUMO runner with run-time incidents and responses, edge-graph router,
   metric extraction.
3. **Intelligence:** feature engineering, forecasting models and signal optimiser.
4. **Experiments:** E0–E3 protocols, parallel runner and statistics.
5. **Storage:** SQLite registry plus Parquet run outputs.
6. **Presentation:** FastAPI backend with a React/TypeScript/deck.gl web app, a Streamlit analyst console, and a CLI.

The architecture document contains the data-flow, sequence, use-case, class and ER diagrams, the scenario and
edge-state schemas, the REST/binary API, and the technology rationale.

## 6. Implementation

**Network.** The OSM API extract (downloaded 2026-10-12, ODbL) is clipped to the study box and imported with
`netconvert` (left-hand traffic, roundabout guessing, junction joining, largest component). Speeds come from an
India-urban type map, and OSM tags override defaults. OSM maps no signals here, so 10 signals are placed by an
explicit rule. An earlier, looser rule (23 signals) caused seed-dependent gridlock and was revised. Result: 512
edges, 330 junctions, 16 roundabouts, 88.4 road-km.

**Demand.** A seeded non-homogeneous Poisson process with length-weighted origins and destinations and boundary
up-weighting. Trips are routed on free-flow shortest paths with `duarouter`. Levels are calibrated by a demand
sweep: low 1,000, medium 2,000 and peak 2,750 veh/h; at 3,000 veh/h the network starts to break down.

**Simulation runner.** SUMO 1.27.1 runs through libsumo, which is about 10× faster than TraCI for our per-edge
sampling. Each run:
- closes lanes at run time and applies one of four response policies through a scipy-based edge router;
- samples every edge every 10 s, aggregated to 60 s;
- optionally records vehicle positions (5 s) and signal states (2 s) for animation;
- writes tripinfo, summary and statistics outputs, then metrics.

Runs are cached by a content hash and executed in parallel worker processes.

**Forecasting.** 33 leakage-free features, five models (two baselines, ridge, random forest, histogram gradient
boosting) and quantile models for intervals. Train, validation and test splits are by simulation run, with held-out
closure locations.

**Optimisation.** A constrained signal-plan space (31 variables) whose decoder guarantees feasibility, with CEM,
Webster (SUMO `tlsCycleAdaptation`) and actuated plans. Rerouting policies are tuned by grid search on training
seeds; contingency plans are selected per site.

**Web application.** React 18 + TypeScript + Vite with deck.gl 9 and MapLibre:
- an animated replay of every simulated vehicle, with speed-coloured trails;
- per-minute congestion colouring, recorded signal states, pulsing closures and flowing detour routes;
- a Scenario Lab where clicking a road closes it, with jobs and live progress;
- synchronised side-by-side comparison, an AI Lab and an experiment browser.

FastAPI serves REST data, a compact binary trajectory format (about 4 MB per peak hour) and the built frontend.

## 7. Methodology

See `METHODOLOGY.md`, which covers metrics, the E0–E3 protocols, statistics and threats to validity. In brief:
optimisers see only training seeds (1–3, or 1–6 for E2b), and all reported comparisons use held-out seeds 11–20
(and fresh seeds 21–30 for the post-hoc E2b). Comparisons are paired by seed and reported with mean difference,
95 % CI, paired t-test, Wilcoxon test and win counts. The objective J is total delay plus 300 s per teleport.

## 8. Results

The full tables and interpretation are in `RESULTS.md`; the figures are in `reports/figures/`.

| | Result (held-out) |
|---|---|
| E0 | Baseline delay 14.9 / 35.9 / 70.1 veh·h (low/medium/peak); breakdown above about 2,750 veh/h |
| E1 (H1) | GBM MAE 0.063 vs 0.084 persistence, 0.066 historical; R² 0.67; macro-F1 0.75; 80 % PI coverage 80.5 % |
| E2 (H2) | Actuated −33 %, Webster −30 % vs default at peak (10/10). CEM: −14 % at low/medium, but peak gridlock on 2/10 seeds (mean +73 %) |
| E2b | Robust CEM: still 2/10 peak gridlocks on fresh seeds; actuated best (46.1 veh·h) |
| E3 (H3) | Moderate closure: predictive −23.5 % (peak), −5.2 % (medium), 10/10. Severe closure at peak: all rerouting worse (up to +207 %); none best. Broadcast −10.3 % at severe/medium |
| E3 (H3b) | Predictive vs measured-cost rerouting −21 % at moderate/peak (9/10, Wilcoxon p = 0.006); not significant elsewhere |

**Answer to the research question:** yes in specific, well-characterised situations (forecasting; adaptive
signals; forecast-informed rerouting where short detours exist), and no as a blanket claim. Black-box
optimisation on few seeds was unreliable because of rare gridlock.

## 9. Testing and validation

There are 85 automated tests, all passing (`TEST_REPORT.md`). They cover configuration, data processing, demand
determinism, routing, hand-checked metrics, simulation behaviour under closures, failure handling, optimiser
constraints, ML leakage, storage, an end-to-end workflow, the Streamlit pages and the web API. The suite was also
re-run in a fresh environment built from `requirements.txt`. The web app was verified in the browser, including an
end-to-end scenario run and comparison. Defects found and fixed are listed in `TEST_REPORT.md` §3 and
`METHODOLOGY.md` §5b.

## 10. Discussion

**What the results mean.** The forecasting model learns mostly *where* congestion forms (approaches to signals and
roundabouts) plus recent state. Its gain over a well-built historical baseline is small, which is typical
(Vlahogianni et al., 2014). The optimisation experiments show a general hazard. Near capacity, outcomes are
heavy-tailed (a run either flows or gridlocks), and an optimiser minimising mean delay over a few samples will
favour fragile solutions: short cycles, aggressive rerouting. Adaptive control and conservative policies are more
robust. For incident management, the decisive variable was detour quality. A planner using this twin should
prepare site-specific plans, but must validate them over many demand realisations, not three.

**Limitations and threats to validity** (`METHODOLOGY.md` §5): synthetic, uncalibrated demand; inferred signals and
default lanes and speeds; passenger cars only, with no mixed or lane-less traffic; free-flow habitual routes;
arterial roads only; p-values not corrected for multiple comparisons; and the twin is not synchronised with live
data.

**Ethics and legal.** No personal data is used. OSM attribution and the ODbL are respected; SUMO is EPL-2.0. The
main ethical risk is over-claiming, which is mitigated by labelling all outputs as simulations based on synthetic
demand throughout the code, the web app and the documents.

## 11. Conclusion and future work

The project delivers a working, tested and reproducible simulation-based digital twin of a real Greater Noida
network, with ML forecasting, optimisation, controlled experiments and an animated web application, and it answers
the research question with evidence, including negative results.

Next steps:
1. obtain real counts or probe speeds to calibrate and validate the model;
2. model mixed traffic (SUMO sub-lane model, two-wheelers, auto-rickshaws);
3. use risk-aware or chance-constrained objectives and far more seeds for optimisation;
4. try max-pressure control, or optimise actuated parameters rather than fixed plans;
5. stream live data for a true twin.

## References

See `LITERATURE_REVIEW.md` (R1–R24) for full bibliographic entries with DOIs and verification status. Cited here:
Alvarez Lopez et al. (2018) R5; Batty (2018) R2; de Boer et al. (2005) R19; Dembski et al. (2020) R3;
Grieves & Vickers (2017) R1; Kušić et al. (2023) R4; Li et al. (2018) R11; Mathew & Radhakrishnan (2010) R8;
Papageorgiou et al. (2003) R16; Varaiya (2013) R18; Vlahogianni et al. (2014) R10; Webster (1958) R15;
Wegener et al. (2008) R7.

## Appendix A – Reproduction

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\reproduce.ps1     # all experiments, report, tests
cd frontend; npm install; npm run build; cd ..; python cli.py serve # web app at http://127.0.0.1:8000
```

## Appendix B – Document map

`MILESTONE1_PROPOSAL.md` · `MILESTONE2_DESIGN_MVP.md` · `ARCHITECTURE.md` · `METHODOLOGY.md` · `RESULTS.md` ·
`DATASET_INVENTORY.md` · `LITERATURE_REVIEW.md` · `TEST_REPORT.md` · `INSTALL_WINDOWS.md` · `DEMO_GUIDE.md`
