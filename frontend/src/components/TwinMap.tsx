import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Box, Focus, Globe2, RotateCcw } from "lucide-react";
import DeckGL from "@deck.gl/react";
import { PathLayer, PolygonLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { CollisionFilterExtension, type CollisionFilterExtensionProps } from "@deck.gl/extensions";
import { TripsLayer } from "@deck.gl/geo-layers";
import { HeatmapLayer } from "@deck.gl/aggregation-layers";
import { AmbientLight, DirectionalLight, FlyToInterpolator, LightingEffect, WebMercatorViewport, _SunLight as SunLight } from "@deck.gl/core";
import type { Layer, PickingInfo } from "@deck.gl/core";
import Map from "react-map-gl/maplibre";
// passed as mapLib so the map is created right after mount; with react-map-gl's own lazy import a map that is
// unmounted while that import is still loading fails with "'container' must be a String or HTMLElement"
import * as maplibregl from "maplibre-gl";
// MapLibre 6 starts its web worker from a separate module next to its own file; after bundling that file is
// not there, so the worker is shipped as an asset and its URL is set explicitly
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import "maplibre-gl/dist/maplibre-gl.css";
import { api, type ContextBuilding, type EdgeGeom, type EdgeStates, type Geometry, type Poi, type Trajectories } from "../lib/api";
import { esc, floorIndex, relColor, speedColor } from "../lib/util";
import { useBuildings, useCity } from "../lib/hooks";
import { daylight, skyTime, type Sky } from "../lib/sky";
import { fetchBuildingTiles, fetchCachedCityTiles, offlineCityLayers, studyAreaLayers, vectorCityStyle, withBuildingTiles } from "./cityMap";

maplibregl.setWorkerUrl(maplibreWorkerUrl);

export type Basemap = "dark" | "none";
export type ColorMode = "speed" | "type";
type MapScope = "city" | "study";

export interface LayerToggles {
  congestion: boolean;
  trails: boolean;
  vehicles: boolean;
  signals: boolean;
  heat: boolean;
  buildings?: boolean;
  pois?: boolean;
  co2?: boolean;
  pollutant?: "co2" | "nox";
}

export const DEFAULT_TOGGLES: LayerToggles = {
  congestion: true,
  trails: true,
  vehicles: true,
  signals: true,
  heat: false,
  buildings: true,
  pois: true,
  co2: false,
};

/** Vehicle-type colours and dot radii (metres); index = type code from the backend. */
export const TYPE_STYLE: { id: string; label: string; color: [number, number, number]; r: number }[] = [
  { id: "car", label: "Car", color: [34, 211, 238], r: 5 },
  { id: "two_wheeler", label: "Two-wheeler", color: [250, 204, 21], r: 3.4 },
  { id: "auto", label: "Auto-rickshaw", color: [132, 204, 22], r: 4.2 },
  { id: "bus", label: "Bus", color: [249, 115, 22], r: 8.5 },
  { id: "truck", label: "Truck / LCV", color: [167, 139, 250], r: 7 },
  { id: "ambulance", label: "Ambulance", color: [255, 255, 255], r: 10 },
];

export const POI_STYLE: Record<string, { color: [number, number, number]; letter: string; label: string }> = {
  hospital: { color: [244, 63, 94], letter: "H", label: "Hospital" },
  metro: { color: [56, 189, 248], letter: "M", label: "Metro station" },
  expo: { color: [217, 70, 239], letter: "E", label: "India Expo Mart" },
  college: { color: [52, 211, 153], letter: "C", label: "College" },
  school: { color: [52, 211, 153], letter: "S", label: "School" },
  mall: { color: [251, 191, 36], letter: "₹", label: "Mall / market" },
};

export interface ViewTarget {
  longitude: number;
  latitude: number;
  zoom: number;
  pitch?: number;
  bearing?: number;
  duration?: number;
}

export interface VehiclePick {
  index: number; // index into trajectories (vehicle slot)
  type: number;
  speed: number;
  lon: number;
  lat: number;
}

interface Props {
  geometry: Geometry;
  time?: number;
  edgeStates?: EdgeStates | null;
  trajectories?: Trajectories | null;
  signals?: Record<string, [number, string][]> | null;
  toggles?: LayerToggles;
  closures?: string[];
  detours?: string[][];
  selectedEdge?: string | null;
  highlightEdges?: string[];
  highlightColor?: [number, number, number, number];
  onEdgeClick?: (edge: EdgeGeom) => void;
  /** Optional per-edge value 0..1.5 (e.g. ML forecast) overriding congestion colouring. */
  valueOverride?: Record<string, number> | null;
  /** Optional per-edge RGBA colour (e.g. AI vs reality) overriding all road colouring. */
  colorOverride?: Record<string, [number, number, number, number]> | null;
  basemap?: Basemap;
  autoRotate?: boolean;
  pitch?: number;
  zoom?: number;
  className?: string;
  label?: string;
  colorMode?: ColorMode;
  buildings?: any | null;
  pois?: Poi[] | null;
  /** Clock hour (0..24) for day/night lighting; null = neutral evening light. */
  clockHour?: number | null;
  onVehicleClick?: (v: VehiclePick | null) => void;
  followVehicle?: number | null;
  extraLayers?: Layer[];
  view?: ViewTarget | null;
  onViewChange?: (v: { longitude: number; latitude: number; zoom: number; pitch: number; bearing: number }) => void;
  interactive?: boolean;
  initialScope?: MapScope;
  mapControls?: "center" | "right" | false;
  mapInsets?: { left: number; right: number };
  areaLabel?: string;
  /** Source note in the bottom-right corner (default: simulated traffic). */
  footer?: string;
}

function basemapStyle(kind: Basemap, day: number) {
  if (kind === "none") {
    return {
      version: 8 as const,
      sources: {},
      layers: [{ id: "bg", type: "background" as const, paint: { "background-color": "#0e1825" } }],
    };
  }
  // OpenStreetMap standard raster tiles (free with attribution), desaturated; brighter by day.
  return {
    version: 8 as const,
    sources: {
      osm: {
        type: "raster" as const,
        tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
        tileSize: 256,
        maxzoom: 19,
        attribution: "© OpenStreetMap contributors",
      },
    },
    layers: [
      { id: "bg", type: "background" as const, paint: { "background-color": day > 0.5 ? "#132132" : "#0e1825" } },
      {
        id: "osm",
        type: "raster" as const,
        source: "osm",
        paint: {
          "raster-opacity": 0.28 + 0.22 * day,
          "raster-saturation": -1 + 0.55 * day,
          "raster-contrast": 0.15,
          "raster-brightness-max": 0.45 + 0.3 * day,
        },
      },
    ],
  };
}

/** Decorative wall-clock ticker for pulses and flowing detours (independent of playback). */
function useTicker(active: boolean) {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!active) return;
    let raf = 0;
    const loop = (now: number) => {
      setTick(now / 1000);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [active]);
  return tick;
}

function stateColor(ch: string | undefined): [number, number, number] {
  if (!ch) return [90, 100, 120];
  if (ch === "G" || ch === "g") return [52, 211, 153];
  if (ch === "y" || ch === "Y") return [251, 191, 36];
  if (ch === "o" || ch === "O") return [90, 100, 120];
  return [244, 63, 94];
}

function noxColor(x0: number): [number, number, number, number] {
  // NOx relative to the run's 95th percentile (square-root scale): low -> blue, mid -> amber, high -> red
  const x = Math.sqrt(Math.max(0, Math.min(1, x0)));
  if (x <= 0.02) return [60, 70, 140, 50];
  if (x < 0.6) {
    const k = x / 0.6;
    return [59 + (250 - 59) * k, 76 + (204 - 76) * k, 202 + (21 - 202) * k, 150 + 80 * k];
  }
  const k = (x - 0.6) / 0.4;
  return [250 + (239 - 250) * k, 204 + (68 - 204) * k, 21 + (68 - 21) * k, 240];
}

function co2Color(v: number): [number, number, number, number] {
  // g CO2 / km / min: 0 -> transparent violet, high -> hot yellow-white
  const x = Math.max(0, Math.min(1, v / 600));
  if (x <= 0.001) return [80, 70, 120, 40];
  if (x < 0.5) {
    const k = x / 0.5;
    return [124 + (236 - 124) * k, 58 + (72 - 58) * k, 237 + (153 - 237) * k, 140 + 80 * k];
  }
  const k = (x - 0.5) / 0.5;
  return [236 + (253 - 236) * k, 72 + (224 - 72) * k, 153 + (71 - 153) * k, 230];
}

const LABEL_PRIORITY: Record<string, number> = { expo: 5, metro: 4, hospital: 3, mall: 2, college: 1, school: 0 };

export default function TwinMap({
  geometry,
  time = 0,
  edgeStates,
  trajectories,
  signals,
  toggles = DEFAULT_TOGGLES,
  closures = [],
  detours = [],
  selectedEdge,
  highlightEdges = [],
  highlightColor = [255, 255, 255, 230],
  onEdgeClick,
  valueOverride,
  colorOverride,
  basemap = "dark",
  autoRotate = false,
  pitch = 48,
  zoom = 13.55,
  className = "",
  label,
  colorMode = "speed",
  buildings,
  pois,
  clockHour,
  onVehicleClick,
  followVehicle,
  extraLayers = [],
  view,
  onViewChange,
  interactive = true,
  initialScope = "study",
  mapControls = "right",
  mapInsets,
  areaLabel = "Study area",
  footer = "Roads, places & buildings © OpenStreetMap contributors (ODbL) · building heights mostly estimated · simulated traffic (SUMO)",
}: Props) {
  const [viewState, setViewState] = useState<any>({
    longitude: geometry.center[0],
    latitude: geometry.center[1] - 0.004,
    zoom,
    pitch: Math.max(pitch, 48),
    bearing: -18,
  });
  const ticker = useTicker(closures.length > 0 || detours.length > 0 || autoRotate || followVehicle != null);
  const lastView = useRef<string>("");
  const container = useRef<HTMLDivElement>(null);
  const fittedCity = useRef(false);
  const { city } = useCity();
  const [scope, setScope] = useState<MapScope>(initialScope);
  const [online, setOnline] = useState(false);
  const [onlineUnavailable, setOnlineUnavailable] = useState(false);
  const [readyCity, setReadyCity] = useState<string>();
  const showBuildings = toggles.buildings !== false;
  const { data: mapContext } = useQuery({
    queryKey: ["city-map-context", city?.id], queryFn: () => api.mapContext(city!.id),
    enabled: Boolean(city?.id), retry: false, staleTime: Infinity,
  });
  const { data: savedCity } = useQuery({
    queryKey: ["cached-city-tiles", city?.id], queryFn: () => fetchCachedCityTiles(city!.id),
    enabled: Boolean(city?.id), retry: false, staleTime: Infinity,
  });
  const loadedBuildings = useBuildings(city?.id, buildings == null && showBuildings);
  const buildingData = buildings ?? loadedBuildings.data;
  const { data: exteriorBuildings } = useQuery({
    queryKey: ["context-buildings", city?.id], queryFn: () => api.contextBuildings(city!.id),
    enabled: showBuildings && Boolean(mapContext && city?.id) && savedCity !== undefined && !savedCity?.supplementalBuildings,
    retry: false, staleTime: Infinity,
  });
  const { data: buildingTiles } = useQuery({
    queryKey: ["city-building-tiles"], queryFn: fetchBuildingTiles,
    enabled: showBuildings && Boolean(mapContext) && savedCity === null && viewState.zoom >= 12 && basemap !== "none",
    retry: false, staleTime: 10 * 60 * 1000,
  });
  const showRegionalRoads = scope === "city" || viewState.zoom < 12.5;
  const contextLayers = useMemo(() => {
    if (!mapContext || online || savedCity) return [];
    if (showRegionalRoads || !mapContext.regionalRoads) return offlineCityLayers(mapContext);
    const [west, south, east, north] = geometry.bounds;
    const lonPadding = (east - west) * 1.3;
    const latPadding = (north - south) * 1.3;
    const roads = mapContext.roads.filter((road) => road.path.some(([lon, lat]) =>
      lon > west - lonPadding && lon < east + lonPadding && lat > south - latPadding && lat < north + latPadding));
    return offlineCityLayers({ ...mapContext, roads });
  }, [mapContext, online, savedCity, showRegionalRoads, geometry.bounds]);
  const boundaryLayers = useMemo(() => studyAreaLayers(geometry.bounds, areaLabel, scope === "city"), [geometry.bounds, areaLabel, scope]);
  const mallLetter = city?.country === "Spain" ? "€" : "₹";
  const sky: Sky = {
    date: city?.sky_date ?? "2026-10-14",
    utcOffsetH: city?.utc_offset_h ?? 5.5,
    lat: geometry.center[1],
    lon: geometry.center[0],
  };

  function frameMap(nextScope: MapScope, useOnline: boolean, animate = true) {
    const bounds = nextScope === "city" && mapContext
      ? useOnline ? mapContext.onlineBounds : savedCity?.bounds ?? mapContext.bounds : geometry.bounds;
    const [west, south, east, north] = bounds;
    const width = Math.max(container.current?.clientWidth ?? 0, 160);
    const height = Math.max(container.current?.clientHeight ?? 0, 160);
    const margin = Math.min(72, Math.floor(Math.min(width, height) * 0.11));
    const insets = nextScope === "study" ? mapInsets : undefined;
    const scale = Math.min(1, Math.max(0, width - margin * 2 - 160) / Math.max(1, (insets?.left ?? 0) + (insets?.right ?? 0)));
    const viewport = new WebMercatorViewport({ width, height });
    const { longitude, latitude, zoom: fitZoom } = viewport.fitBounds([[west, south], [east, north]], {
      padding: { top: margin, bottom: margin, left: margin + scale * (insets?.left ?? 0), right: margin + scale * (insets?.right ?? 0) },
    });
    const framed = {
      longitude, latitude, zoom: fitZoom - (nextScope === "city" ? 0.28 : 0.08),
      pitch: nextScope === "city" ? 49 : 57, bearing: nextScope === "city" ? -12 : -18,
    };
    setScope(nextScope);
    setViewState({ ...framed, transitionDuration: animate ? 950 : 0, transitionInterpolator: animate ? new FlyToInterpolator() : undefined });
    onViewChange?.(framed);
  }

  useEffect(() => {
    if (!mapContext || savedCity === undefined || initialScope !== "city" || scope !== "city" || fittedCity.current || view) return;
    fittedCity.current = true;
    frameMap("city", false, false);
  }, [mapContext, savedCity, initialScope, scope, view]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!view) return;
    const key = JSON.stringify(view);
    if (key === lastView.current) return;
    lastView.current = key;
    const instant = view.duration === 0;
    setViewState((v: any) => ({
      ...v,
      longitude: view.longitude,
      latitude: view.latitude,
      zoom: view.zoom,
      pitch: view.pitch ?? v.pitch,
      bearing: view.bearing ?? v.bearing,
      transitionDuration: instant ? 0 : view.duration ?? 2500,
      transitionInterpolator: instant ? undefined : new FlyToInterpolator({ speed: 1.4 }),
    }));
  }, [view]);

  useEffect(() => {
    if (!autoRotate) return;
    setViewState((v: any) => ({ ...v, bearing: -18 + Math.sin(ticker / 22) * 22, transitionDuration: 0 }));
  }, [ticker, autoRotate]);

  const day = daylight(clockHour, sky);
  const dayKey = Math.round(day * 8) / 8;
  const useBuildingTiles = basemap !== "none" && showBuildings && Boolean(buildingTiles);
  const mapStyle = useMemo(() => {
    if (online || savedCity) return vectorCityStyle(showBuildings, online ? null : savedCity);
    const local = basemapStyle(basemap, dayKey);
    return useBuildingTiles && buildingTiles ? withBuildingTiles(local, buildingTiles) : local;
  }, [online, savedCity, basemap, dayKey, showBuildings, useBuildingTiles, buildingTiles]);

  const effects = useMemo(() => {
    const ambient = new AmbientLight({ color: [220, 233, 255], intensity: 0.65 + 0.28 * dayKey });
    const fill = new DirectionalLight({ color: [180, 214, 255], intensity: 0.55, direction: [-3, -4, -6] });
    if (clockHour === null || clockHour === undefined) {
      return [new LightingEffect({ ambient, fill })];
    }
    const hourKey = Math.round(clockHour * 4) / 4;
    const sun = new SunLight({ timestamp: skyTime(sky, hourKey), color: [255, 240, 220], intensity: 1.6 * dayKey + 0.05 });
    return [new LightingEffect({ ambient, sun, fill })];
  }, [clockHour === null || clockHour === undefined ? -1 : Math.round(clockHour * 4), dayKey, sky.date, sky.utcOffsetH]);

  const edgeById = useMemo(() => {
    const m = new globalThis.Map<string, EdgeGeom>();
    geometry.edges.forEach((e) => m.set(e.id, e));
    return m;
  }, [geometry]);

  const colIndex = useMemo(() => {
    const m = new globalThis.Map<string, number>();
    edgeStates?.edges.forEach((e, i) => m.set(e, i));
    return m;
  }, [edgeStates]);

  // index of the 60-s interval that contains `time`
  const ti = edgeStates ? Math.min(floorIndex(edgeStates.times, time + 59), edgeStates.times.length - 1) : 0;

  const vehicles = useMemo(() => {
    if (!trajectories || !toggles.vehicles) return null;
    let n = 0;
    const tr = trajectories;
    const pos = new Float32Array(tr.nVeh * 2);
    const col = new Uint8Array(tr.nVeh * 3);
    const rad = new Float32Array(tr.nVeh);
    const idx = new Int32Array(tr.nVeh);
    const spd = new Float32Array(tr.nVeh);
    let amb = -1;
    for (let v = 0; v < tr.nVeh; v++) {
      const a = tr.offsets[v];
      const b = tr.offsets[v + 1] - 1;
      if (b < a || time < tr.t[a] || time > tr.t[b]) continue;
      let lo = a;
      let hi = b;
      while (hi - lo > 1) {
        const mid = (lo + hi) >> 1;
        if (tr.t[mid] <= time) lo = mid;
        else hi = mid;
      }
      const span = tr.t[hi] - tr.t[lo];
      const k = span > 0 ? (time - tr.t[lo]) / span : 0;
      pos[2 * n] = tr.lon[lo] + (tr.lon[hi] - tr.lon[lo]) * k;
      pos[2 * n + 1] = tr.lat[lo] + (tr.lat[hi] - tr.lat[lo]) * k;
      const sp = tr.speed[lo] + (tr.speed[hi] - tr.speed[lo]) * k;
      const ty = tr.types ? tr.types[v] : 0;
      const st = TYPE_STYLE[ty] ?? TYPE_STYLE[0];
      const c = colorMode === "type" ? st.color : speedColor(sp);
      col[3 * n] = c[0];
      col[3 * n + 1] = c[1];
      col[3 * n + 2] = c[2];
      rad[n] = colorMode === "type" ? st.r : ty === 3 || ty === 4 ? st.r : 5;
      if (ty === 5) {
        amb = n;
        col.set([255, 255, 255], 3 * n);
      }
      idx[n] = v;
      spd[n] = sp;
      n++;
    }
    return {
      n,
      pos: pos.subarray(0, 2 * n),
      col: col.subarray(0, 3 * n),
      rad: rad.subarray(0, n),
      idx: idx.subarray(0, n),
      spd: spd.subarray(0, n),
      amb,
    };
  }, [trajectories, time, toggles.vehicles, colorMode]);

  // camera follows the selected vehicle
  useEffect(() => {
    if (followVehicle == null || !vehicles) return;
    for (let i = 0; i < vehicles.n; i++) {
      if (vehicles.idx[i] === followVehicle) {
        setViewState((v: any) => ({
          ...v,
          longitude: vehicles.pos[2 * i],
          latitude: vehicles.pos[2 * i + 1],
          zoom: Math.max(v.zoom, 16.2),
          pitch: 60,
          transitionDuration: 0,
        }));
        return;
      }
    }
  }, [followVehicle, vehicles]);

  const layers: Layer[] = [...contextLayers, ...boundaryLayers];

  layers.push(
    new PathLayer<EdgeGeom>({
      id: "roads-base",
      data: geometry.edges,
      getPath: (e) => e.path,
      getColor: day > 0.5 ? [70, 84, 110, 235] : [52, 64, 88, 230],
      getWidth: (e) => 3 + 2.4 * e.lanes,
      widthUnits: "meters",
      widthMinPixels: 1.6,
      capRounded: true,
      jointRounded: true,
      pickable: interactive,
      autoHighlight: interactive,
      highlightColor: [167, 139, 250, 200],
      onClick: (info: PickingInfo<EdgeGeom>) => info.object && onEdgeClick?.(info.object),
      updateTriggers: { getColor: [day > 0.5] },
    }),
  );

  const colorFor = (e: EdgeGeom): [number, number, number, number] => {
    if (colorOverride) return colorOverride[e.id] ?? [70, 80, 100, 50];
    if (valueOverride) {
      const v = valueOverride[e.id];
      return v === undefined ? [70, 80, 100, 60] : relColor(Math.round(v * 100));
    }
    const ci = colIndex.get(e.id);
    if (!edgeStates || ci === undefined) return [70, 80, 100, 60];
    if (toggles.co2 && toggles.pollutant === "nox" && edgeStates.nox) return noxColor(edgeStates.nox[ti][ci] / (edgeStates.nox_p95 || 1));
    if (toggles.co2 && edgeStates.co2) return co2Color(edgeStates.co2[ti][ci]);
    return relColor(edgeStates.rel[ti][ci]);
  };

  if ((toggles.congestion && edgeStates) || valueOverride || colorOverride || (toggles.co2 && (edgeStates?.co2 || edgeStates?.nox))) {
    layers.push(
      new PathLayer<EdgeGeom>({
        id: "congestion-glow",
        data: geometry.edges,
        getPath: (e) => e.path,
        getColor: (e) => {
          const c = colorFor(e);
          return [c[0], c[1], c[2], c[3] > 100 ? 55 : 0];
        },
        getWidth: (e) => 14 + 5 * e.lanes,
        widthUnits: "meters",
        widthMinPixels: 4,
        capRounded: true,
        jointRounded: true,
        updateTriggers: { getColor: [ti, edgeStates, valueOverride, colorOverride, toggles.co2, toggles.pollutant] },
        transitions: { getColor: 600 },
      }),
      new PathLayer<EdgeGeom>({
        id: "congestion",
        data: geometry.edges,
        getPath: (e) => e.path,
        getColor: colorFor,
        getWidth: (e) => 3.5 + 2.4 * e.lanes,
        widthUnits: "meters",
        widthMinPixels: 1.8,
        capRounded: true,
        jointRounded: true,
        updateTriggers: { getColor: [ti, edgeStates, valueOverride, colorOverride, toggles.co2, toggles.pollutant] },
        transitions: { getColor: 600 },
      }),
    );
  }

  if (showBuildings && !savedCity?.supplementalBuildings && exteriorBuildings?.features.length) {
    layers.push(new PolygonLayer<ContextBuilding>({
      id: "exterior-buildings-3d", data: exteriorBuildings.features,
      getPolygon: (f) => f.geometry.coordinates, extruded: true, wireframe: false,
      getElevation: (f) => f.properties.h,
      getFillColor: [Math.round(64 + 45 * dayKey), Math.round(85 + 48 * dayKey), Math.round(111 + 52 * dayKey), 240],
      material: { ambient: 0.45, diffuse: 0.65, shininess: 24, specularColor: [60, 64, 80] },
      pickable: false,
      updateTriggers: { getFillColor: [dayKey] },
    }));
  }

  if (buildingData && showBuildings && buildingData.features?.length) {
    const night = 1 - day;
    layers.push(
      new PolygonLayer<any>({
        id: "buildings-3d",
        data: buildingData.features,
        getPolygon: (f: any) => f.geometry.coordinates,
        extruded: true,
        wireframe: false,
        getElevation: (f: any) => f.properties.h,
        getFillColor: (f: any) =>
          f.properties.est
            ? [Math.round(78 + 68 * day), Math.round(106 + 66 * day), Math.round(140 + 72 * day), 240]
            : [Math.round(95 + 83 * day), Math.round(127 + 72 * day), Math.round(171 + 53 * day), 250],
        material: { ambient: 0.35 + 0.2 * night, diffuse: 0.65, shininess: 24, specularColor: [60, 64, 80] },
        pickable: false,
        updateTriggers: { getFillColor: [dayKey] },
      }),
    );
  }

  if (toggles.heat && edgeStates) {
    const pts = geometry.edges
      .map((e) => {
        const ci = colIndex.get(e.id);
        const w = ci === undefined ? 0 : edgeStates.halt[ti][ci];
        return { pos: e.path[Math.floor(e.path.length / 2)], w };
      })
      .filter((p) => p.w > 0.2);
    layers.push(
      new HeatmapLayer<{ pos: [number, number]; w: number }>({
        id: "queue-heat",
        data: pts,
        getPosition: (p) => p.pos,
        getWeight: (p) => p.w,
        radiusPixels: 45,
        intensity: 1.2,
        threshold: 0.05,
        colorRange: [
          [34, 211, 238, 60],
          [167, 139, 250, 120],
          [251, 191, 36, 170],
          [249, 115, 22, 200],
          [244, 63, 94, 230],
          [255, 255, 255, 255],
        ],
        updateTriggers: { getWeight: ti },
      }),
    );
  }

  if (trajectories && toggles.trails) {
    layers.push(
      new TripsLayer({
        id: "trails",
        data: {
          length: trajectories.nVeh,
          startIndices: trajectories.offsets.subarray(0, trajectories.nVeh),
          attributes: {
            getPath: { value: trajectories.positions, size: 2 },
            getTimestamps: { value: trajectories.t, size: 1 },
          },
        } as any,
        _pathType: "open",
        getColor: [34, 211, 238],
        opacity: 0.5,
        widthMinPixels: 2,
        trailLength: 75,
        currentTime: time,
        fadeTrail: true,
        capRounded: true,
        jointRounded: true,
      }),
    );
  }

  if (vehicles && vehicles.n > 0) {
    const attrs = {
      getPosition: { value: vehicles.pos, size: 2 },
      getFillColor: { value: vehicles.col, size: 3 },
      getRadius: { value: vehicles.rad, size: 1 },
    };
    layers.push(
      new ScatterplotLayer({
        id: "vehicles-glow",
        data: { length: vehicles.n, attributes: attrs } as any,
        radiusUnits: "meters",
        radiusScale: 2.6,
        radiusMinPixels: 3,
        opacity: 0.16,
      }),
      new ScatterplotLayer({
        id: "vehicles",
        data: { length: vehicles.n, attributes: attrs } as any,
        radiusUnits: "meters",
        radiusMinPixels: 1.5,
        radiusMaxPixels: 9,
        pickable: !!onVehicleClick,
        onClick: (info: PickingInfo) => {
          if (!onVehicleClick || info.index < 0) return;
          const i = info.index;
          const v = vehicles.idx[i];
          onVehicleClick({
            index: v,
            type: trajectories?.types ? trajectories.types[v] : 0,
            speed: vehicles.spd[i],
            lon: vehicles.pos[2 * i],
            lat: vehicles.pos[2 * i + 1],
          });
        },
      }),
    );
    if (vehicles.amb >= 0) {
      const phase = (ticker % 0.8) / 0.8;
      const p: [number, number] = [vehicles.pos[2 * vehicles.amb], vehicles.pos[2 * vehicles.amb + 1]];
      layers.push(
        new ScatterplotLayer({
          id: "ambulance-siren",
          data: [p],
          getPosition: (d: [number, number]) => d,
          getRadius: 18 + 60 * phase,
          radiusUnits: "meters",
          filled: false,
          stroked: true,
          getLineColor: phase < 0.5 ? [244, 63, 94, 255 * (1 - phase)] : [59, 130, 246, 255 * (1 - phase)],
          lineWidthMinPixels: 3,
          updateTriggers: { getRadius: phase, getLineColor: phase },
        }),
      );
    }
    if (followVehicle != null) {
      for (let i = 0; i < vehicles.n; i++) {
        if (vehicles.idx[i] === followVehicle) {
          const p: [number, number] = [vehicles.pos[2 * i], vehicles.pos[2 * i + 1]];
          layers.push(
            new ScatterplotLayer({
              id: "followed",
              data: [p],
              getPosition: (d: [number, number]) => d,
              getRadius: 14,
              radiusUnits: "meters",
              filled: false,
              stroked: true,
              getLineColor: [255, 255, 255, 255],
              lineWidthMinPixels: 2.5,
            }),
          );
          break;
        }
      }
    }
  }

  // detour routes: glowing path + flowing light
  if (detours.length) {
    const routes = detours.map((r, i) => ({
      i,
      path: r.flatMap((id) => edgeById.get(id)?.path ?? []),
    }));
    layers.push(
      new PathLayer({
        id: "detours-glow",
        data: routes,
        getPath: (r: { path: [number, number][] }) => r.path,
        getColor: [217, 70, 239, 60],
        getWidth: 70,
        widthUnits: "meters",
        widthMinPixels: 10,
        capRounded: true,
        jointRounded: true,
      }),
      new PathLayer({
        id: "detours",
        data: routes,
        getPath: (r: { path: [number, number][] }) => r.path,
        getColor: (r: { i: number }) => (r.i === 0 ? [217, 70, 239, 235] : r.i === 1 ? [56, 189, 248, 200] : [167, 139, 250, 170]),
        getWidth: (r: { i: number }) => (r.i === 0 ? 26 : 18),
        widthUnits: "meters",
        widthMinPixels: 4,
        capRounded: true,
        jointRounded: true,
      }),
    );
    const flows = routes.map((r) => {
      let acc = 0;
      const ts: number[] = [0];
      for (let k = 1; k < r.path.length; k++) {
        const [x0, y0] = r.path[k - 1];
        const [x1, y1] = r.path[k];
        acc += Math.hypot((x1 - x0) * Math.cos((y0 * Math.PI) / 180), y1 - y0) * 111000;
        ts.push(acc);
      }
      return { path: r.path, timestamps: ts, total: acc };
    });
    const maxLen = Math.max(1, ...flows.map((f) => f.total));
    layers.push(
      new TripsLayer({
        id: "detour-flow",
        data: flows,
        getPath: (f: { path: [number, number][] }) => f.path,
        getTimestamps: (f: { timestamps: number[] }) => f.timestamps,
        getColor: [255, 255, 255],
        widthMinPixels: 4,
        trailLength: 700,
        currentTime: (ticker * 900) % (maxLen + 700),
        capRounded: true,
        jointRounded: true,
        fadeTrail: true,
      }),
    );
  }

  if (toggles.signals && geometry.links.length) {
    const linkState = (l: Geometry["links"][number]) => {
      const seq = signals?.[l.tls];
      if (!seq || !seq.length) return [90, 100, 120] as [number, number, number];
      let lo = 0;
      let hi = seq.length - 1;
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1;
        if (seq[mid][0] <= time) lo = mid;
        else hi = mid - 1;
      }
      const st = seq[lo][1];
      const chars = l.idx.map((i) => st[i]);
      if (chars.some((c) => c === "G" || c === "g")) return stateColor("G");
      if (chars.some((c) => c === "y" || c === "Y")) return stateColor("y");
      if (chars.every((c) => c === "O" || c === "o")) return stateColor("o");
      return stateColor("r");
    };
    layers.push(
      new ScatterplotLayer({
        id: "signal-heads",
        data: geometry.links,
        getPosition: (l: Geometry["links"][number]) => l.pos,
        getFillColor: linkState,
        getRadius: 6,
        radiusUnits: "meters",
        radiusMinPixels: 2.5,
        stroked: true,
        getLineColor: [10, 14, 23],
        lineWidthMinPixels: 1,
        updateTriggers: { getFillColor: [Math.floor(time / 2), signals] },
      }),
    );
  }

  const hl = [...highlightEdges, ...(selectedEdge ? [selectedEdge] : [])];
  if (hl.length) {
    layers.push(
      new PathLayer({
        id: "highlight",
        data: hl.map((id) => edgeById.get(id)).filter(Boolean) as EdgeGeom[],
        getPath: (e: EdgeGeom) => e.path,
        getColor: highlightColor,
        getWidth: 18,
        widthUnits: "meters",
        widthMinPixels: 4,
        capRounded: true,
        updateTriggers: { getColor: highlightColor },
      }),
    );
  }

  if (pois?.length && toggles.pois !== false) {
    const data = pois.filter((p) => POI_STYLE[p.kind]);
    layers.push(
      new ScatterplotLayer<Poi>({
        id: "poi-dots",
        data,
        getPosition: (p) => [p.lon, p.lat],
        getFillColor: (p) => [...POI_STYLE[p.kind].color, 235] as [number, number, number, number],
        getRadius: (p) => (p.kind === "expo" ? 34 : 22),
        radiusUnits: "meters",
        radiusMinPixels: 7,
        stroked: true,
        getLineColor: [255, 255, 255, 230],
        lineWidthMinPixels: 1.5,
        pickable: interactive,
      }),
      new TextLayer<Poi>({
        id: "poi-letters",
        data,
        getPosition: (p) => [p.lon, p.lat],
        getText: (p) => (p.kind === "mall" ? mallLetter : POI_STYLE[p.kind].letter),
        getSize: 11,
        getColor: [255, 255, 255],
        fontWeight: 800,
        fontFamily: "Inter, sans-serif",
        characterSet: "auto",
      }),
      new TextLayer<Poi, CollisionFilterExtensionProps<Poi>>({
        id: "poi-labels",
        data: data.filter((p) => (p.kind !== "college" || viewState.zoom > 14.5) && (p.kind !== "school" || viewState.zoom > 16)),
        getPosition: (p) => [p.lon, p.lat],
        getText: (p) => (p.name.length > 30 ? `${p.name.slice(0, 29).trimEnd()}…` : p.name),
        // overlapping labels are hidden, the more important places win (full name on hover)
        extensions: [new CollisionFilterExtension()],
        getCollisionPriority: (p) => LABEL_PRIORITY[p.kind] ?? 0,
        getSize: 11,
        getColor: [226, 232, 240, 235],
        getPixelOffset: [0, -18],
        fontFamily: "Inter, sans-serif",
        fontWeight: 600,
        characterSet: "auto",
        background: true,
        getBackgroundColor: [10, 14, 23, 200],
        backgroundPadding: [4, 2],
        visible: viewState.zoom > 13.2,
      }),
    );
  }

  if (closures.length) {
    const cs = closures
      .map((id) => edgeById.get(id))
      .filter(Boolean)
      .map((e) => ({ e: e as EdgeGeom, mid: (e as EdgeGeom).path[Math.floor((e as EdgeGeom).path.length / 2)] }));
    const phase = (ticker % 1.6) / 1.6;
    layers.push(
      new PathLayer({
        id: "closed-road",
        data: cs,
        getPath: (c: { e: EdgeGeom }) => c.e.path,
        getColor: [244, 63, 94, 255],
        getWidth: 22,
        widthUnits: "meters",
        widthMinPixels: 5,
        capRounded: true,
      }),
      new ScatterplotLayer({
        id: "closure-pulse",
        data: cs,
        getPosition: (c: { mid: [number, number] }) => c.mid,
        getRadius: 40 + 160 * phase,
        radiusUnits: "meters",
        filled: false,
        stroked: true,
        getLineColor: [244, 63, 94, Math.round(255 * (1 - phase))],
        lineWidthMinPixels: 3,
        updateTriggers: { getRadius: phase, getLineColor: phase },
      }),
      new ScatterplotLayer({
        id: "closure-core",
        data: cs,
        getPosition: (c: { mid: [number, number] }) => c.mid,
        getRadius: 26,
        radiusUnits: "meters",
        radiusMinPixels: 6,
        getFillColor: [244, 63, 94, 255],
        stroked: true,
        getLineColor: [255, 255, 255],
        lineWidthMinPixels: 2,
      }),
      new TextLayer({
        id: "closure-label",
        data: cs,
        getPosition: (c: { mid: [number, number] }) => c.mid,
        getText: () => "ROAD CLOSED",
        getSize: 13,
        getColor: [255, 255, 255],
        getPixelOffset: [0, -24],
        fontFamily: "Inter, sans-serif",
        fontWeight: 700,
        background: true,
        getBackgroundColor: [244, 63, 94, 230],
        backgroundPadding: [6, 3],
      }),
    );
  }

  layers.push(...extraLayers);

  const tooltip = ({ object, layer }: PickingInfo) => {
    if (!object) return null;
    const style = { background: "rgba(10,14,23,0.92)", color: "#e2e8f0", border: "1px solid rgba(148,163,184,0.25)", borderRadius: "10px", padding: "8px 10px" };
    if (layer?.id === "poi-dots") {
      const p = object as Poi;
      return { html: `<div style="font-family:Inter;font-size:12px"><b>${esc(p.name)}</b><br/>${esc(POI_STYLE[p.kind]?.label ?? p.kind)} · OpenStreetMap</div>`, style };
    }
    if ((object as any).tooltipHtml) return { html: (object as any).tooltipHtml as string, style };
    if (layer?.id !== "roads-base") return null;
    const e = object as EdgeGeom;
    let extra = "";
    const ci = colIndex.get(e.id);
    if (edgeStates && ci !== undefined) {
      const rel = edgeStates.rel[ti][ci];
      extra = `<div style="margin-top:4px">relative speed: <b>${rel < 0 ? "no vehicles" : (rel / 100).toFixed(2)}</b><br/>halting: <b>${edgeStates.halt[ti][ci]}</b> veh${edgeStates.co2 ? `<br/>CO₂: <b>${edgeStates.co2[ti][ci]}</b> g/km/min` : ""}${edgeStates.nox ? `<br/>NOx: <b>${edgeStates.nox[ti][ci]}</b> mg/km/min` : ""}</div>`;
    }
    return {
      html: `<div style="font-family:Inter;font-size:12px"><b>${esc(e.name || e.type)}</b><br/>${esc(e.type)} · ${e.lanes} lane(s) · ${Math.round(e.length)} m · ${Math.round(e.speed * 3.6)} km/h<br/><span style="opacity:.6">${esc(e.id)}</span>${extra}</div>`,
      style,
    };
  };

  return (
    <div className={className} ref={container}>
      <div className="relative h-full w-full overflow-hidden rounded-[inherit]">
        <DeckGL
          useDevicePixels={Math.min(window.devicePixelRatio || 1, 1.5)}
          viewState={viewState}
          onViewStateChange={(e) => {
            setViewState(e.viewState as any);
            onViewChange?.(e.viewState as any);
          }}
          controller={interactive ? { dragRotate: true, touchRotate: true } : false}
          layers={layers}
          effects={effects}
          getTooltip={tooltip as any}
          getCursor={({ isHovering }) => (isHovering && (onEdgeClick || onVehicleClick) ? "pointer" : "grab")}
        >
          <Map mapLib={maplibregl as any} mapStyle={mapStyle as any} attributionControl={false}
            onIdle={(event) => {
              if (!online && savedCity && event.target.getSource("overview") && event.target.isSourceLoaded("overview")) {
                setReadyCity(city?.id);
              }
            }}
            onError={online ? () => {
              setOnline(false);
              setOnlineUnavailable(true);
              if (scope === "city") frameMap("city", false);
            } : undefined}
          />
        </DeckGL>
        {day < 0.15 && clockHour != null && (
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_40%,rgba(2,6,23,0.55))]" />
        )}
        {label && (
          <div className="pointer-events-none absolute left-3 top-3 rounded-lg border border-white/10 bg-ink-900/80 px-3 py-1.5 text-xs font-semibold tracking-wide text-slate-200 backdrop-blur">
            {label}
          </div>
        )}
        {interactive && mapControls && mapContext && (
          <div className={`absolute z-10 flex max-w-[calc(100%-1rem)] flex-col items-end gap-1.5 ${label ? "top-12 xl:top-3" : "top-3"} ${mapControls === "center" ? "right-2 sm:left-1/2 sm:right-auto sm:-translate-x-1/2" : "right-2 sm:right-3"}`}>
            <div role="group" aria-label="Map view" className="flex items-center gap-0.5 rounded-xl border border-cyan-100/15 bg-[#101c2c]/95 p-1 text-[11px] font-semibold text-slate-200 shadow-[0_10px_30px_#030913b0] backdrop-blur-xl">
              <button type="button" aria-pressed={scope === "city"} onClick={() => frameMap("city", online)} className="flex items-center gap-1.5 rounded-lg px-2.5 py-2 hover:bg-white/10 aria-pressed:bg-teal-300 aria-pressed:text-slate-950">
                <Globe2 size={14} /> City view
              </button>
              <button type="button" aria-pressed={scope === "study"} onClick={() => frameMap("study", online)} className="flex items-center gap-1.5 rounded-lg px-2.5 py-2 hover:bg-white/10 aria-pressed:bg-teal-300 aria-pressed:text-slate-950">
                <Focus size={14} /> Study area
              </button>
              <button type="button" aria-label="Rotate 3D map" title="Rotate 3D map" onClick={() => {
                const next = { ...viewState, pitch: 57, bearing: viewState.bearing + 35, transitionDuration: 350, transitionInterpolator: undefined };
                setViewState(next);
                onViewChange?.(next);
              }} className="rounded-lg p-2 hover:bg-white/10">
                <RotateCcw size={15} />
              </button>
              <button type="button" aria-label="Online city basemap" title="Online city basemap" aria-pressed={online} onClick={() => {
                const next = !online;
                setOnline(next);
                setOnlineUnavailable(false);
                frameMap("city", next);
              }} className="flex items-center gap-1.5 rounded-lg px-2 py-2 hover:bg-white/10 aria-pressed:bg-teal-300 aria-pressed:text-slate-950">
                <Box size={15} /> Online
              </button>
            </div>
            {scope === "city" && !online && (
              <div className="rounded-md bg-[#101c2c]/90 px-2 py-1 text-[10px] text-slate-300">
                {onlineUnavailable ? "Online basemap unavailable. Showing the saved map."
                  : savedCity === undefined || (savedCity && readyCity !== city?.id) ? "Loading city map…"
                  : savedCity ? (showBuildings ? "Saved city map · 3D buildings" : "Saved city map")
                  : mapContext.regionalRoads ? "Saved regional roads" : "Saved map · central Greater Noida"}
              </div>
            )}
          </div>
        )}
        <div className="pointer-events-none absolute bottom-1 right-2 text-right text-[10px] text-slate-400">
          {footer}{online || savedCity || useBuildingTiles ? " · OpenFreeMap / OpenMapTiles" : ""}
          {!online && savedCity?.supplementalBuildings ? " · Microsoft Global ML Building Footprints" : ""}
        </div>
      </div>
    </div>
  );
}
