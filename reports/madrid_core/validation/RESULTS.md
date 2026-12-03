# Madrid measured-data validation

Generated: 2026-11-16T08:33:30.178323+00:00

Application updates are on hold. These models are isolated research artifacts.

April-July train; August selection; September test. Known detectors, unseen dates.

| Target / error unit | Horizon | Model MAE | Baseline MAE | Baseline | Interval coverage (nominal 80%) |
|---|---|---|---|---|---|
| count / vehicles/15min | 15 min | 12.272 | 15.987 | persistence | 79.0% |
| count / vehicles/15min | 30 min | 13.370 | 21.169 | persistence | 84.2% |
| ocupacion / percentage points | 15 min | 1.878 | 2.298 | persistence | 74.7% |
| ocupacion / percentage points | 30 min | 1.973 | 2.684 | persistence | 76.6% |
| vmed / km/h (reported speeds) | 15 min | 3.168 | 3.906 | persistence | 78.1% |
| vmed / km/h (reported speeds) | 30 min | 3.578 | 4.968 | persistence | 78.9% |

MAE is an error in the stated unit, not an accuracy percentage.

## Protocol

- Timestamp joins require exactly t+h; missing intervals are never bridged.
- Invalid, incomplete integration and unavailable speed records are excluded as targets.
- Historical profiles use training observations only, with leave-one-out training encoding.
- Two predeclared tree models are compared on August MAE; September never selects a model.
- Baselines use the same target rows and fall back to historical profiles for missing inputs.
- Confidence intervals resample paired daily MAE differences (2,000 draws).
- Input outages mask all dynamic features at 10% and 20% of test detector/issuance rows.
- These are random input outages, not persistent whole-station failures.
- Model artifacts require the versioned feature builder and original training profile for inference.

## Limits

- One city, one chronological split; spatial generalization is not measured here.
- Positive reported speeds only; no claim about urban zero/unavailable speed readings.
- Forecast issuance assumes receipt of a completed interval; reporting latency is unmodelled.
- Interval coverage can deteriorate under seasonal drift; empirical coverage is reported.
- No field-control trial: traffic-control improvements remain simulation estimates.
- No simulation models, network files, app code or legacy experiment tables were replaced.

Reproduce: `.venv/Scripts/python.exe scripts/madrid_validate.py`.
SHA-256 input/code hashes and all metrics are in evidence.json.
