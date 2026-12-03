// Typed client for the FastAPI backend (src/api/server.py, src/api/features.py). All data is real backend output.

export type MetricInfo = { label: string; unit: string; better: "lower" | "higher" };

// ---- current city (network) chosen in the app header; persisted per browser
const CITY_KEY = "udt-city";
let NETWORK_ID: string = (() => {
  try {
    return localStorage.getItem(CITY_KEY) || "greater_noida";
  } catch {
    return "greater_noida";
  }
})();
export function networkId(): string {
  return NETWORK_ID;
}
export function setNetworkId(id: string) {
  NETWORK_ID = id;
  try {
    localStorage.setItem(CITY_KEY, id);
  } catch {
    /* storage unavailable */
  }
}

export interface City {
  id: string;
  label: string;
  country?: string;
  kind: "demo" | "real";
  data?: string;
  runs: number;
  simulation_ready: boolean;
  has_real_data: boolean;
  demand?: "observed" | "synthetic";
  calibration?: { calibrated: boolean; geh_lt5_share: number | null; r2: number | null; target_share: number } | null;
  /** local clock and date of the simulated day (map lighting only) */
  utc_offset_h?: number | null;
  sky_date?: string | null;
}

export interface RealDetector {
  id: number;
  name: string;
  type: string;
  lon: number;
  lat: number;
  edge: string | null;
  direction: string | null;
  method: string;
  completeness: number | null;
  weekday_peak_vph: number | null;
  has_speed: boolean;
}

export interface ObservedDay {
  date: string;
  weekday: string;
  vehicles: number;
  detectors: number;
}

export interface Observed {
  date: string;
  weekday: string;
  slot_minutes: number;
  detectors: number[];
  count: (number | null)[][];
  occupancy: (number | null)[][];
  speed: (number | null)[][];
  total_by_slot: (number | null)[];
}

export interface Status {
  sumo: { ok: boolean; version: string };
  backend: string;
  networks: NetworkInfo[];
  runs_total: number;
  runs_ok: number;
  model_trained: boolean;
  study_area: { id: string; name: string; bbox: number[] };
}

export interface NetworkInfo {
  id: string;
  edges?: number;
  junctions?: number;
  traffic_lights?: number;
  road_km?: number;
  lane_km?: number;
  extent_m?: number[];
  lefthand?: boolean;
  source?: string;
}

export interface Site {
  id: string;
  edge: string;
  label: string;
  lat: number;
  lon: number;
  start: number;
  end: number;
}

export interface AppConfig {
  levels: { id: string; vph: number; profile: string }[];
  demand_duration: number;
  max_duration: number;
  signal_plans: string[];
  sites: Site[];
  responses: { id: string; label: string; desc: string }[];
  metric_info: Record<string, MetricInfo>;
}

export interface Poi {
  id: string;
  name: string;
  kind: string;
  lon: number;
  lat: number;
  edges: string[];
}

export interface TrafficPackage {
  id: string;
  label: string;
  start: number;
  hours: number;
  clock_start: number;
  demand_duration: number;
  max_duration: number;
}

export interface EventPreset {
  id: string;
  label: string;
  icon: string;
  desc: string;
  events: {
    poi: string;
    from_hour: number | null;
    to_hour: number | null;
    duration_h?: number;
    vehicles: number;
    direction: string;
    mix?: string;
  }[];
}

export interface V2Config {
  network_id?: string;
  /** "observed": demand estimated from real counts (Madrid); the Indian vehicle mix does not apply */
  demand_source?: "observed" | "synthetic";
  traffic_day: {
    weekday: number[];
    weekend: number[];
    peak_vph: Record<string, number>;
    warmup_min: number;
    packages: TrafficPackage[];
  } | null;
  mixes: Record<string, Record<string, number>>;
  vehicle_types: Record<string, { label: string; vclass: string; length: number; color: [number, number, number] }>;
  occupancy: Record<string, number>;
  weather: { id: string; label: string; speed_reduction: number; capacity_reduction: number; source: string; tau_multiplier: number }[];
  disruptions: { id: string; label: string; desc: string }[];
  pois: Poi[];
  event_presets: EventPreset[];
  signal_plans: string[];
  responses: { id: string; label: string; desc: string; disabled?: boolean }[];
  baseline_modes: string[];
  assumptions: string[];
}

export interface EdgeGeom {
  id: string;
  type: string;
  name: string;
  lanes: number;
  length: number;
  speed: number;
  path: [number, number][];
}

export interface Geometry {
  edges: EdgeGeom[];
  signals: { id: string; pos: [number, number] }[];
  links: { tls: string; lane: string; idx: number[]; pos: [number, number] }[];
  bounds: [number, number, number, number];
  center: [number, number];
  geo: boolean;
}

export interface RunRow {
  run_id: string;
  created_at: string;
  name: string;
  network_id: string;
  vehicles_per_hour: number;
  demand_profile: string;
  seed: number;
  incident_edges: string | null;
  incident_start: number | null;
  incident_end: number | null;
  response: string | null;
  compliance: number | null;
  period: number | null;
  min_gain: number | null;
  signal_plan: string;
  source: string | null;
  runtime_s: number | null;
  animated: boolean;
  clock_start?: number | null;
  vehicle_mix?: string;
  weather?: string;
  kinds?: string;
  group?: string;
  [metric: string]: unknown;
}

export interface IncidentSpec {
  edges: string[];
  start: number;
  end: number | null;
  kind: string;
  lanes?: number;
  speed?: number | null;
  tls?: string[];
}

export interface Scenario {
  name: string;
  network_id: string;
  vehicles_per_hour: number;
  seed: number;
  demand_profile: string;
  demand_level: string | null;
  demand_duration: number;
  max_duration: number;
  incident: IncidentSpec | null;
  response: { name: string; compliance: number; period: number; min_gain: number; split?: number[] };
  signal_plan: string;
  clock_start?: number | null;
  day_type?: string;
  vehicle_mix?: string;
  weather?: string;
  extra_incidents?: IncidentSpec[];
  events?: { poi: string; start: number; end: number; vehicles: number; direction: string; mix: string }[];
  policy?: { odd_even: number; bus_shift: number; truck_ban: number[] | null } | null;
  emergency?: { origin: string; destination: string; depart: number; preemption: boolean } | null;
}

export interface RunEvent {
  t: number;
  event: string;
  edges?: string[];
  vehicles?: number;
  rerouted?: number;
  tls?: string[];
  detours?: string[][];
}

export interface RunDetail {
  run_id: string;
  scenario: Scenario;
  metrics: Record<string, number | null>;
  events: RunEvent[];
  animated: boolean;
  backend: string;
}

export interface EdgeStates {
  times: number[];
  edges: string[];
  rel: number[][]; // relative speed x100, -1 = empty
  halt: number[][];
  veh: number[][];
  closed: string[][];
  co2?: number[][] | null; // g CO2 per km per minute (indicative)
  nox?: number[][] | null; // mg NOx per km per minute (runs recorded from 14 Oct 2026 on)
  nox_p95?: number | null;
}

export interface TimeSeries {
  time: number[];
  running: number[];
  halting: number[];
  meanSpeed: (number | null)[];
  waiting: number[];
  arrived: number[];
}

export interface CompareRow {
  metric: string;
  key: string;
  unit: string;
  baseline: number | null;
  scenario: number | null;
  abs_change: number | null;
  pct_change: number | null;
  better_is: string;
  improved: boolean | null;
}

export interface Job<A = any> {
  job_id: string;
  kind?: string;
  status: "queued" | "running" | "done" | "failed";
  stage: string;
  progress: number;
  sim_time?: number;
  running_vehicles?: number;
  scenario?: Scenario;
  result?: { run_id: string; status: string; error?: string; metrics: Record<string, number>; cached: boolean };
  baseline?: { run_id: string; status: string; metrics: Record<string, number> };
  analysis?: A;
  error?: string;
  log?: string;
}

export interface Table {
  name: string;
  columns: string[];
  rows: Record<string, unknown>[];
}

export interface Detour {
  rank: number;
  edges: string[];
  length_m: number;
  free_flow_s: number;
  extra_m: number | null;
  extra_s: number | null;
  names: string[];
  peak_rel_speed?: number;
  peak_worst_rel_speed?: number;
  peak_queue_veh?: number;
  load?: "light" | "moderate" | "heavy";
  diversion_edge?: string;
  advance_edge?: string | null;
  rejoin_edge?: string;
  board_text?: string;
}

export interface DetourInfo {
  edge: string;
  name: string;
  routes: Detour[];
  original_m: number | null;
  original_s: number | null;
  no_route_reason?: string | null;
  through_flow_vph: number | null;
  reference_run: string | null;
  note: string;
}

export interface PairedReliability {
  pairs: number;
  wins: number;
  worst_delay_change_veh_h: number;
  largest_unserved_increase: number;
}

export interface RankRow {
  option: string;
  delay_mean: number;
  delay_min: number;
  delay_max: number;
  travel_time_mean: number;
  co2_kg_mean: number | null;
  stranded_mean: number;
  strands_more?: boolean;
  teleports: number;
  vs_reference_pct: number | null;
  wins: number;
  losses: number;
  n: number;
  reliability?: PairedReliability | null;
  run_ids: string[];
}

export interface DetourStudy {
  detours: DetourInfo;
  curve: RankRow[];
  ranking: RankRow[];
  best: RankRow;
  worst_share: RankRow | null;
  summary: string;
  seeds: number[];
  caveat: string;
}

export interface WorkZoneOption {
  option: string;
  extra_delay_veh_h_per_day: number;
  extra_delay_min: number;
  extra_delay_max: number;
  extra_person_hours_per_day: number;
  extra_co2_kg_per_day: number | null;
  extra_fuel_kg_per_day: number | null;
  stranded: number;
  teleports: number;
  reference_teleports?: number;
  affected_vehicles_per_day: number;
  affected_people_per_day: number;
  total_person_hours: number;
  days_total?: number;
  phasing?: "lanes" | "length";
  abandoned_trips_per_day?: number;
  strands_more?: boolean;
  reliability?: PairedReliability | null;
  n: number;
  run_ids: string[];
}

export interface Affected {
  vehicles: number;
  people: number;
  by_type: Record<string, number>;
  by_hour: number[];
}

export interface WorkZoneResult {
  affected_day: Affected;
  affected_night: Affected;
  options: WorkZoneOption[];
  best: WorkZoneOption | null;
  days: number;
  simulated_hours: number;
  seeds: number[];
  summary: string;
  notes: string[];
}

export interface ControlResult {
  ranking: RankRow[];
  best: RankRow;
  recommendation: string;
  harmful: string[];
  incident_impact_veh_h: number | null;
  seeds: number[];
  incident: { kind: string; edges: string[]; tls: string[]; start: number; end: number | null };
  caveat: string;
}

export interface Report {
  run_id: string;
  baseline_run: string | null;
  title: string;
  generated: string;
  scenario_text: string[];
  metrics: { key: string; label: string; unit: string; scenario: number; baseline: number | null; pct: number | null }[];
  findings: string[];
  warnings: string[];
  recommendations: string[];
  hotspots: { edge: string; name: string; extra_queue_veh: number }[];
  affected_vehicles: number;
  affected_people: number;
  confidence: string;
  assumptions: string[];
}

export interface Departure {
  rows: { t: number; clock: string; travel_time_s: number }[];
  best: { t: number; clock: string; travel_time_s: number };
  worst: { t: number; clock: string; travel_time_s: number };
  free_flow_s: number | null;
  path: string[];
  has_clock: boolean;
  note: string;
}

export interface GehResult {
  rows: { edge: string; begin_s: number; end_s: number; observed_vph: number; simulated_vph: number; geh: number }[];
  share_geh_below_5: number;
  suggested_demand_scale: number | null;
  criterion: string;
}

export interface CityMapContext {
  bounds: [number, number, number, number];
  onlineBounds: [number, number, number, number];
  regionalRoads: boolean;
  roads: { path: [number, number][]; rank: number }[];
  areas: { outline: [number, number][]; water: boolean }[];
  labels: { position: [number, number]; name: string }[];
}

export interface ContextBuilding {
  geometry: { type: "Polygon"; coordinates: [number, number][][] };
  properties: { h: number; est: boolean };
}

/** True on the exported static demo (python cli.py export-static): data comes from files. */
export const STATIC = typeof window !== "undefined" && (window as any).__UDT_STATIC__ === true;

/** The static demo holds AI forecasts for one run per city, issued at minutes 5-60 (src/export_static.py). */
export const STATIC_FORECAST_RUN = "Showcase peak closure (none)";
export function forecastAvailable(runName: string | undefined, t: number): boolean {
  return !STATIC || (!!runName?.startsWith(STATIC_FORECAST_RUN) && t <= 3600);
}

/** Map an API URL to its exported file on the static demo (same rule as src/export_static.py). */
export function apiUrl(url: string): string {
  if (!STATIC) return url;
  const [path, qs] = url.split("?");
  let p = path.replace(/^\/api\//, "static-api/");
  if (p.endsWith("/trajectories")) {
    const q = new URLSearchParams(qs ?? "");
    return q.has("t0") ? `${p}_${q.get("t0")}_${q.get("t1")}.bin` : `${p}.bin`;
  }
  if (p.endsWith(".png")) return p;
  if (p === "static-api/runs") {
    // one run list per city; other filters are ignored
    const nid = new URLSearchParams(qs ?? "").get("network_id");
    return nid ? `${p}__network_id_${nid.replace(/[^A-Za-z0-9]+/g, "_")}.json` : `${p}.json`;
  }
  if (qs) p += "__" + qs.replace(/[^A-Za-z0-9]+/g, "_");
  return `${p}.json`;
}

async function get<T>(url: string): Promise<T> {
  const r = await fetch(apiUrl(url));
  if (!r.ok) {
    let detail = r.statusText;
    try {
      detail = (await r.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new Error(`${r.status}: ${detail}`);
  }
  return r.json() as Promise<T>;
}

async function post<T>(url: string, body?: unknown): Promise<T> {
  if (STATIC) throw new Error("This is the static public demo: running new simulations needs the local installation (see README).");
  // every simulation, study and analysis runs on the city selected in the header (the server's default is the
  // demo city); models without a network_id field ignore it
  const payload = body && typeof body === "object" && !Array.isArray(body) && !("network_id" in body)
    ? { network_id: NETWORK_ID, ...body }
    : body;
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });
  if (!r.ok) {
    let detail: unknown = r.statusText;
    try {
      detail = (await r.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return r.json() as Promise<T>;
}

export interface Trajectories {
  nVeh: number;
  nPts: number;
  offsets: Int32Array;
  t: Float32Array;
  lon: Float32Array;
  lat: Float32Array;
  speed: Float32Array;
  types: Uint8Array | null; // per vehicle: 0 car, 1 two-wheeler, 2 auto, 3 bus, 4 truck, 5 ambulance
  positions: Float32Array; // interleaved lon,lat for deck.gl binary attributes
  tMin: number;
  tMax: number;
}

export async function fetchTrajectories(runId: string, t0?: number, t1?: number): Promise<Trajectories> {
  const qs = t0 !== undefined && t1 !== undefined ? `?t0=${t0}&t1=${t1}` : "";
  const r = await fetch(apiUrl(`/api/runs/${runId}/trajectories${qs}`));
  if (!r.ok) throw new Error(`trajectories: ${r.status}`);
  const buf = await r.arrayBuffer();
  const head = new Int32Array(buf, 0, 2);
  const nVeh = head[0];
  const nPts = head[1];
  const offsets = new Int32Array(buf, 8, nVeh + 1);
  let o = 8 + 4 * (nVeh + 1);
  const t = new Float32Array(buf, o, nPts);
  o += 4 * nPts;
  const lon = new Float32Array(buf, o, nPts);
  o += 4 * nPts;
  const lat = new Float32Array(buf, o, nPts);
  o += 4 * nPts;
  const speed = new Float32Array(buf, o, nPts);
  o += 4 * nPts;
  const types = buf.byteLength >= o + nVeh ? new Uint8Array(buf, o, nVeh) : null;
  const positions = new Float32Array(nPts * 2);
  let tMin = Infinity;
  let tMax = -Infinity;
  for (let i = 0; i < nPts; i++) {
    positions[2 * i] = lon[i];
    positions[2 * i + 1] = lat[i];
    if (t[i] < tMin) tMin = t[i];
    if (t[i] > tMax) tMax = t[i];
  }
  return { nVeh, nPts, offsets, t, lon, lat, speed, types, positions, tMin, tMax };
}

export const api = {
  status: () => get<Status>("/api/status"),
  config: () => get<AppConfig>(`/api/config?network_id=${NETWORK_ID}`),
  v2config: () => get<V2Config>(`/api/v2/config?network_id=${NETWORK_ID}`),
  geometry: (net: string) => get<Geometry>(`/api/networks/${net}/geometry`),
  buildings: (net: string) => get<any>(`/api/networks/${net}/buildings`),
  mapContext: (net: string) => get<CityMapContext | null>(`/api/networks/${net}/map-context`),
  contextBuildings: (net: string) => get<{ features: ContextBuilding[] }>(`/api/networks/${net}/context-buildings`),
  detour: (net: string, edge: string) =>
    get<{ edge: string; routes: { edges: string[]; length_m: number }[] }>(
      `/api/networks/${net}/detour?edge=${encodeURIComponent(edge)}`,
    ),
  runs: (params: { q?: string; only_animated?: boolean; limit?: number; network_id?: string } = {}) => {
    const s = new URLSearchParams();
    s.set("network_id", params.network_id ?? NETWORK_ID);
    if (params.q) s.set("q", params.q);
    if (params.only_animated) s.set("only_animated", "true");
    s.set("limit", String(params.limit ?? 400));
    return get<{ runs: RunRow[] }>(`/api/runs?${s}`);
  },
  run: (id: string) => get<RunDetail>(`/api/runs/${id}`),
  edges: (id: string) => get<EdgeStates>(`/api/runs/${id}/edges`),
  timeseries: (id: string) => get<TimeSeries>(`/api/runs/${id}/timeseries`),
  signals: (id: string) => get<{ tls: Record<string, [number, string][]> }>(`/api/runs/${id}/signals`),
  baseline: (id: string, mode = "normal") =>
    get<{ run_id: string; exists: boolean; animated: boolean; scenario: Scenario }>(`/api/runs/${id}/baseline?mode=${mode}`),
  compare: (base: string, other: string) =>
    get<{ base: RunDetail; other: RunDetail; rows: CompareRow[]; warnings: string[] }>(
      `/api/compare?base=${base}&other=${other}`,
    ),
  createRun: (body: Record<string, unknown>) => post<{ job_id: string }>("/api/runs", body),
  animate: (id: string) => post<{ job_id: string }>(`/api/runs/${id}/animate`),
  job: <A = any>(id: string) => get<Job<A>>(`/api/jobs/${id}`),
  tables: (network?: string) => get<{ tables: string[] }>(`/api/experiments/tables${network ? `?network_id=${network}` : ""}`),
  table: (name: string, network?: string) => get<Table>(`/api/experiments/tables/${name}${network ? `?network_id=${network}` : ""}`),
  experiments: () => get<{ experiments: Record<string, unknown>[] }>("/api/experiments"),
  mlReport: (network?: string) => get<Record<string, any>>(`/api/ml/report${network ? `?network_id=${network}` : ""}`),
  forecast: (runId: string, t: number, horizon = 5) =>
    get<{
      t: number;
      horizon_min: number;
      edges: string[];
      pred: number[];
      actual: number[];
      persistence: number[];
      mae_model: number | null;
      mae_persistence: number | null;
      actual_complete?: boolean;
      available_horizons?: number[];
    }>(`/api/ml/forecast?run_id=${runId}&t=${t}&horizon=${horizon}`),
  // ---- version 2 ----
  detours: (edge: string, k = 3) =>
    get<DetourInfo>(`/api/analysis/detours?edge=${encodeURIComponent(edge)}&k=${k}&network_id=${NETWORK_ID}`),
  cities: () => get<{ cities: City[] }>("/api/cities"),
  realDetectors: (net: string) => get<{ detectors: RealDetector[]; source: string; matched: number; total: number }>(`/api/networks/${net}/detectors`),
  observedDays: (net: string) =>
    get<{ days: ObservedDay[]; forecast_replay?: { day: string; detector: number } }>(`/api/networks/${net}/observed/days`),
  observed: (net: string, date: string) => get<Observed>(`/api/networks/${net}/observed?date=${date}`),
  observedForecast: (net: string, day: string, detector: number, metric: "flow" | "occupancy" | "speed", horizon: 15 | 30) =>
    get<{ unit: string; nominal_coverage: number; clock: string; rows: {
      slot: number; target_time: string; point: number; low: number; high: number; reading_age_minutes: number | null;
    }[] }>(`/api/networks/${net}/observed/forecast?day=${day}&detector=${detector}&metric=${metric}&horizon=${horizon}`),
  observedProfile: (net: string) => get<{ weekday: number[]; weekend: number[]; days: number }>(`/api/networks/${net}/observed/profile`),
  detourStudy: (body: Record<string, unknown>) => post<{ job_id: string }>("/api/analysis/detour-study", body),
  workzone: (body: Record<string, unknown>) => post<{ job_id: string }>("/api/analysis/workzone", body),
  departure: (runId: string, origin: string, destination: string, step = 15) =>
    get<Departure>(
      `/api/analysis/departure?run_id=${runId}&origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(destination)}&step_min=${step}`,
    ),
  controlIncident: (body: Record<string, unknown>) => post<{ job_id: string }>("/api/control/incident", body),
  playbook: () => get<{ rows: Record<string, any>[]; columns?: string[]; note?: string }>(`/api/control/playbook?network_id=${NETWORK_ID}`),
  report: (runId: string, baseline?: string) =>
    get<Report>(`/api/report/${runId}${baseline ? `?baseline=${baseline}` : ""}`),
  geh: (runId: string, csv: string) => post<GehResult>("/api/calibration/geh", { run_id: runId, csv_text: csv }),
  buildNetwork: (name: string, bbox: number[]) => post<{ job_id: string }>("/api/networks/build", { name, bbox }),
};

export const VEHICLE_TYPE_IDS = ["car", "two_wheeler", "auto", "bus", "truck", "ambulance"] as const;
