# Madrid calibration audit

Generated 2026-11-16T08:46:22.881757+00:00

Frozen milestone checksums verified; calibration and held-out road denominators preserved.

| Model | Road set | Runs | Mean GEH pass share | Minimum | Maximum |
|---|---|---|---|---|---|
| meso | calibration | 4 | 97.7% | 96.9% | 98.5% |
| meso | validation | 4 | 43.9% | 42.4% | 45.5% |
| micro | calibration | 5 | 83.1% | 77.9% | 87.0% |
| micro | validation | 5 | 39.4% | 36.4% | 42.4% |

Release gates: {'meso': False, 'micro': False}. Neither candidate is installed in the application.

## Later dates

Fixed April-July fitted profile vs September weekdays, 08:00-09:00; NOT a day-specific replay

Weekdays evaluated: 22. Mean pass shares: {'calibration': 0.6222663203608512, 'validation': 0.2873318170314833}.
Road counts per day are in calibration_later_days.csv; incomplete roads are explicitly unscored.

## Remaining limitations

- Unseen-road route choice remains weak in both model types.
- Legacy micro physical-quality audit: {'source': 'experiments/madrid/micro/search2/s1_07/stats.xml', 'sha256': 'c52ada7100205f5272d1ffd4b956b022b791d6fc7c8dad0aa7bf67ba334bcedc', 'collision_events': 104046, 'tau_seconds': 0.7, 'step_seconds': 1.0, 'passed': False, 'note': 'Simulator collision events, not unique real-world accidents. tau is below the time step; compatibility experiments are required.'}.
- Micro queues and entry losses require isolated experiments, selected on calibration roads only.
- Existing spatial holdouts have been reported repeatedly; do not describe them as untouched tests.
- Later-day fixed-profile comparisons do not establish day-specific replay accuracy.
- Teleport timeout stays at 300 seconds; skipping long queues is not a calibration improvement.
