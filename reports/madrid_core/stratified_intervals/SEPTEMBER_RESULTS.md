# Day/night uncertainty evaluation

retrospective development

Frozen point forecasts; daily radii use only outcomes observed before that day's midnight.
Day/night labels use the target's local clock, not an unknown outcome. Units match each target.

| Cohort | Target | Ahead | Global day | New day | Global night | New night | New overall | All pass |
|---|---|---|---|---|---|---|---|---|
| core | count | 15 min | 71.97% | 79.54% | 89.10% | 79.72% | 79.62% | True |
| core | count | 30 min | 72.51% | 79.87% | 88.94% | 79.84% | 79.86% | True |
| core | ocupacion | 15 min | 70.07% | 78.50% | 90.12% | 79.51% | 78.95% | True |
| core | ocupacion | 30 min | 70.37% | 78.75% | 90.08% | 79.57% | 79.12% | True |
| core | vmed | 15 min | 82.32% | 79.05% | 75.70% | 79.63% | 79.32% | True |
| core | vmed | 30 min | 81.42% | 79.31% | 77.03% | 79.53% | 79.41% | True |
| transfer | count | 15 min | 72.37% | 79.73% | 88.36% | 79.98% | 79.84% | True |
| transfer | count | 30 min | 72.97% | 79.97% | 88.10% | 80.09% | 80.03% | True |
| transfer | ocupacion | 15 min | 69.46% | 78.64% | 90.34% | 79.78% | 79.17% | True |
| transfer | ocupacion | 30 min | 69.81% | 78.78% | 90.19% | 79.83% | 79.26% | True |
| transfer | vmed | 15 min | 81.18% | 78.78% | 76.27% | 79.45% | 79.09% | True |
| transfer | vmed | 30 min | 80.12% | 78.86% | 77.80% | 79.34% | 79.08% | True |

The prespecified empirical acceptance band is 78%-82% overall AND in each day/night period.
Widths, sample counts and daily-bootstrap intervals are in the evidence JSON.
September cohorts were already inspected; these new results are development evidence, not fresh confirmation.
The unchanged method is registered for October, whose outcomes have not been inspected.
