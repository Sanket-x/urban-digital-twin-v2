# Madrid traffic during measured rain

April to October 2026. The city weather archive supplied valid hourly rain observations. We matched traffic at the same detector, month, weekday and quarter-hour against at least two dry dates. Controls also needed zero rain in the previous two hours. Madrid holidays were excluded.

Hortaleza was the closest gauge with precipitation readings to the study-area centre. Barrio del Pilar provides a location check. Hortaleza's June solar radiation peaks at H14–H15, which supports Madrid summer civil time. The machine-readable evidence also includes the alternate UTC alignment.

| Rain gauge | Wet cutoff | Measure | Wet days | Detectors | Mean wet minus dry | 95% day-bootstrap interval |
|---|---:|---|---:|---:|---:|---:|
| J.M.D. Hortaleza | 0.2 mm/h | Vehicle count | 27 | 177 | +1.78 veh/15 min | -0.92 to +4.23 |
| J.M.D. Hortaleza | 0.2 mm/h | Detector occupancy | 27 | 177 | +0.66 percentage points | +0.34 to +1.03 |
| J.M.D. Hortaleza | 0.2 mm/h | Reported M-30 speed | 27 | 20 | -3.23 km/h | -4.40 to -2.17 |
| J.M.D. Hortaleza | 1 mm/h | Vehicle count | 15 | 177 | +2.28 veh/15 min | -0.78 to +5.45 |
| J.M.D. Hortaleza | 1 mm/h | Detector occupancy | 15 | 177 | +0.61 percentage points | +0.32 to +0.90 |
| J.M.D. Hortaleza | 1 mm/h | Reported M-30 speed | 15 | 20 | -4.85 km/h | -7.00 to -2.94 |
| Barrio del Pilar | 0.2 mm/h | Vehicle count | 20 | 177 | +2.12 veh/15 min | -0.67 to +5.10 |
| Barrio del Pilar | 0.2 mm/h | Detector occupancy | 20 | 177 | +0.76 percentage points | +0.34 to +1.28 |
| Barrio del Pilar | 0.2 mm/h | Reported M-30 speed | 20 | 20 | -3.97 km/h | -5.66 to -2.38 |
| Barrio del Pilar | 1 mm/h | Vehicle count | 5 | 177 | +1.64 veh/15 min | Too few wet days |
| Barrio del Pilar | 1 mm/h | Detector occupancy | 5 | 177 | +1.69 percentage points | Too few wet days |
| Barrio del Pilar | 1 mm/h | Reported M-30 speed | 5 | 20 | -9.12 km/h | Too few wet days |

Speeds were lower and detector occupancy was higher in the matched wet hours at both gauges. The local-clock count estimates were small and their available confidence intervals included zero. Measured speed covers reporting M-30 detectors. The gauge and traffic data have different spatial footprints, and hourly rain cannot resolve exactly when rain began within the hour. Unmeasured events and changes in travel behaviour can also affect the comparison.

The confidence intervals resample wet dates and hold the matched dry averages fixed. Each wet date has equal weight. The 1 mm/h Barrio del Pilar comparison has only five wet dates.

[Municipal hourly weather](https://datos.madrid.es/dataset/300352-0-meteorologicos-horarios) · [Station coordinates](https://www.madrid.es/UnidadesDescentralizadas/Bomberos/Normativa/Ficheros/Plan_del_boletin_PAINUNAM.pdf) · [Historical traffic](https://datos.madrid.es/dataset/208627-0-transporte-ptomedida-historico)

```powershell
.venv/Scripts/python.exe scripts/madrid_rain_match.py --station 107
.venv/Scripts/python.exe scripts/madrid_rain_match.py --station 39
.venv/Scripts/python.exe scripts/madrid_rain_report.py
```
