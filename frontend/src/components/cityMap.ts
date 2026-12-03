import { PathLayer, PolygonLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import type { Layer } from "@deck.gl/core";
import type { CityMapContext, Geometry } from "../lib/api";

const INK = "#0e1825";
const ROAD_CLASS = ["get", "class"];
const TILE_ORIGIN = "https://tiles.openfreemap.org";
const CITY_TILES = `${TILE_ORIGIN}/planet`;
const ATTRIBUTION = "OpenFreeMap · OpenMapTiles · © OpenStreetMap contributors";
const CITY_LIGHT = { position: [1.5, 210, 55], color: "#deeaff", intensity: 0.42 };
interface BuildingTiles { tiles: string[]; minzoom: number; maxzoom: number }
interface CachedCityTiles {
  bounds: Geometry["bounds"];
  streets: BuildingTiles;
  overview: BuildingTiles;
  supplementalBuildings: boolean;
}

export async function fetchCachedCityTiles(city: string): Promise<CachedCityTiles | null> {
  try {
    const root = new URL("assets/city-tiles/", document.baseURI).href;
    const response = await fetch(`${root}${encodeURIComponent(city)}.json`);
    if (!response.ok) return null;
    const manifest = await response.json();
    if (!manifest.overview || typeof manifest.release !== "string" || !/^[\w-]+$/.test(manifest.release)) return null;
    const dataset = `${root}${manifest.release}/`;
    return {
      bounds: manifest.bounds,
      streets: { tiles: [`${dataset}{z}/{x}/{y}.pbf`], minzoom: manifest.minzoom, maxzoom: manifest.maxzoom },
      overview: { tiles: [`${dataset}overview/${encodeURIComponent(city)}/{z}/{x}/{y}.pbf`], minzoom: manifest.minzoom, maxzoom: manifest.buildingMaxzoom ?? 13 },
      supplementalBuildings: manifest.supplementalBuildings === true,
    };
  } catch {
    return null;
  }
}

function buildingTileLayer(source: string, showBuildings: boolean) {
  return {
    id: "city-buildings", type: "fill-extrusion", source, "source-layer": "building", minzoom: 12,
    filter: ["!=", ["get", "hide_3d"], true],
    layout: { visibility: showBuildings ? "visible" : "none" },
    paint: {
      "fill-extrusion-color": "#536f8b",
      "fill-extrusion-height": ["coalesce", ["get", "render_height"], 8],
      "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
      "fill-extrusion-opacity": 0.86,
    },
  };
}

export async function fetchBuildingTiles(): Promise<BuildingTiles | null> {
  try {
    const response = await fetch(CITY_TILES, { signal: AbortSignal.timeout(6000) });
    if (response.status !== 200) return null;
    const data = await response.json();
    const tiles = Array.isArray(data.tiles) ? data.tiles.filter((url: unknown) =>
      typeof url === "string" && url.startsWith(`${TILE_ORIGIN}/`)) : [];
    if (!tiles.length) return null;
    return { tiles, minzoom: Number.isInteger(data.minzoom) ? data.minzoom : 0, maxzoom: Number.isInteger(data.maxzoom) ? data.maxzoom : 14 };
  } catch {
    return null;
  }
}

export function withBuildingTiles<T extends { sources: object; layers: unknown[] }>(style: T, tileSource: BuildingTiles) {
  return {
    ...style,
    light: CITY_LIGHT,
    sources: { ...style.sources, exterior: { type: "vector", ...tileSource, attribution: ATTRIBUTION } },
    layers: [...style.layers, buildingTileLayer("exterior", true)],
  };
}

function streetTileLayer(source: string, minzoom: number, maxzoom?: number) {
  return {
    id: `${source}-streets`, type: "line", source, "source-layer": "transportation", minzoom, ...(maxzoom === undefined ? {} : { maxzoom }),
    filter: ["!", ["in", ROAD_CLASS, ["literal", ["path", "rail", "ferry"]]]],
    paint: {
      "line-color": ["match", ROAD_CLASS, ["motorway", "trunk"], "#5d7a94", ["primary", "secondary"], "#465e76", "#293c50"],
      "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.4, 12, 0.9, 16, 2.4, 20, 7],
      "line-opacity": 0.9,
    },
  };
}

export function vectorCityStyle(showBuildings: boolean, saved?: CachedCityTiles | null) {
  const sources = saved ? {
    city: { type: "vector", ...saved.streets, bounds: saved.bounds, attribution: ATTRIBUTION },
    overview: { type: "vector", ...saved.overview, bounds: saved.bounds, attribution: saved.supplementalBuildings ? "Microsoft Global ML Building Footprints · CDLA Permissive 2.0" : ATTRIBUTION },
  } : { city: { type: "vector", url: CITY_TILES, attribution: ATTRIBUTION } };
  return {
    version: 8,
    light: CITY_LIGHT,
    sources,
    layers: [
      { id: "city-ground", type: "background", paint: { "background-color": INK } },
      { id: "city-parks", type: "fill", source: "city", "source-layer": "park", paint: { "fill-color": "#152925" } },
      { id: "city-water", type: "fill", source: "city", "source-layer": "water", paint: { "fill-color": "#16324a" } },
      ...(saved ? [streetTileLayer("overview", saved.overview.minzoom, 12)] : []),
      streetTileLayer("city", saved ? 12 : 8),
      ...(saved ? [{ ...buildingTileLayer("overview", showBuildings), id: "overview-buildings", minzoom: saved.overview.minzoom, ...(saved.supplementalBuildings ? {} : { maxzoom: 14 }) }] : []),
      ...(saved?.supplementalBuildings ? [] : [{ ...buildingTileLayer("city", showBuildings), minzoom: saved ? 14 : 12 }]),
    ],
  };
}

export function offlineCityLayers(context: CityMapContext): Layer[] {
  return [
    new PolygonLayer<CityMapContext["areas"][number]>({
      id: "city-landcover", data: context.areas, getPolygon: (a) => a.outline, stroked: false,
      getFillColor: (a) => a.water ? [33, 76, 105, 220] : [27, 57, 54, 205],
    }),
    new PathLayer<CityMapContext["roads"][number]>({
      id: "city-streets", data: context.roads, getPath: (r) => r.path,
      getColor: (r) => r.rank === 2 ? [109, 135, 157, 180] : r.rank === 1 ? [72, 103, 132, 178] : [49, 70, 94, 160],
      getWidth: (r) => 0.55 + r.rank * 0.35, widthUnits: "pixels", widthMinPixels: 0.55, capRounded: true,
    }),
    new TextLayer<CityMapContext["labels"][number]>({
      id: "city-place-labels", data: context.labels, getPosition: (p) => p.position, getText: (p) => p.name,
      getSize: 10, sizeUnits: "pixels", getColor: [174, 198, 221, 196], getPixelOffset: [0, 14], fontFamily: "Arial",
    }),
  ];
}

export function studyAreaLayers(bounds: Geometry["bounds"], label: string, showLabel: boolean): Layer[] {
  const [west, south, east, north] = bounds;
  const corners: [number, number, number][] = [[west, south, 0], [east, south, 0], [east, north, 0], [west, north, 0]];
  const outline = [...corners, corners[0]];
  const layers: Layer[] = [
    new PolygonLayer({
      id: "study-area-surface", data: [corners], getPolygon: (d) => d, stroked: false,
      getFillColor: [26, 111, 116, 58], parameters: { depthWriteEnabled: false },
    }),
    new PathLayer({
      id: "study-area-outline-glow", data: [outline], getPath: (d) => d, getColor: [46, 226, 218, 45],
      getWidth: 5, widthUnits: "pixels", jointRounded: true,
    }),
    new PathLayer({
      id: "study-area-outline", data: [outline], getPath: (d) => d, getColor: [108, 238, 226, 230],
      getWidth: 1.35, widthUnits: "pixels", jointRounded: true,
    }),
    new ScatterplotLayer({
      id: "study-area-corners", data: corners, getPosition: (p) => p,
      getRadius: 2.5, radiusUnits: "pixels", getFillColor: [157, 252, 234, 237],
    }),
  ];
  if (showLabel) {
    layers.push(new TextLayer({
      id: "study-area-label", data: [{ position: [(west + east) / 2, north, 0] as [number, number, number], label }],
      getPosition: (d) => d.position, getText: (d) => d.label, getSize: 11, sizeUnits: "pixels",
      getColor: [199, 255, 242, 255], getPixelOffset: [0, -16], fontFamily: "Arial", fontWeight: 700,
      getBackgroundColor: [12, 40, 46, 235], background: true, backgroundPadding: [7, 4],
    }));
  }
  return layers;
}
