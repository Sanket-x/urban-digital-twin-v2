# Day/night uncertainty evaluation

registered temporal confirmation

Frozen point forecasts; daily radii use only outcomes observed before that day's midnight.
Day/night labels use the target's local clock, not an unknown outcome. Units match each target.

| Cohort | Target | Ahead | Global day | New day | Global night | New night | New overall | All pass |
|---|---|---|---|---|---|---|---|---|
| core | count | 15 min | 72.70% | 79.98% | 89.06% | 80.10% | 80.03% | True |
| core | count | 30 min | 72.92% | 79.97% | 88.85% | 80.16% | 80.06% | True |
| core | ocupacion | 15 min | 71.14% | 80.04% | 91.07% | 80.15% | 80.09% | True |
| core | ocupacion | 30 min | 71.28% | 80.00% | 90.94% | 80.19% | 80.09% | True |
| core | vmed | 15 min | 83.80% | 80.06% | 75.63% | 79.64% | 79.86% | True |
| core | vmed | 30 min | 82.66% | 79.97% | 76.80% | 79.65% | 79.82% | True |

The prespecified empirical acceptance band is 78%-82% overall AND in each day/night period.
Widths, sample counts and daily-bootstrap intervals are in the evidence JSON.
September supplied retrospective development evidence. These October outcomes were first scored after registration.
All six tasks and all three groups per task span 31 October evaluation days; 18/18 coverage checks pass their fixed gates.
