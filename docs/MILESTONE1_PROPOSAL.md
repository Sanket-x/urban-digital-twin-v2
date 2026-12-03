# Milestone 1: Proposal, requirements and feasibility

**Project:** AI Digital Twin for Urban Infrastructure: Traffic Simulation, Congestion Prediction, and Intelligent
Intervention Optimization
**Course:** CSET400C – Capstone Project, B.Tech CSE, Semester VII, Bennett University, 2026–27
**Team / guide:** _to be filled by the students_

> Milestone dates, page limits and templates must be taken from the latest official CSET400C instructions.
> This document does not assume any deadline.

---

## 1. Problem statement and motivation

Fast-growing Indian satellite cities such as Greater Noida are planned around wide arterial roads and
roundabouts. Planners and traffic managers still have few low-cost ways to answer **"what if?"** questions before
acting. What happens to network delay if a key road near Pari Chowk is closed during the peak hour? Would
re-timing the signals help? Is it better to inform all drivers at once or to reroute only some of them?
Answering by field trial is slow, risky and expensive. Commercial simulation suites are licensed products, and
live city data feeds are not openly available.

**Problem.** Build and evaluate an open, reproducible, laptop-scale *simulation-based digital twin* of a real
Greater Noida road network that can (a) simulate traffic under different demand and incident conditions,
(b) forecast short-term congestion, and (c) evaluate interventions against clearly defined baselines.

**Research question.** Can simulation-driven AI and optimisation methods reduce traffic delay or improve network
performance compared with a clearly defined baseline under controlled urban traffic scenarios? (Hypotheses H1 to
H3 are in `docs/METHODOLOGY.md`.)

## 2. SDG mapping and rationale

| SDG | Target | Connection to *implemented* functionality | What is **not** claimed |
|---|---|---|---|
| **11 Sustainable Cities and Communities** (primary) | 11.2 safe, affordable, accessible and sustainable transport systems | Decision-support tool: quantifies congestion, delay and incident impact on a real city network and compares mitigation strategies before deployment | No measured improvement to real traffic, safety or emissions in Greater Noida |
| **9 Industry, Innovation and Infrastructure** (secondary) | 9.1 quality, reliable, sustainable and resilient infrastructure | Measures how the road network degrades under disruptions (closures) and how well interventions restore performance; open, reproducible tooling for infrastructure analysis | No claim of deployment or policy uptake |

Reference: UN SDG targets 11.2 and 9.1 [R22 in `LITERATURE_REVIEW.md`].

## 3. Background and existing solutions (summary)

See `docs/LITERATURE_REVIEW.md` for full references. In brief:

- Digital twins originated in engineering lifecycle management [R1]. In cities they range from 3D planning
  platforms [R3] to live-calibrated motorway simulators [R4]. Batty cautions about their limits [R2].
- SUMO [R5] is the leading open microscopic simulator, with OSM import and run-time control (TraCI [R7]).
- Short-term forecasting is mature for motorway sensor data [R10, R11]. Simple baselines are often hard to beat.
- Signal timing can use classical (Webster [R15]), actuated or adaptive control [R16 to R18], and simulation-based
  black-box optimisation [R19].

## 4. Research gap

Open tools provide the parts: a simulator, map data and ML libraries. What is missing for a city like Greater Noida
is a **reproducible, documented experimental framework** that ties them together on the real network, tests
interventions against defined baselines on *held-out* random seeds with paired statistics, and reports negative
results. The contribution is that framework and its findings for the selected network, not a new simulator or a
new algorithm.

## 5. Stakeholders and user requirements

| Stakeholder | Need | Requirement it creates |
|---|---|---|
| Traffic planner / analyst (primary user) | compare scenarios and interventions quickly | scenario configuration, comparison page, exportable results |
| Traffic manager (incident response) | estimate closure impact and best response | closure scenarios, response strategies, map of affected roads |
| Student team / examiners | reproduce and verify results | CLI experiments, seeds, caching, tests, documentation |
| Citizens (indirect) | less congestion | out of scope for direct use; motivates the SDG link |

## 6. Requirements

### 6.1 Functional requirements

| ID | Requirement | Implemented in |
|---|---|---|
| FR1 | Import a real road network from OSM and validate it | `src/data/osm.py`, `src/data/network.py` |
| FR2 | Provide an offline fallback network | `grid_demo` (netgenerate) |
| FR3 | Generate reproducible synthetic demand at low, medium and peak levels | `src/data/demand.py` |
| FR4 | Run SUMO simulations through a Python control interface | `src/simulation/runner.py` (libsumo/TraCI) |
| FR5 | Inject road closures at run time; support responses none, broadcast, dynamic, predictive | runner, `routing.py` |
| FR6 | Apply alternative signal plans (default, Webster, actuated, optimised) | `src/optimization/signals.py` |
| FR7 | Extract metrics: travel time, delay, throughput, queues, completion, teleports, runtime | `src/metrics/extract.py` |
| FR8 | Forecast short-term congestion with ML against baselines | `src/features`, `src/models` |
| FR9 | Optimise signal timings against a defined objective under constraints | CEM in `signals.py` |
| FR10 | Store runs and metrics; browse history; export CSV | `src/storage/registry.py`, dashboard |
| FR11 | Compare scenarios with absolute and % differences and comparability warnings | comparison page |
| FR12 | Visualise the network, congestion, closures and alternative routes | map page |

### 6.2 Non-functional requirements

| ID | Requirement | Target / how verified |
|---|---|---|
| NFR1 | Runs on one Windows laptop, free software only | met (see `INSTALL_WINDOWS.md`) |
| NFR2 | Reproducible: same scenario gives the same result | deterministic seeds + hash-based run ids; test |
| NFR3 | Performance: a 1-hour peak scenario in under 30 s on the laptop | about 5 to 10 s single run (libsumo) |
| NFR4 | Robustness: simulator failures do not crash the UI | subprocess isolation; failure test |
| NFR5 | Validation of all user inputs | `Scenario.validate`, form checks, tests |
| NFR6 | Transparency: data provenance and limitations visible | dashboard captions, dataset inventory |
| NFR7 | Maintainability: modular code, tests, docs | `tests/`, `docs/` |
| NFR8 | Works offline after setup | committed network; OSM basemap optional |

## 7. Technical architecture and technology selection

See `docs/ARCHITECTURE.md` (diagrams, schemas, module map, and the technology-choice table with rejected
alternatives).

## 8. Data acquisition plan

1. Road network from OSM for a ~4 × 4 km box around Pari Chowk, with the provenance file recorded (done).
2. Search for open traffic counts (web, data.gov.in, city sources). If none are suitable, use **synthetic demand**
   with documented assumptions and seeds (outcome: none found, synthetic used; see `DATASET_INVENTORY.md` §2).
3. Never describe synthetic demand as measured traffic.

## 9. Feasibility

| Dimension | Assessment |
|---|---|
| Technical | SUMO is pip-installable on Windows; the network (512 edges) simulates an hour in seconds; ML on about 450k rows trains in seconds on CPU. **Feasible**, demonstrated by the MVP |
| Economic | All software and data free (EPL, ODbL, BSD/MIT/Apache). No paid APIs, cloud or GPU. Cost ≈ 0 |
| Operational | One laptop; full experiment suite about 40 min; dashboard local |
| Legal | ODbL attribution ("© OpenStreetMap contributors") on maps; share-alike if the derived database is published; EPL-2.0 for SUMO |
| Ethical | No personal data, no cameras, no tracking. Main ethical risk is *over-claiming*. Mitigated by labelling all outputs as simulation results from synthetic demand |

## 10. Scope and limitations

**In scope:** arterial network (tertiary and above); private cars; one-hour scenarios; full closures; fixed-time,
Webster, actuated and optimised signals; rerouting strategies; 5-minute forecasting.
**Out of scope:** live data integration, real-time operation, mixed and lane-less traffic, public transport,
pedestrians, emissions validation, residential street network, deployment.

## 11. Risk register

| # | Risk | Likelihood | Impact | Mitigation | Status |
|---|---|---|---|---|---|
| 1 | SUMO installation problems on Windows | M | H | pip wheel; check command; install guide | resolved |
| 2 | OSM/Overpass unavailable | M | M | OSM API fallback; committed extract; grid network | occurred and mitigated |
| 3 | Sparse OSM attributes (no signals, lanes) | H | M | documented defaults + signal rule; sensitivity check | occurred and mitigated |
| 4 | No real traffic data | H | H | synthetic demand, clearly labelled; no real-world claims | accepted limitation |
| 5 | Simulation gridlock dominating results | M | H | signal-rule revision; peak below breakdown; teleport penalty | occurred and mitigated |
| 6 | Long experiment runtimes | M | M | libsumo, multiprocessing, caching | occurred (DLL issue) and fixed |
| 7 | Optimiser overfits seeds | M | M | train/test seed split; paired evaluation | designed in |
| 8 | ML leakage | M | H | run-level split; held-out closures; leakage test | designed in |
| 9 | Interventions show no benefit | M | L | report honestly; it is a valid finding | see results |
| 10 | Scope creep (RL, deep learning, live data) | M | M | explicit exclusions with justification | controlled |

## 12. Methodology and experimental design

Summarised from `docs/METHODOLOGY.md`. E0 baseline characterisation; E1 forecasting (run-level splits, held-out
closure locations, baselines); E2 CEM signal optimisation (train seeds) vs. three baselines (10 test seeds);
E3 tuned rerouting vs. no response and broadcast (10 test seeds, three sites, two demand levels). Paired
statistics with CIs, t-test, Wilcoxon and win counts.

## 13. Timeline (relative weeks; map to official dates)

| Weeks | Work | Milestone |
|---|---|---|
| 1–2 | Literature, tool verification, data acquisition, network import | M1 proposal |
| 3–4 | Demand model, baseline simulation, metrics, registry | |
| 5–6 | Incidents and rerouting; dashboard skeleton | M2 MVP |
| 7–8 | ML forecasting; signal optimisation | |
| 9–10 | Controlled experiments E0–E3; statistics | |
| 11–12 | Dashboard completion; tests; documentation; report; presentation; viva preparation | Final |

## 14. Expected outcomes

1. A working, tested digital-twin prototype for a real Greater Noida network.
2. Quantified answers, positive or negative, to H1 to H3 under stated assumptions.
3. A reproducible framework (code, configuration, seeds, documentation) others can rerun on a laptop.
