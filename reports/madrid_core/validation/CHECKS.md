# Verification record

16 November 2026. Application edits remain deferred.

- Focused evaluation/simulation/protocol/archive tests: **38 passed** as part of the core suite (27 preceding, 11 continuation).
- Latest core regression run: **163 passed, 5 skipped**, 18.46 seconds. `core_tests.xml` is the machine-readable result.
  This excludes the existing API, dashboard and real-data API test modules. The five skips are opt-in browsers.
- Ruff passes on the new experiment modules, scripts and tests.
- Forecast input/code SHA-256 hashes verified after execution.
- Both frozen calibration milestone checksum manifests verified by `madrid_audit.py`.
- Calibration audit preserves the exact 131 calibration / 33 validation road denominators in every frozen seed.
- Generated evidence overview figure visually inspected.
- Adaptive-interval test proves future residuals cannot affect intervals before they become available.
- Exploratory past-only adaptive intervals achieve 79.0-79.8% coverage against an 80% nominal target;
  they were added after inspecting the original coverage. A separate-detector confirmation now passes
  all six predeclared marginal-coverage checks (78.94%-80.00%); a new-month confirmation is still pending.
- Dual route-flow optima match independently calculated scalar solutions in the solver tests.
- Separate day/night residual calibration passes all 36 development checks (78.50%-80.09% coverage).
  Both September cohorts were already inspected; these results are retrospective. The v2 rule and
  unchanged point models are registered before October outcomes. The new month remains pending.
- Day/night calibration tests exclude future, same-day, out-of-window and other-period residuals.
- Missing-road context tests prove a road's own count cannot enter its features or fallback estimate.
- All 1,312 original calibration/validation target rows reproduce exactly from the wider data.
- One-sided entry-capacity penalties match independently solved active/inactive scalar optima;
  their calibration-fold selection did not improve the fitted route candidate.
- Free-lane insertion preserves all route paths, vehicles and departure times.
- October clock handling excludes ambiguous timestamps; the new-month test is blocked by DNS failure, not marked passed.
- Seven of eight merge hypotheses have nearby pre-study municipal signal heads. Movement control,
  priority and timing are not verified; explicit assumed signal-phase experiments worsened fit.
- Route-quality tests preserve exact endpoint roads and prohibit unsupported shortcut turns.
- Regional sampling metadata recover all 8,312 saved records exactly. Regional fitting excludes all
  core detector IDs and all core-matched regional roads. Its updated prior did not improve local CV.
- A direct label-isolation test changes excluded calibration and held-out labels and proves that
  fit responses, scale, historical-year bridge and prior weights remain unchanged.
- The October helper rejects a wrong-month archive before copying or scoring. Full-month date checks
  and frozen-model checks remain in the existing registered runners.

## Application test runtime limitation

The broad suite was interrupted after making no progress on its first API request. A separate, bounded
diagnostic of `tests/test_api.py::test_status_and_config` reproduced a hang and timed out after 60 seconds.
The 20-second faulthandler trace showed the worker inside Python 3.11 Windows `socket.socketpair` /
`socket.accept`, called by `asyncio` while creating AnyIO's TestClient event loop. It had not reached
application request handling. This does not establish an application regression or a successful API check.
No environment-wide networking changes or application edits were made to work around it.

## Reproduce the completed core checks

```powershell
.venv/Scripts/python.exe -m pytest -q --ignore=tests/test_api.py --ignore=tests/test_api_v2.py --ignore=tests/test_dashboard.py --ignore=tests/test_realdata.py --junitxml=reports/madrid_core/validation/core_tests.xml
.venv/Scripts/python.exe -m ruff check src/experiments/madrid_validation.py scripts/madrid_validate.py scripts/madrid_audit.py scripts/madrid_calibration_search.py scripts/madrid_micro_timestep.py scripts/madrid_micro_strict.py scripts/madrid_merge_trial.py scripts/madrid_online_intervals.py scripts/madrid_evidence_report.py tests/test_madrid_validation.py tests/test_madrid_calibration_search.py
```
