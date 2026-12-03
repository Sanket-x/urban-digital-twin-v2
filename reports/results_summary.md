# Experiment results summary (auto-generated 2026-10-13)

All numbers below come from `reports/tables/*.csv`, written by the experiment code. Traffic demand is SYNTHETIC; results describe the simulation model, not observed traffic.

## E0 - Baseline per demand level (test seeds, default signals, no incident)

| demand_level | metric | n | mean | sd | ci95_lo | ci95_hi |
|---|---|---|---|---|---|---|
| low | total_delay_veh_h | 10 | 14.92 | 0.56 | 14.52 | 15.32 |
| medium | total_delay_veh_h | 10 | 35.92 | 2.09 | 34.42 | 37.41 |
| peak | total_delay_veh_h | 10 | 70.12 | 8.78 | 63.84 | 76.40 |
| low | mean_travel_time_s | 10 | 413.08 | 5.29 | 409.30 | 416.87 |
| medium | mean_travel_time_s | 10 | 423.47 | 5.89 | 419.26 | 427.69 |
| peak | mean_travel_time_s | 10 | 450.11 | 13.34 | 440.57 | 459.66 |
| low | throughput_veh_h | 10 | 887.20 | 32.24 | 864.14 | 910.26 |
| medium | throughput_veh_h | 10 | 1769.80 | 40.11 | 1741.10 | 1798.50 |
| peak | throughput_veh_h | 10 | 2480.40 | 47.74 | 2446.25 | 2514.55 |
| low | mean_halting_veh | 10 | 3.40 | 0.25 | 3.22 | 3.58 |
| medium | mean_halting_veh | 10 | 8.24 | 1.00 | 7.52 | 8.95 |
| peak | mean_halting_veh | 10 | 21.15 | 4.02 | 18.27 | 24.02 |
| low | teleports | 10 | 0.10 | 0.32 | -0.13 | 0.33 |
| medium | teleports | 10 | 0.20 | 0.63 | -0.25 | 0.65 |
| peak | teleports | 10 | 0.50 | 0.85 | -0.11 | 1.11 |

## E1 - Congestion forecasting (mean relative speed over the next 5 min)

| split | model | mae | rmse | r2 | macro_f1 | mae_changing | mae_near_incident |
|---|---|---|---|---|---|---|---|
| validation | persistence | 0.0849 | 0.1328 | 0.4245 | 0.7056 | 0.2007 | 0.0861 |
| validation | historical | 0.0681 | 0.1112 | 0.5965 | 0.6890 | 0.1220 | 0.0686 |
| validation | ridge | 0.0751 | 0.1130 | 0.5832 | 0.6648 | 0.1498 | 0.0762 |
| validation | random_forest | 0.0643 | 0.0999 | 0.6741 | 0.7335 | 0.1235 | 0.0676 |
| validation | hist_gbm | 0.0637 | 0.0992 | 0.6786 | 0.7394 | 0.1219 | 0.0678 |
| test | persistence | 0.0839 | 0.1318 | 0.4089 | 0.7110 | 0.1996 | 0.1002 |
| test | historical | 0.0656 | 0.1059 | 0.6184 | 0.6995 | 0.1181 | 0.1018 |
| test | ridge | 0.0742 | 0.1123 | 0.5704 | 0.6634 | 0.1501 | 0.1136 |
| test | random_forest | 0.0633 | 0.0988 | 0.6674 | 0.7342 | 0.1222 | 0.0886 |
| test | hist_gbm | 0.0627 | 0.0981 | 0.6721 | 0.7456 | 0.1210 | 0.0856 |

Selected model (validation MAE): **hist_gbm**. 80% prediction interval coverage on test: 0.805 (mean width 0.200).

## E2 - Signal plans, paired differences on test seeds (objective J, veh·h)

| demand_level | baseline | arm | n_pairs | baseline_mean | arm_mean | mean_diff | diff_ci95_lo | diff_ci95_hi | mean_pct_change | t_test_p | wins | losses |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| low | default | webster | 10 | 14.93 | 11.70 | -3.22 | -3.46 | -2.98 | -21.58 | 0.00 | 10 | 0 |
| low | default | actuated | 10 | 14.93 | 11.33 | -3.60 | -3.87 | -3.33 | -24.09 | 0.00 | 10 | 0 |
| low | default | cem_peak | 10 | 14.93 | 12.86 | -2.06 | -2.29 | -1.84 | -13.84 | 0.00 | 10 | 0 |
| medium | default | webster | 10 | 35.93 | 28.01 | -7.92 | -8.73 | -7.11 | -21.96 | 0.00 | 10 | 0 |
| medium | default | actuated | 10 | 35.93 | 27.74 | -8.19 | -9.35 | -7.03 | -22.71 | 0.00 | 10 | 0 |
| medium | default | cem_peak | 10 | 35.93 | 30.96 | -4.97 | -5.64 | -4.30 | -13.76 | 0.00 | 10 | 0 |
| peak | default | webster | 10 | 70.17 | 48.98 | -21.18 | -28.03 | -14.33 | -29.51 | 0.00 | 10 | 0 |
| peak | default | actuated | 10 | 70.17 | 46.94 | -23.22 | -27.47 | -18.97 | -32.77 | 0.00 | 10 | 0 |
| peak | default | cem_peak | 10 | 70.17 | 123.17 | 53.00 | -53.65 | 159.66 | 73.30 | 0.29 | 8 | 2 |
| low | actuated | default | 10 | 11.33 | 14.93 | 3.60 | 3.33 | 3.87 | 31.86 | 0.00 | 0 | 10 |
| low | actuated | webster | 10 | 11.33 | 11.70 | 0.37 | 0.26 | 0.49 | 3.34 | 0.00 | 0 | 10 |
| low | actuated | cem_peak | 10 | 11.33 | 12.86 | 1.53 | 1.42 | 1.65 | 13.54 | 0.00 | 0 | 10 |
| medium | actuated | default | 10 | 27.74 | 35.93 | 8.19 | 7.03 | 9.35 | 29.65 | 0.00 | 0 | 10 |
| medium | actuated | webster | 10 | 27.74 | 28.01 | 0.27 | -0.50 | 1.04 | 1.11 | 0.45 | 2 | 8 |
| medium | actuated | cem_peak | 10 | 27.74 | 30.96 | 3.22 | 2.57 | 3.87 | 11.72 | 0.00 | 0 | 10 |
| peak | actuated | default | 10 | 46.94 | 70.17 | 23.22 | 18.97 | 27.47 | 49.63 | 0.00 | 0 | 10 |
| peak | actuated | webster | 10 | 46.94 | 48.98 | 2.04 | -3.76 | 7.84 | 5.22 | 0.45 | 3 | 7 |
| peak | actuated | cem_peak | 10 | 46.94 | 123.17 | 76.23 | -30.01 | 182.46 | 154.97 | 0.14 | 0 | 10 |

## E2b - Robust CEM (post-hoc), paired differences on FRESH seeds 21-30 (objective J, veh·h)

| demand_level | baseline | arm | n_pairs | baseline_mean | arm_mean | mean_diff | diff_ci95_lo | diff_ci95_hi | mean_pct_change | t_test_p | wins | losses |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| low | default | webster | 10 | 14.67 | 11.46 | -3.21 | -3.50 | -2.93 | -21.87 | 0.00 | 10 | 0 |
| low | default | actuated | 10 | 14.67 | 11.07 | -3.60 | -3.89 | -3.32 | -24.52 | 0.00 | 10 | 0 |
| low | default | cem_peak | 10 | 14.67 | 12.60 | -2.07 | -2.40 | -1.74 | -14.07 | 0.00 | 10 | 0 |
| low | default | cem_robust_peak | 10 | 14.67 | 11.87 | -2.80 | -3.14 | -2.46 | -19.03 | 0.00 | 10 | 0 |
| medium | default | webster | 10 | 34.71 | 27.48 | -7.22 | -7.69 | -6.75 | -20.79 | 0.00 | 10 | 0 |
| medium | default | actuated | 10 | 34.71 | 27.10 | -7.60 | -8.29 | -6.92 | -21.92 | 0.00 | 10 | 0 |
| medium | default | cem_peak | 10 | 34.71 | 30.58 | -4.13 | -4.99 | -3.27 | -11.84 | 0.00 | 10 | 0 |
| medium | default | cem_robust_peak | 10 | 34.71 | 28.99 | -5.71 | -6.47 | -4.96 | -16.47 | 0.00 | 10 | 0 |
| peak | default | webster | 10 | 65.94 | 46.19 | -19.75 | -23.83 | -15.67 | -29.56 | 0.00 | 10 | 0 |
| peak | default | actuated | 10 | 65.94 | 46.13 | -19.81 | -24.03 | -15.60 | -29.75 | 0.00 | 10 | 0 |
| peak | default | cem_peak | 10 | 65.94 | 62.52 | -3.42 | -29.24 | 22.40 | -5.15 | 0.77 | 9 | 1 |
| peak | default | cem_robust_peak | 10 | 65.94 | 118.99 | 53.05 | -69.75 | 175.85 | 78.30 | 0.35 | 8 | 2 |
| low | actuated | default | 10 | 11.07 | 14.67 | 3.60 | 3.32 | 3.89 | 32.56 | 0.00 | 0 | 10 |
| low | actuated | webster | 10 | 11.07 | 11.46 | 0.39 | 0.31 | 0.47 | 3.50 | 0.00 | 0 | 10 |
| low | actuated | cem_peak | 10 | 11.07 | 12.60 | 1.53 | 1.34 | 1.72 | 13.85 | 0.00 | 0 | 10 |
| low | actuated | cem_robust_peak | 10 | 11.07 | 11.87 | 0.80 | 0.71 | 0.90 | 7.26 | 0.00 | 0 | 10 |
| medium | actuated | default | 10 | 27.10 | 34.71 | 7.60 | 6.92 | 8.29 | 28.20 | 0.00 | 0 | 10 |
| medium | actuated | webster | 10 | 27.10 | 27.48 | 0.38 | -0.38 | 1.15 | 1.56 | 0.29 | 1 | 9 |
| medium | actuated | cem_peak | 10 | 27.10 | 30.58 | 3.47 | 2.37 | 4.58 | 13.04 | 0.00 | 0 | 10 |
| medium | actuated | cem_robust_peak | 10 | 27.10 | 28.99 | 1.89 | 1.62 | 2.16 | 6.98 | 0.00 | 0 | 10 |
| peak | actuated | default | 10 | 46.13 | 65.94 | 19.81 | 15.60 | 24.03 | 43.47 | 0.00 | 0 | 10 |
| peak | actuated | webster | 10 | 46.13 | 46.19 | 0.06 | -3.03 | 3.15 | 0.67 | 0.97 | 3 | 7 |
| peak | actuated | cem_peak | 10 | 46.13 | 62.52 | 16.40 | -10.62 | 43.41 | 38.33 | 0.20 | 2 | 8 |
| peak | actuated | cem_robust_peak | 10 | 46.13 | 118.99 | 72.86 | -50.61 | 196.34 | 162.45 | 0.21 | 1 | 9 |

## E3 - Rerouting grid search on training seeds (best 8 of 24 settings)

| compliance | period | min_gain | mean_ratio | worst_ratio | mean_objective | teleports | runs |
|---|---|---|---|---|---|---|---|
| 0.750 | 180.000 | 0.100 | 1.208 | 2.596 | 101.425 | 325.000 | 18.000 |
| 0.250 | 180.000 | 0.250 | 1.407 | 3.980 | 126.825 | 480.000 | 18.000 |
| 0.500 | 60.000 | 0.100 | 1.413 | 5.371 | 111.759 | 351.000 | 18.000 |
| 0.500 | 180.000 | 0.100 | 1.414 | 4.006 | 124.687 | 483.000 | 18.000 |
| 0.750 | 300.000 | 0.100 | 1.466 | 3.877 | 125.362 | 441.000 | 18.000 |
| 1.000 | 60.000 | 0.250 | 1.477 | 3.605 | 122.564 | 449.000 | 18.000 |
| 0.500 | 300.000 | 0.100 | 1.506 | 4.608 | 122.955 | 392.000 | 18.000 |
| 0.500 | 60.000 | 0.250 | 1.513 | 4.580 | 112.190 | 340.000 | 18.000 |

## E3 - Extra delay caused by each closure (baseline response vs. no incident)

| site | demand_level | n | mean | sd | ci95_lo | ci95_hi |
|---|---|---|---|---|---|---|
| mild | medium | 10 | 4.62 | 2.20 | 3.05 | 6.20 |
| mild | peak | 10 | 27.29 | 64.76 | -19.04 | 73.62 |
| moderate | medium | 10 | 3.25 | 1.26 | 2.34 | 4.15 |
| moderate | peak | 10 | 21.50 | 9.38 | 14.79 | 28.21 |
| severe | medium | 10 | 15.70 | 4.29 | 12.63 | 18.76 |
| severe | peak | 10 | 89.02 | 71.47 | 37.89 | 140.14 |

## E3 - Incident response vs. baseline 'none', paired on test seeds (objective J, veh·h)

| site | demand_level | arm | n_pairs | baseline_mean | arm_mean | mean_diff | diff_ci95_lo | diff_ci95_hi | mean_pct_change | t_test_p | wins | losses |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mild | medium | broadcast | 10 | 40.56 | 40.71 | 0.16 | -1.01 | 1.32 | 0.34 | 0.77 | 3 | 7 |
| mild | medium | dynamic | 10 | 40.56 | 40.38 | -0.18 | -2.52 | 2.16 | -0.32 | 0.87 | 9 | 1 |
| mild | medium | predictive | 10 | 40.56 | 40.05 | -0.51 | -1.20 | 0.18 | -1.23 | 0.13 | 7 | 3 |
| mild | medium | site_tuned | 10 | 40.56 | 42.12 | 1.56 | -3.63 | 6.75 | 4.13 | 0.51 | 7 | 3 |
| mild | peak | broadcast | 10 | 97.45 | 78.03 | -19.42 | -65.42 | 26.58 | -5.66 | 0.36 | 5 | 5 |
| mild | peak | dynamic | 10 | 97.45 | 148.81 | 51.35 | -56.15 | 158.86 | 85.81 | 0.31 | 5 | 5 |
| mild | peak | predictive | 10 | 97.45 | 111.97 | 14.52 | -34.10 | 63.14 | -0.61 | 0.52 | 9 | 1 |
| mild | peak | site_tuned | 10 | 97.45 | 141.67 | 44.21 | -85.61 | 174.03 | 79.55 | 0.46 | 6 | 4 |
| moderate | medium | broadcast | 10 | 39.18 | 38.90 | -0.28 | -0.65 | 0.09 | -0.71 | 0.12 | 7 | 3 |
| moderate | medium | dynamic | 10 | 39.18 | 38.49 | -0.69 | -2.88 | 1.49 | -1.83 | 0.49 | 7 | 3 |
| moderate | medium | predictive | 10 | 39.18 | 37.12 | -2.06 | -2.62 | -1.50 | -5.21 | 0.00 | 10 | 0 |
| moderate | medium | site_tuned | 10 | 39.18 | 39.02 | -0.16 | -2.60 | 2.28 | -0.56 | 0.89 | 7 | 3 |
| moderate | peak | broadcast | 10 | 91.66 | 91.47 | -0.19 | -8.16 | 7.78 | -0.04 | 0.96 | 5 | 5 |
| moderate | peak | dynamic | 10 | 91.66 | 110.29 | 18.63 | -33.31 | 70.56 | 22.34 | 0.44 | 7 | 3 |
| moderate | peak | predictive | 10 | 91.66 | 69.51 | -22.15 | -28.79 | -15.51 | -23.46 | 0.00 | 10 | 0 |
| moderate | peak | site_tuned | 10 | 91.66 | 152.64 | 60.97 | -32.40 | 154.34 | 70.51 | 0.17 | 6 | 4 |
| severe | medium | broadcast | 10 | 51.63 | 46.10 | -5.53 | -9.48 | -1.58 | -10.28 | 0.01 | 9 | 1 |
| severe | medium | dynamic | 10 | 51.63 | 84.83 | 33.20 | -3.07 | 69.47 | 66.10 | 0.07 | 2 | 8 |
| severe | medium | predictive | 10 | 51.63 | 98.90 | 47.27 | -7.37 | 101.90 | 93.04 | 0.08 | 4 | 6 |
| severe | medium | site_tuned | 10 | 51.63 | 46.10 | -5.53 | -9.48 | -1.58 | -10.28 | 0.01 | 9 | 1 |
| severe | peak | broadcast | 10 | 159.18 | 314.15 | 154.97 | 3.79 | 306.15 | 105.28 | 0.05 | 5 | 5 |
| severe | peak | dynamic | 10 | 159.18 | 451.15 | 291.97 | 221.66 | 362.28 | 207.49 | 0.00 | 0 | 10 |
| severe | peak | predictive | 10 | 159.18 | 418.83 | 259.64 | 199.08 | 320.20 | 188.83 | 0.00 | 0 | 10 |
| severe | peak | site_tuned | 10 | 159.18 | 159.18 | 0.00 | 0.00 | 0.00 | 0.00 |  | 0 | 0 |

## Figures

![network_overview.png](figures/network_overview.png)
![E0_demand_sweep.png](figures/E0_demand_sweep.png)
![E1_ml_mae.png](figures/E1_ml_mae.png)
![E1_feature_importance.png](figures/E1_feature_importance.png)
![E1_pred_vs_actual.png](figures/E1_pred_vs_actual.png)
![E2_signal_plans.png](figures/E2_signal_plans.png)
![E2_signal_per_seed_peak.png](figures/E2_signal_per_seed_peak.png)
![E2_cem_convergence_peak.png](figures/E2_cem_convergence_peak.png)
![E2_cem_convergence_robust.png](figures/E2_cem_convergence_robust.png)
![E2b_signal_plans.png](figures/E2b_signal_plans.png)
![E2b_signal_per_seed_peak.png](figures/E2b_signal_per_seed_peak.png)
![E3_incident_response.png](figures/E3_incident_response.png)
![E3_tuning_grid.png](figures/E3_tuning_grid.png)
