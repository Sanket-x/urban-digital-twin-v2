import type { RunRow, Trajectories } from "./api";

export const fmtClock = (s: number) => {
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
};

// digit grouping of the selected city: Indian lakh/crore grouping (1,51,257) for India, 151,257 elsewhere
let LOCALE = "en-IN";
export const setNumberLocale = (country: string | undefined) => {
  LOCALE = !country || country === "India" ? "en-IN" : "en-GB";
};
export const numberLocale = () => LOCALE;

export const fmtNum = (v: unknown, digits = 1): string => {
  if (v === null || v === undefined || typeof v !== "number" || Number.isNaN(v)) return "–";
  if (Math.abs(v) >= 1000) return v.toLocaleString(LOCALE, { maximumFractionDigits: 0 });
  return v.toLocaleString(LOCALE, { maximumFractionDigits: digits });
};

/** Escape text from data files (OpenStreetMap names, detector names) before it goes into tooltip HTML. */
export const esc = (v: unknown): string =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

export const pct = (v: number | null | undefined) =>
  v === null || v === undefined || Number.isNaN(v) ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(1)}%`;

/** Colour for relative speed (speed / limit): green free, amber moderate, red heavy. */
export function relColor(rel: number, alpha = 220): [number, number, number, number] {
  if (rel < 0) return [70, 80, 100, 90]; // no vehicles
  const r = rel / 100;
  if (r >= 0.7) return [52, 211, 153, alpha];
  if (r >= 0.4) return [251, 191, 36, alpha];
  return [244, 63, 94, alpha];
}

/** Continuous speed colour (m/s) for vehicle dots. */
export function speedColor(v: number): [number, number, number] {
  const x = Math.max(0, Math.min(1, v / 14));
  // red (stopped) -> amber -> cyan (fast)
  if (x < 0.5) {
    const k = x / 0.5;
    return [244 + (251 - 244) * k, 63 + (191 - 63) * k, 94 + (36 - 94) * k];
  }
  const k = (x - 0.5) / 0.5;
  return [251 + (34 - 251) * k, 191 + (211 - 191) * k, 36 + (238 - 36) * k];
}

export function runTitle(r: Pick<RunRow, "name" | "vehicles_per_hour" | "seed">) {
  return `${r.name} · ${r.vehicles_per_hour} veh/h · seed ${r.seed}`;
}

export function scenarioTags(r: RunRow): string[] {
  const tags = [`${r.vehicles_per_hour} veh/h`, `seed ${r.seed}`];
  if (r.incident_edges) tags.push(`closure · ${r.response}`);
  if (r.signal_plan && r.signal_plan !== "default") tags.push(`signals · ${r.signal_plan}`);
  return tags;
}

/**
 * Positions of all vehicles that are in the network at time t (linear interpolation
 * between 5-s samples). Returns interleaved lon/lat + speeds for deck.gl binary data.
 */
export function vehiclesAt(tr: Trajectories, t: number) {
  const pos = new Float32Array(tr.nVeh * 2);
  const spd = new Float32Array(tr.nVeh);
  let n = 0;
  for (let v = 0; v < tr.nVeh; v++) {
    const a = tr.offsets[v];
    const b = tr.offsets[v + 1] - 1;
    if (b < a || t < tr.t[a] || t > tr.t[b]) continue;
    let lo = a;
    let hi = b;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (tr.t[mid] <= t) lo = mid;
      else hi = mid;
    }
    const span = tr.t[hi] - tr.t[lo];
    const k = span > 0 ? (t - tr.t[lo]) / span : 0;
    pos[2 * n] = tr.lon[lo] + (tr.lon[hi] - tr.lon[lo]) * k;
    pos[2 * n + 1] = tr.lat[lo] + (tr.lat[hi] - tr.lat[lo]) * k;
    spd[n] = tr.speed[lo] + (tr.speed[hi] - tr.speed[lo]) * k;
    n++;
  }
  return { n, pos: pos.subarray(0, 2 * n), spd: spd.subarray(0, n) };
}

/** Index of the last element <= x in a sorted array (or 0). */
export function floorIndex(arr: number[], x: number) {
  let lo = 0;
  let hi = arr.length - 1;
  if (hi < 0 || x < arr[0]) return 0;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (arr[mid] <= x) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

export const SPEED_LEGEND = [
  { label: "free ≥ 0.7", color: "#34d399" },
  { label: "moderate 0.4–0.7", color: "#fbbf24" },
  { label: "heavy < 0.4", color: "#f43f5e" },
  { label: "no vehicles", color: "#465064" },
];
