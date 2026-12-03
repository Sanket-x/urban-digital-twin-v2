# Literature and existing-solution review

> **Citation integrity.** Every reference below is a real publication. Entries marked **Verified** were checked online on
> 2026-10-13 (title, authors, venue, year and DOI where available). Entries marked **Unverified** come from standard
> bibliographic knowledge and should be checked against the publisher page before final submission. No result,
> statistic or quotation in this project is taken from these papers unless it is cited explicitly.

## 1. Digital twins: concept and urban use

- **Origin of the term.** Grieves and Vickers describe a digital twin as a virtual counterpart linked to a physical
  system across its lifecycle, used to anticipate undesirable emergent behaviour [R1]. The defining feature is the
  *bidirectional link* between the physical and virtual systems.
- **Cities.** Batty argues that urban digital twins are useful but that cities are not machines: social systems
  are only partly predictable and models remain abstractions [R2]. Dembski et al. built a digital twin of Herrenberg,
  Germany (3D city model, space-syntax street network, mobility and wind simulations) for participatory planning [R3].
- **Transport.** Kušić, Schumann and Ivanjko built a SUMO-based digital twin of the Geneva motorway that ingests
  traffic-counter streams every minute to keep the simulation calibrated [R4]. This is closest to a "true" twin,
  with live data synchronisation.

**Implication for this project.** Without live sensor data, the system here is a **simulation-based digital-twin
prototype**. It has the virtual representation, scenario execution, measurement and decision-support parts, but not
the real-time physical-to-virtual synchronisation shown in [R4]. Every project document uses this wording.

## 2. Microscopic traffic simulation

- **SUMO** is an open-source microscopic, multimodal simulator maintained by DLR and the Eclipse Foundation [R5].
  It imports OpenStreetMap through `netconvert`, simulates car following (Krauß model [R6]) and lane changing, and
  can be controlled at run time through **TraCI** [R7] or the in-process **libsumo** library.
- **Calibration in Indian conditions.** Heterogeneous, non-lane-based traffic needs specific calibration of
  microsimulation models; Mathew and Radhakrishnan discuss this for signalised intersections [R8]. This project
  does **not** model mixed, lane-less traffic, which is a documented limitation.
- **Route choice.** Iterative dynamic user equilibrium (Gawron's method) is SUMO's standard assignment
  procedure [R9]. We tested it (`duaIterate.py`). At peak demand it oscillated between iterations, and each
  iteration costs a full simulation. For transparency and cost, the baseline uses free-flow habitual routes
  (§2.3 of `docs/METHODOLOGY.md` explains the trade-off).

## 3. Short-term traffic forecasting

- Vlahogianni, Karlaftis and Golias review three decades of short-term forecasting. They highlight that most work
  uses single-point motorway data and call for network-level, multivariate approaches and careful comparison with
  simple baselines [R10].
- Graph-based deep models such as DCRNN (diffusion convolution with recurrent sequence-to-sequence learning) report
  gains over baselines on large real sensor datasets [R11]. Such models need extensive real data and GPU training.
- Tree ensembles (Random Forests [R12]; gradient boosting [R13]) are strong, interpretable baselines for tabular
  features and are available in scikit-learn [R14].

**Implication.** With only synthetic simulation data, a deep spatio-temporal model would add complexity without a
credible benefit. We use scikit-learn models with explicit spatial features (upstream and downstream aggregates).
They are compared against persistence and historical-average baselines, with splits by simulation run to avoid
leakage.

## 4. Traffic-signal control and optimisation

- **Classical fixed-time design.** Webster's method sets cycle length and green splits from critical flow
  ratios [R15]. SUMO ships an implementation (`tlsCycleAdaptation.py`), which we use as a baseline.
- **Surveys.** Papageorgiou et al. review urban, freeway and route-guidance control strategies [R16]. Wei et al.
  survey signal-control methods from transportation engineering to reinforcement learning [R17].
- **Adaptive control.** Max-pressure control decides phases from upstream-minus-downstream queues and has
  throughput-optimality guarantees under assumptions [R18]. SUMO's built-in *actuated* control (gap-based phase
  extension) is the adaptive baseline we use.
- **Simulation-based optimisation.** When the objective (delay) is only available from noisy simulation, black-box
  search is common. The Cross-Entropy Method [R19] is simple, parallel and derivative-free, so we use it.

## 5. Incident management and rerouting

- Incident response combines information provision (variable message signs, navigation apps) and rerouting. A
  known risk of fully informed, synchronised rerouting is **route flapping**: everyone moves to the same
  alternative and congests it. Partial compliance and hysteresis are standard mitigations, and they are the
  parameters our optimiser tunes.
- User-equilibrium principles (Wardrop [R20]) explain why individually optimal choices need not minimise total
  network delay.

## 6. Open data

- OpenStreetMap is a peer-produced map database under the ODbL [R21]. Coverage in Indian cities is uneven. In our
  extract, under 1 % of ways have lane or speed tags and no traffic signals are mapped
  (`docs/DATASET_INVENTORY.md`).

## 7. Existing tools versus this project

| Existing solution | What it already provides | Gap relative to this project's goal |
|---|---|---|
| SUMO (+ osmWebWizard) [R5] | OSM import, random demand, simulation, GUI | No experiment framework, no paired statistical comparison, no forecasting or optimisation loop |
| Commercial suites (PTV Vissim/Visum, Aimsun) | Calibrated professional modelling | Paid licences; not reproducible by students |
| City traffic dashboards / navigation apps | Live congestion display and routing | Proprietary data and algorithms; cannot test "what-if" interventions |
| Research digital twins (e.g. [R4]) | Live calibration with sensor data | Need sensor feeds unavailable for Greater Noida |

**Defensible contribution (limited and specific).** A *reproducible, open, laptop-scale experimental framework*
that, for a real Greater Noida road network:

1. imports and validates the network with documented, testable assumptions (signals, speeds, left-hand traffic);
2. runs seeded, cached scenarios with incidents injected at run time;
3. evaluates **interventions against explicit baselines on held-out random seeds with paired statistics**:
   CEM-optimised signals vs. default, Webster and actuated control; congestion-aware and ML-predictive rerouting
   vs. no response and broadcast rerouting;
4. reports failures and limitations as prominently as improvements.

Neither SUMO, the dashboard, nor the individual algorithms are claimed as novel.

## 8. Literature used by version 2

- **Weather effects.** Hranac et al. measured rain, snow and low-visibility effects on loop-detector data from
  three US metropolitan areas: light rain reduced free-flow speed by about 2-3.6 % and rain by 6-9 % [R25].
  The Highway Capacity Manual 2010 (Exhibit 10-15) gives average capacity reductions of about 2 % for light rain
  (≤ 0.10 in/h), 14 % for heavy rain (> 0.25 in/h) and 10.5 % for visibility below 0.25 mi. SHRP 2-L08 gives
  speed factors of 0.94 (heavy rain) and 0.95 (minimal visibility) at 55 mi/h. Both are reproduced in an FHWA
  guide [R26]. These are US freeway values; the project applies them to urban arterials as a stated
  approximation and calibrates them into the driver model (FEATURES_V2 §3.4).
- **Adaptive signal control.** Max-pressure control [R18] serves, at each junction, the phase with the largest
  difference between upstream and downstream queues. It needs no demand knowledge and is proven to maximise
  throughput under idealised assumptions; later work questions whether those properties hold in realistic
  traffic. Experiment E4 tests it against fixed, Webster and actuated plans on held-out seeds.
- **Calibration practice.** The GEH statistic, with the target "GEH < 5 for more than 85 % of counts", is the
  common acceptance criterion for link flows in the UK transport appraisal guidance [R27]. The project's
  calibration tool reports it for field counts (FIELD_SURVEY_GUIDE).
- **Emissions and mixed traffic in SUMO.** SUMO's HBEFA-based emission models and its sub-lane model for
  vehicles sharing lanes are described in the SUMO documentation [R23]. Heterogeneous Indian traffic needs
  its own calibration [R8]; the mixed fleet here is uncalibrated.

## 9. Related traffic digital-twin work and gap analysis (update, October 2026)

This section answers the question "does this project already exist?". It summarises recent work on urban and
traffic digital twins, based on the abstracts and publisher records listed in the references (full texts were
not all available). Claims about what a paper does *not* cover refer only to its stated focus in the abstract.

### 9.1 Reviews that frame the field

| Ref | Work | Main points | Relevance to this project |
|---|---|---|---|
| R28 | Bhatia & Kumar (2026), scientometric review of digital twins in urban infrastructure and building management | Scopus 2018-2024; four pillars: urban resilience and disaster management, predictive maintenance and asset management, sustainable buildings and energy, urban planning and development; publication, citation, keyword and collaboration analysis | Places this project in the *urban planning and development / infrastructure* pillar; confirms digital twins are a growing field, but reviews publications rather than building a twin |
| R29 | Ge & Qin (2024), DT-ITS systematic review | Architectures, core structure, services across 32 ITS service categories, enabling technologies (data fusion, edge computing, federated learning, 5G) and implementation challenges | Framework vocabulary; our twin implements the simulation, prediction and decision layers on a laptop |
| R30 | Fu, ..., Di (2025), AI-powered urban transportation digital twin: methods and applications | Argues that a twin's added value over a classic simulator is its prediction and decision-making "brain" | Our design follows this: forecasting + intervention testing + ranked recommendations |
| R4 | Kušić, Schumann & Ivanjko (2023) | Motorway twin: real-time data streams synchronised with SUMO | Example of a data-connected twin; we lack live data, so this is our main gap |

### 9.2 Implemented traffic twins and closely related systems

| Ref | Work | What it does | Not the focus (relative to our questions) |
|---|---|---|---|
| R31 | Kumar et al. (2018), digital-twin-centric driver-intention prediction and congestion avoidance | Vehicle-level twin predicting driver intention to avoid congestion | City-level intervention testing, statistical evaluation |
| R32 | Saroj, Roy, Guin & Hunter (2021), connected-corridor real-time data-driven traffic twin | Corridor microsimulation fed by real-time volumes and signal indications (Atlanta, Chattanooga) | Forecasting and comparing interventions |
| R33 | Dasgupta, Rahman, Lidbe, Lu & Jones (2021; IEEE IoT J 2024) | Twin-based adaptive signal control tested in SUMO at several demand levels | Other intervention types, mixed traffic |
| R34 | Mobility Digital Twin (IEEE Internet of Things Journal, 2022) | Cloud-edge framework with human, vehicle and traffic twins; case study on personalised adaptive cruise control | Network-wide incident or planning decisions |
| R35 | Wang, Fennell, Poojary & Liu (2025), SUMO-based twin for conventional and electric vehicles | Motorway twin from loop, GPS-probe and toll data; 93.1 % speed and 97.1 % trip-length accuracy; CO2 within 0.8-2.4 % | Interventions and decision support |
| R36 | Abdallah & Alghamdi (2026), digital-twin-enabled AI for traffic management | GRU congestion forecasting + twin-validated signal control; reports 33 % better prediction and 15 % lower CO2 | Generalisation to unseen demand, other interventions, mixed traffic |
| R3 | Dembski et al. (2020), Herrenberg urban twin | City twin for planning and citizen participation | Traffic forecasting and optimisation |

### 9.3 Indian conditions and evaluation practice

| Ref | Work | Finding | How we use it |
|---|---|---|---|
| R8 | Mathew & Radhakrishnan (2010) | Microsimulation of non-lane-based heterogeneous traffic needs its own calibration | Basis for our "uncalibrated mixed fleet" caveat |
| R37 | Calibration of SUMO for Indian heterogeneous traffic (Chennai, 2 km segment) | SUMO can be calibrated to Indian traffic (sensitivity analysis, ANOVA, genetic algorithm; compared with VISSIM) | Supports using SUMO for Indian traffic; method for our future calibration |
| R38 | Zhang et al. (2020), GeneraLight | Most RL signal-control models are trained and tested on the same traffic flows, which causes overfitting and poor generalisation | Motivates our held-out-seed protocol; our CEM and max-pressure results show the same risk |
| R39 | Ben-Akiva, de Palma & Kaysi (1991) | Route information can backfire through *overreaction* and *concentration* (congestion moves to the alternative) | Theoretical basis for experiment E8 ("what if everyone takes the detour?") |

### 9.4 Gap and positioning

Traffic digital twins **already exist**; this project does not claim to invent them. The reviewed works each focus
on one part of the problem: a data-connected corridor or motorway (R4, R32, R35), one control method (R33, R36)
or a framework (R29, R30, R34). The gaps this project addresses are narrower:

1. **Robustness-first evaluation of AI interventions.** Every method is tuned on training seeds and judged on
   held-out seeds with paired statistics, and failures are reported. This exposes the generalisation problem
   noted in R38: our signal optimiser and max-pressure control looked good in tuning and gridlocked on unseen
   seeds, while simple actuated control was the most reliable.
2. **Several interventions compared on the same twin.** Signal plans, four rerouting policies, detour splits,
   ambulance pre-emption, demand policies and work-zone plans are ranked against each other, including
   "do nothing", with a rule that stops options from looking good by abandoning trips.
3. **Quantifying information overreaction (R39) as a planning tool.** E8 measures, per site, how much of the
   traffic a detour can absorb (best 50-75 % at the moderate site; 100 % backfires; any share harmful at the
   severe site) and the Detour Advisor turns this into a recommended split.
4. **Indian-conditions scenario library on open tools.** Mixed two-wheeler/auto/bus/truck traffic with SUMO's
   sub-lane model, waterlogging, VIP movement, local events and odd-even, which none of the reviewed twins
   cover; uncalibrated, as stated.
5. **Planned: real-data calibration.** Because no open Indian counts exist, a city with open counts (Madrid is
   the strongest verified candidate) will be used to calibrate and validate the twin, which addresses the main
   weakness compared with R4, R32 and R35.

## References

| # | Reference | Status |
|---|---|---|
| R1 | Grieves, M., & Vickers, J. (2017). Digital Twin: Mitigating Unpredictable, Undesirable Emergent Behavior in Complex Systems. In F.-J. Kahlen, S. Flumerfelt, & A. Alves (Eds.), *Transdisciplinary Perspectives on Complex Systems* (pp. 85–113). Springer, Cham. https://doi.org/10.1007/978-3-319-38756-7_4 | Verified (page range differs by source: 85–113 / 85–114) |
| R2 | Batty, M. (2018). Digital twins. *Environment and Planning B: Urban Analytics and City Science*, 45(5), 817–820. https://doi.org/10.1177/2399808318796416 | Verified |
| R3 | Dembski, F., Wössner, U., Letzgus, M., Ruddat, M., & Yamu, C. (2020). Urban Digital Twins for Smart Cities and Citizens: The Case Study of Herrenberg, Germany. *Sustainability*, 12(6), 2307. https://doi.org/10.3390/su12062307 | Verified |
| R4 | Kušić, K., Schumann, R., & Ivanjko, E. (2023). A digital twin in transportation: Real-time synergy of traffic data streams and simulation for virtualizing motorway dynamics. *Advanced Engineering Informatics*, 55, 101858. https://doi.org/10.1016/j.aei.2022.101858 | Verified |
| R5 | Alvarez Lopez, P., Behrisch, M., Bieker-Walz, L., Erdmann, J., Flötteröd, Y.-P., Hilbrich, R., Lücken, L., Rummel, J., Wagner, P., & Wießner, E. (2018). Microscopic Traffic Simulation using SUMO. *2018 21st International Conference on Intelligent Transportation Systems (ITSC)*, 2575–2582. https://doi.org/10.1109/ITSC.2018.8569938 | Verified |
| R6 | Krauß, S. (1998). *Microscopic Modeling of Traffic Flow: Investigation of Collision Free Vehicle Dynamics* (Doctoral thesis, University of Cologne; DLR-Forschungsbericht 98-08). | Unverified |
| R7 | Wegener, A., Piórkowski, M., Raya, M., Hellbrück, H., Fischer, S., & Hubaux, J.-P. (2008). TraCI: An Interface for Coupling Road Traffic and Network Simulators. *Proceedings of the 11th Communications and Networking Simulation Symposium (CNS'08)*, Ottawa, 155–163. | Verified (DOI not confirmed) |
| R8 | Mathew, T. V., & Radhakrishnan, P. (2010). Calibration of Microsimulation Models for Nonlane-Based Heterogeneous Traffic at Signalized Intersections. *Journal of Urban Planning and Development*, 136(1), 59–66. https://doi.org/10.1061/(ASCE)0733-9488(2010)136:1(59) | Verified |
| R9 | Gawron, C. (1998). An Iterative Algorithm to Determine the Dynamic User Equilibrium in a Traffic Simulation Model. *International Journal of Modern Physics C*, 9(3), 393–407. https://doi.org/10.1142/S0129183198000303 | Verified |
| R10 | Vlahogianni, E. I., Karlaftis, M. G., & Golias, J. C. (2014). Short-term traffic forecasting: Where we are and where we're going. *Transportation Research Part C*, 43, 3–19. https://doi.org/10.1016/j.trc.2014.01.005 | Verified |
| R11 | Li, Y., Yu, R., Shahabi, C., & Liu, Y. (2018). Diffusion Convolutional Recurrent Neural Network: Data-Driven Traffic Forecasting. *International Conference on Learning Representations (ICLR)*. arXiv:1707.01926 | Verified |
| R12 | Breiman, L. (2001). Random Forests. *Machine Learning*, 45(1), 5–32. https://doi.org/10.1023/A:1010933404324 | Unverified |
| R13 | Friedman, J. H. (2001). Greedy function approximation: A gradient boosting machine. *Annals of Statistics*, 29(5), 1189–1232. | Unverified |
| R14 | Pedregosa, F., et al. (2011). Scikit-learn: Machine Learning in Python. *Journal of Machine Learning Research*, 12, 2825–2830. | Unverified |
| R15 | Webster, F. V. (1958). *Traffic Signal Settings* (Road Research Technical Paper No. 39). London: HMSO. | Verified (bibliographic entry confirmed via citing works; original not available online) |
| R16 | Papageorgiou, M., Diakaki, C., Dinopoulou, V., Kotsialos, A., & Wang, Y. (2003). Review of road traffic control strategies. *Proceedings of the IEEE*, 91(12), 2043–2067. https://doi.org/10.1109/JPROC.2003.819610 | Verified |
| R17 | Wei, H., Zheng, G., Gayah, V., & Li, Z. (2019). A Survey on Traffic Signal Control Methods. arXiv:1904.08117. | Verified (arXiv record seen) |
| R18 | Varaiya, P. (2013). Max pressure control of a network of signalized intersections. *Transportation Research Part C*, 36. https://doi.org/10.1016/j.trc.2013.08.014 | Verified (DOI resolves to Transportation Research Part C, 2013; page numbers not confirmed) |
| R19 | de Boer, P.-T., Kroese, D. P., Mannor, S., & Rubinstein, R. Y. (2005). A Tutorial on the Cross-Entropy Method. *Annals of Operations Research*, 134(1), 19–67. | Verified |
| R20 | Wardrop, J. G. (1952). Some theoretical aspects of road traffic research. *Proceedings of the Institution of Civil Engineers*, Part II, 1(3), 325–362. | Unverified |
| R21 | Haklay, M., & Weber, P. (2008). OpenStreetMap: User-Generated Street Maps. *IEEE Pervasive Computing*, 7(4), 12–18. https://doi.org/10.1109/MPRV.2008.80 | Verified |
| R22 | United Nations. Sustainable Development Goals 11 and 9, targets 11.2 and 9.1. https://sdgs.un.org/goals/goal11 and https://sdgs.un.org/goals/goal9 | Verified (target wording checked via UN country-team and UNStats pages) |
| R23 | Eclipse SUMO documentation: OpenStreetMap import, TraCI/libsumo, `tlsCycleAdaptation.py`, Dynamic User Assignment, emission models (HBEFA), sub-lane model. https://sumo.dlr.de/docs/ | Verified |
| R24 | OpenStreetMap Foundation. Copyright and License. https://www.openstreetmap.org/copyright | Verified |
| R25 | Hranac, R., Sterzin, E., Krechmer, D., Rakha, H. A., & Farzaneh, M. (2006). *Empirical Studies on Traffic Flow in Inclement Weather*. U.S. Federal Highway Administration. https://ops.fhwa.dot.gov/publications/weatherempirical/ (repository record: https://vtechworks.lib.vt.edu/handle/10919/55110) | Verified (title, authors, year, publisher; Table ES.1 values checked) |
| R26 | U.S. Federal Highway Administration (2013). *Guide for Highway Capacity and Operations Analysis of Active Transportation and Demand Management Strategies*, Appendix A: Speed/Capacity for Weather (reproduces HCM 2010 Exhibit 10-15 and SHRP 2-L08 factors). https://ops.fhwa.dot.gov/publications/fhwahop13042/appa.htm | Verified (table values checked) |
| R27 | UK Department for Transport. *TAG Unit M3.1: Highway Assignment Modelling* (link-flow validation: GEH < 5 for > 85 % of counts). https://www.gov.uk/government/publications/tag-unit-m3-1-highway-assignment-modelling | Unverified (criterion confirmed via modelling reports citing the unit; check section 3.3 of the current edition) |
| R28 | Bhatia, M., & Kumar, V. (2026). The role of digital twin in urban infrastructure and building management: a global scientometric perspective. *Cluster Computing*, 29, article 38 (published online 19 Nov 2025). https://doi.org/10.1007/s10586-025-05813-z | Verified (publisher page and abstract) |
| R29 | Ge & Qin (2024). Digital twin intelligent transportation system (DT-ITS): A systematic review. *IET Intelligent Transport Systems*, 18(12), 2325-2358. https://doi.org/10.1049/itr2.12539 | Verified (title, venue, pages; first names not checked) |
| R30 | Fu, Y., Turkcan, M. K., Ghasemi, M., Mo, Z., Zang, C., Adhikari, A., Kostic, Z., Zussman, G., & Di, X. (2025). AI-Powered Urban Transportation Digital Twin: Methods and Applications. arXiv:2501.10396 | Verified (arXiv record; title changed in later versions) |
| R31 | Kumar, S. A. P., Madhumathi, R., Chelliah, P. R., Tao, L., & Wang, S. (2018). A novel digital twin-centric approach for driver intention prediction and traffic congestion avoidance. *Journal of Reliable Intelligent Environments*, 4(4), 199-209. https://doi.org/10.1007/s40860-018-0069-y | Verified (publisher record; abstract only) |
| R32 | Saroj, A., Roy, S., Guin, A., & Hunter, M. (2021). Development of a connected corridor real-time data-driven traffic digital twin simulation model. *Journal of Transportation Engineering, Part A: Systems*, 147(12). https://doi.org/10.1061/JTEPBS.0000599 | Verified (title, authors, venue via author profiles; DOI to be opened) |
| R33 | Dasgupta, S., Rahman, M., Lidbe, A. D., Lu, W., & Jones, S. L. (2021). A Transportation Digital-Twin Approach for Adaptive Traffic Control Systems. arXiv:2109.10863; journal follow-up: Dasgupta, Rahman & Jones (2024), Harnessing digital twin technology for adaptive traffic signal control, *IEEE Internet of Things Journal*, https://doi.org/10.1109/JIOT.2024.3420439 | Verified |
| R34 | Mobility Digital Twin: Concept, Architecture, Case Study, and Future Challenges (2022). *IEEE Internet of Things Journal*, IEEE Xplore document 9724183 | Unverified (title and venue confirmed; author list to be checked) |
| R35 | Wang, H., Fennell, C., Poojary, S., & Liu, M. (2025). A SUMO-Based Digital Twin for Evaluation of Conventional and Electric Vehicle Networks. arXiv:2507.10280 | Verified (arXiv abstract) |
| R36 | Abdallah, W., & Alghamdi, M. (2026). Digital twin-enabled AI for sustainable traffic management: real-time urban mobility optimization in smart cities. *PeerJ Computer Science*, 12, e3574. https://doi.org/10.7717/peerj-cs.3574 | Verified (publisher page and abstract) |
| R37 | Calibration of SUMO for Indian Heterogeneous Traffic Conditions. Springer book chapter (Lecture Notes series, vol. 69, pp. 199-214). https://link.springer.com/10.1007/978-981-15-3742-4_13 | Unverified (title, content and pages confirmed; full author list, year and series to be checked) |
| R38 | Zhang, H., et al. (2020). GeneraLight: Improving Environment Generalization of Traffic Signal Control via Meta Reinforcement Learning. arXiv:2009.08052 | Verified (arXiv record and abstract) |
| R39 | Ben-Akiva, M., de Palma, A., & Kaysi, I. (1991). Dynamic network models and driver information systems. *Transportation Research Part A*, 25(5), 251-266 | Verified (TRID record) |
