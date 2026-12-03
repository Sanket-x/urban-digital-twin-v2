"""Match Madrid hourly rain to measured traffic at the same detector and quarter-hour."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from scripts.madrid_october_confirm import unambiguous_clock_rows  # noqa: E402
from src.experiments.madrid_validation import clean_measurements, sha256  # noqa: E402

WEATHER_URL = "https://datos.madrid.es/dataset/300352-0-meteorologicos-horarios/resource/300352-180-meteorologicos-horarios-csv/download/300352-180-meteorologicos-horarios-csv.csv"
STATIONS_URL = "https://datos.madrid.es/dataset/300360-0-meteorologicos-estaciones/resource/300360-1-meteorologicos-estaciones-csv/download/300360-1-meteorologicos-estaciones-csv.csv"
HOLIDAYS = pd.to_datetime(["2026-04-02", "2026-04-03", "2026-05-01", "2026-05-02", "2026-05-15",
                           "2026-08-15", "2026-10-12"])
MADRID = "Europe/Madrid"


def read_precipitation(path: Path, station: int) -> pd.DataFrame:
    data = pd.read_csv(path, sep=";", encoding="utf-8-sig", decimal=",", low_memory=False)
    data.columns = data.columns.str.strip().str.upper()
    fields = [f"{prefix}{i:02}" for i in range(1, 25) for prefix in ("H", "V")]
    required = {"MAGNITUD", "ESTACION", "ANO", "MES", "DIA", *fields}
    if not required.issubset(data.columns):
        raise ValueError(f"Unexpected municipal CSV fields: {sorted(required - set(data.columns))}")
    rain = data[data.MAGNITUD.eq(89) & data.ESTACION.eq(station) & data.ANO.eq(2026) & data.MES.between(4, 10)].copy()
    if rain.empty:
        raise ValueError(f"No 2026 precipitation series for station {station}")
    day = pd.to_datetime(rain[["ANO", "MES", "DIA"]].rename(columns={"ANO": "year", "MES": "month", "DIA": "day"}))
    blocks = []
    for hour in range(1, 25):
        values = pd.to_numeric(rain[f"H{hour:02}"].astype(str).str.replace(",", ".", regex=False), errors="coerce")
        good = rain[f"V{hour:02}"].astype(str).str.strip().eq("V") & values.ge(0) & np.isfinite(values)
        blocks.append(pd.DataFrame({"clock": day + pd.Timedelta(hours=hour), "rain_mm": values.where(good)}))
    weather = pd.concat(blocks, ignore_index=True).sort_values("clock")
    if weather.clock.duplicated().any():
        raise ValueError("Station has duplicate hourly series. Verify the sampling point and technique codes.")
    return weather


def weather_classes(weather: pd.DataFrame, clock: str, threshold: float) -> pd.DataFrame:
    if clock not in {"local", "utc"} or threshold <= 0:
        raise ValueError("Choose local/utc clock and a strictly positive rain threshold")
    d = weather.copy()
    if clock == "local":
        d["hour_end"] = d.clock.dt.tz_localize(MADRID, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
    else:
        d["hour_end"] = d.clock.dt.tz_localize("UTC")
    # A dry control requires the current and both preceding hours to be valid and rain free.
    r = d.dropna(subset=["hour_end"]).set_index("hour_end").rain_mm.sort_index().asfreq("h")
    d = r.to_frame()
    d["class"] = np.select([r.ge(threshold), r.eq(0) & r.shift(1).eq(0) & r.shift(2).eq(0)],
                           ["wet", "dry"], default="exclude")
    return d.reset_index()


def compare(raw: pd.DataFrame, weather: pd.DataFrame, target: str) -> tuple[dict, pd.DataFrame]:
    d, _ = clean_measurements(raw, target)
    d = d.dropna(subset=[target]).copy()
    d["date"] = d.fecha.dt.normalize()
    d = d[~d.date.isin(HOLIDAYS)].copy()
    # Traffic labels are treated as completed intervals, consistent with the frozen forecast runner.
    d["hour_end"] = d.fecha.dt.tz_localize(MADRID, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC").dt.ceil("h")
    d = d.dropna(subset=["hour_end"]).merge(weather, on="hour_end", how="left", validate="many_to_one")
    d["month"] = d.fecha.dt.month
    d["weekday"] = d.fecha.dt.dayofweek
    d["slot"] = d.fecha.dt.hour * 4 + d.fecha.dt.minute // 15
    keys = ["id", "month", "weekday", "slot"]
    dry = d[d["class"].eq("dry")].groupby(keys)[target].agg(dry_value="mean", dry_dates="size")
    wet = d[d["class"].eq("wet")].merge(dry[dry.dry_dates.ge(2)], on=keys, how="inner", validate="many_to_one")
    wet["difference"] = wet[target] - wet.dry_value
    daily = wet.groupby("date").agg(wet_mean=(target, "mean"), matched_dry_mean=("dry_value", "mean"),
                                    difference=("difference", "mean"), observations=("id", "size"),
                                    detectors=("id", "nunique"))
    data = {"target": target, "valid_observations": len(d), "matched_observations": len(wet),
            "known_precipitation_observations": int(d.rain_mm.notna().sum()), "wet_days": len(daily),
            "matched_detectors": int(wet.id.nunique()), "wet_hours": int(wet.hour_end.nunique()),
            "mean_difference": None, "percent_difference": None, "paired_day_ci95": None}
    if len(daily):
        difference = daily.difference.to_numpy()
        data["mean_difference"] = float(difference.mean())
        base = float(daily.matched_dry_mean.mean())
        data["percent_difference"] = float(100 * difference.mean() / base) if base else None
        if len(daily) >= 8:
            rng = np.random.default_rng(1701)
            bootstrap = rng.choice(difference, size=(4000, len(difference)), replace=True).mean(axis=1)
            data["paired_day_ci95"] = np.quantile(bootstrap, [.025, .975]).tolist()
    return data, daily


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weather", type=Path, default=ROOT / "data/raw/madrid/weather/hourly_from_2025.csv")
    parser.add_argument("--station", type=int, required=True, help="Verified nearby municipal precipitation station code")
    args = parser.parse_args()
    historical = ROOT / "data/processed/madrid_core_counts.parquet"
    october = ROOT / "data/processed/madrid_core_counts_october.parquet"
    out = ROOT / f"reports/madrid_core/rain_match_station_{args.station}"
    out.mkdir(parents=True, exist_ok=True)
    weather = read_precipitation(args.weather, args.station)
    raw, clock_exclusions = unambiguous_clock_rows(pd.concat([pd.read_parquet(historical), pd.read_parquet(october)],
                                                             ignore_index=True))
    cases = []
    for clock in ("local", "utc"):
        for threshold in (.2, 1.0):
            exposure = weather_classes(weather, clock, threshold)
            exposure.to_csv(out / f"weather_{clock}_{threshold:g}mm.csv", index=False)
            for target in ("count", "ocupacion", "vmed"):
                result, daily = compare(raw, exposure, target)
                result.update(weather_clock=clock, threshold_mm=threshold)
                daily.to_csv(out / f"{target}_{clock}_{threshold:g}mm_paired_days.csv")
                cases.append(result)
                print(json.dumps(result, allow_nan=False), flush=True)
    report = {"station": args.station, "municipal_csv": WEATHER_URL, "station_metadata": STATIONS_URL,
              "inputs": {str(p): sha256(p) for p in (args.weather, historical, october, Path(__file__))},
              "clock_rows_excluded": clock_exclusions,
              "design": "Same detector, month, weekday and 15-minute clock slot; at least two dry control dates; equally weighted wet days",
              "limitations": ["Observational comparison with one station; local rain, incidents and travel choices may differ",
                              "Weather clock alignment is shown as local/UTC sensitivity until verified",
                              "Hour-ending rain is assigned to all four completed traffic intervals; exact rain onset is unavailable",
                              "Day bootstrap reflects wet-day variability with matched dry estimates held fixed"],
              "cases": cases}
    (out / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
