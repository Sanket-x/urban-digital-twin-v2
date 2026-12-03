# Madrid validation retry: route consistency and movement counters

17 November 2026. Application integration remains deferred.

**85% gate: not met.** The original rule requires at least 29/33 held-out roads with GEH < 5 on every registered seed, with zero collision events.
All original road groups, observed targets and total-edge-flow scores are unchanged. Warm-up remains 60 minutes, time step 0.5 seconds and teleport timeout 300 seconds.

## Measurement audit

Source descriptions identify movement-specific counters on three calibration roads and one held-out road. The old edge average can mix different movements or a turn with an unqualified counter.
This supports a measurement-operator hypothesis; the precise lane coverage has not been verified in the field.

| Road | Source detector IDs | Description issue | Treatment |
|---|---|---|---|
| -282463898#0 | 5592, 11350 | Straight and turn to Santa Maria Magdalena averaged | Separate calibration movement constraints |
| 255327663#5 | 4626 | Explicit left turn to Eugenio Salazar | Calibration turn constraint |
| 44334522#1 | 5545, 5575 | E-S turn and unqualified counter averaged | Two calibration-only coverage hypotheses |
| 355507708#1 | 3912, 11352 | Unqualified counter and left turn to Alfonso XIII averaged | Held-out scoring untouched; flagged for verification |

The five individual calibration targets reproduce the three original road averages exactly. Their source readings were filtered to calibration detector IDs before movement targets were computed.
For example, the Alfonso XIII straight and turn counters are 587.250 and 475.625 veh/h. The frozen average is 531.438 veh/h; if these are disjoint movements, their combined flow is 1,062.875 veh/h. Treating their average as the whole-road flow therefore imposes a different physical quantity.
Movement incidence counts legal contiguous route passages; the original road-level scoring is retained, so this correction cannot create a pass by changing the denominator or target.

## Calibration-only experiments

Four route models preserve prior route shares inside independent, exact directed OD, 250m endpoint or 500m endpoint groups. Boundary portals retain exact edge identity and direction.
Each was tested with and without removing the three ambiguous roads from direct fitting. Every road remained in cross-validation scoring. Existing pseudo-count predictions were unchanged, so quarantine did not remove all indirect influence of those references.

| Route grouping | Direct ambiguous constraints removed | Calibration CV GEH pass | CV MAE (veh/h) |
|---|---|---|---|
| independent | False | 49.6% | 210.83 |
| independent | True | 48.9% | 209.77 |
| exact_od | False | 48.9% | 211.54 |
| exact_od | True | 47.3% | 209.53 |
| zone_250 | False | 47.3% | 214.71 |
| zone_250 | True | 47.3% | 210.48 |
| zone_500 | False | 45.0% | 216.71 |
| zone_500 | True | 45.8% | 209.50 |

No grouping/quarantine candidate beat the reproduced control; that family was rejected before new simulation.
Separate movement constraints were then compared. An unqualified counter was tested as total traffic or straight traffic; this ambiguity was selected using calibration folds only.

| Movement model | Calibration CV GEH pass | CV MAE (veh/h) |
|---|---|---|
| original_edge_mean | 49.6% | 210.83 |
| named_turns_unqualified_total | 49.6% | 210.20 |
| named_turns_unqualified_straight | 48.9% | 209.08 |

All folds converged. The total-traffic interpretation tied the baseline pass rate and slightly reduced MAE, so the registered tie-break selected it for SUMO.
Its fitted route counts pass 17/33 held-out roads before simulation. This is an estimate, not an actual simulation result.

## Actual SUMO results

Two signal plans were evaluated on seed 1. Selection required zero collisions, then calibration-road fit. The selected plan was repeated on seeds 2 and 3 without retuning.

| Seed | Calibration pass | Held-out pass | Roads passing | Collisions | Teleports | Not inserted | Waiting (veh-h) |
|---|---|---|---|---|---|---|---|
| 1 | 66.4% | 42.4% | 14/33 | 0 | 134 | 4834 | 556.8 |
| 2 | 67.9% | 42.4% | 14/33 | 0 | 139 | 5439 | 653.1 |
| 3 | 65.6% | 42.4% | 14/33 | 0 | 125 | 4797 | 603.3 |

Selected signal plan: **retimed**.
The other plan (original) had 0 collision events, 58.0% calibration pass rate and 264 teleports.

## Decision and limits

The retry does not establish the 85% requirement and is not installed in the application.
The known counter-coverage ambiguity remains a real validation issue. Correcting the one flagged held-out road alone cannot explain the full spatial gap, and its target was not altered.
Independent movement/OD evidence is still needed to distinguish route assignments; exact lane coverage for the four flagged roads is a concrete next verification item.
The spatial test has been repeatedly inspected during development. Any eventual success needs fresh confirmation. October point-model and uncertainty confirmations remain separate and unchanged.

Checks: **177 passed, 5 skipped, 0 failed**. API, API-v2, dashboard and realdata test files remain excluded; the five opt-in browser tests were skipped.
All 117 protected application, model and frozen-protocol hashes match the pre-validation baseline.
New tests verify route-group mass conservation, unchanged independent-route incidence, valid priors, contiguous turn passages, repeated crossings, duplicate counters and count-independent ambiguity detection.

## Sources and reproduction

The detector descriptions and counts come from the cached official municipal data; the file hashes are in each protocol.
[Madrid location data](https://datos.madrid.es/dataset/202468-0-intensidad-trafico/information) · [Historical measurement fields](https://datos.madrid.es/FWProjects/egob/contenidos/datasets/ficheros/Estructura%20y%20contenido-del%20fichero%20CSV.pdf) · [SUMO edge measures](https://sumo.dlr.de/docs/Simulation/Output/Lane-_or_Edge-based_Traffic_Measures.html)

```powershell
.venv/Scripts/python.exe scripts/madrid_structural_retry.py
.venv/Scripts/python.exe scripts/madrid_movement_fit.py
.venv/Scripts/python.exe scripts/madrid_candidate_validate.py --fit-folder reports/madrid_core/movement_fit --name movement_counts
.venv/Scripts/python.exe -m pytest --ignore=tests/test_api.py --ignore=tests/test_api_v2.py --ignore=tests/test_dashboard.py --ignore=tests/test_realdata.py -q
.venv/Scripts/python.exe scripts/madrid_structural_retry_report.py
```
