"""Summarize the two-station matched Madrid rain analysis and the clock check."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> None:
    reports = ROOT / "reports/madrid_core"
    weather = ROOT / "data/raw/madrid/weather/hourly_from_2025.csv"
    digest = sha256(weather)
    inputs = {s: reports / f"rain_match_station_{s}/evidence.json" for s in (107, 39)}
    audits = {s: json.loads(p.read_text(encoding="utf-8")) for s, p in inputs.items()}
    for audit in audits.values():
        if digest not in audit["inputs"].values():
            raise ValueError("Matched studies were not generated from the current weather archive")
    raw = pd.read_csv(weather, sep=";", encoding="utf-8-sig", low_memory=False)
    radiation = raw[raw.ESTACION.eq(107) & raw.MAGNITUD.eq(88) & raw.ANO.eq(2026) & raw.MES.eq(6)]
    mean = {i: float(radiation.loc[radiation[f"V{i:02}"].eq("V"), f"H{i:02}"].mean()) for i in range(1, 25)}
    peak = max(mean, key=mean.get)
    if peak not in (14, 15):
        raise ValueError("The expected solar radiation clock check changed")
    audit_dir = reports / "rain_match_station_107"
    info = {"source_sha256": digest, "station": 107, "month": "2026-06", "variable": "solar radiation",
            "mean_by_hour_label": mean, "peak_hour_label": peak,
            "interpretation": "The H14-H15 peak supports Madrid summer civil time; UTC sensitivity is reported separately."}
    (audit_dir / "clock_check.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    units = {"count": "veh/15 min", "ocupacion": "percentage points", "vmed": "km/h"}
    names = {"count": "Vehicle count", "ocupacion": "Detector occupancy", "vmed": "Reported M-30 speed"}
    locations = {107: "J.M.D. Hortaleza", 39: "Barrio del Pilar"}
    lines = ["# Madrid traffic during measured rain", "",
             "April to October 2026. The city weather archive supplied valid hourly rain observations. We matched traffic at the same detector, month, weekday and quarter-hour against at least two dry dates. Controls also needed zero rain in the previous two hours. Madrid holidays were excluded.", "",
             "Hortaleza was the closest gauge with precipitation readings to the study-area centre. Barrio del Pilar provides a location check. Hortaleza's June solar radiation peaks at H14–H15, which supports Madrid summer civil time. The machine-readable evidence also includes the alternate UTC alignment.", "",
             "| Rain gauge | Wet cutoff | Measure | Wet days | Detectors | Mean wet minus dry | 95% day-bootstrap interval |",
             "|---|---:|---|---:|---:|---:|---:|"]
    for station, audit in audits.items():
        for row in audit["cases"]:
            if row["weather_clock"] != "local":
                continue
            target = row["target"]
            ci = row["paired_day_ci95"]
            interval = f"{ci[0]:+.2f} to {ci[1]:+.2f}" if ci else "Too few wet days"
            lines.append(f"| {locations[station]} | {row['threshold_mm']:g} mm/h | {names[target]} | {row['wet_days']} | "
                         f"{row['matched_detectors']} | {row['mean_difference']:+.2f} {units[target]} | {interval} |")
    lines += ["", "Speeds were lower and detector occupancy was higher in the matched wet hours at both gauges. The local-clock count estimates were small and their available confidence intervals included zero. Measured speed covers reporting M-30 detectors. The gauge and traffic data have different spatial footprints, and hourly rain cannot resolve exactly when rain began within the hour. Unmeasured events and changes in travel behaviour can also affect the comparison.", "",
              "The confidence intervals resample wet dates and hold the matched dry averages fixed. Each wet date has equal weight. The 1 mm/h Barrio del Pilar comparison has only five wet dates.", "",
              "[Municipal hourly weather](https://datos.madrid.es/dataset/300352-0-meteorologicos-horarios) · [Station coordinates](https://www.madrid.es/UnidadesDescentralizadas/Bomberos/Normativa/Ficheros/Plan_del_boletin_PAINUNAM.pdf) · [Historical traffic](https://datos.madrid.es/dataset/208627-0-transporte-ptomedida-historico)", "",
              "```powershell", ".venv/Scripts/python.exe scripts/madrid_rain_match.py --station 107",
              ".venv/Scripts/python.exe scripts/madrid_rain_match.py --station 39",
              ".venv/Scripts/python.exe scripts/madrid_rain_report.py", "```", ""]
    (audit_dir / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
