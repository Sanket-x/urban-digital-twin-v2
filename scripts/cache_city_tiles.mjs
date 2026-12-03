// Cache the OpenFreeMap vector tiles for the dashboard's city views.
import { createReadStream } from 'node:fs';
import { mkdir, readFile, rename, stat, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { resolve, dirname } from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { gunzipSync } from 'node:zlib';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const output = resolve(root, 'frontend/public/assets/city-tiles');
const provider = 'https://tiles.openfreemap.org';
const source = `${provider}/planet/latest`;
const minzoom = 9;
const maxzoom = 14;
const cities = ['greater_noida', 'madrid_core'];
const require = createRequire(resolve(root, 'frontend/package.json'));
const { VectorTile } = require('@mapbox/vector-tile');
const Pbf = require('pbf');
const { GeoJSONVT } = await import(new URL('../frontend/node_modules/@maplibre/geojson-vt/dist/geojson-vt.mjs', import.meta.url).href);
const { fromGeojsonVt } = await import(pathToFileURL(require.resolve('@maplibre/vt-pbf')).href);

function tileXY(lon, lat, zoom) {
  const world = 2 ** zoom;
  return [Math.floor((lon + 180) / 360 * world), Math.floor((1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2 * world)];
}

function tilesIn(bounds) {
  const [west, south, east, north] = bounds;
  const result = [];
  for (let zoom = minzoom; zoom <= maxzoom; zoom++) {
    const [firstX, firstY] = tileXY(west, north, zoom);
    const [lastX, lastY] = tileXY(east, south, zoom);
    for (let x = firstX; x <= lastX; x++) {
      for (let y = firstY; y <= lastY; y++) result.push({ zoom, x, y });
    }
  }
  return result;
}

async function downloadTile(template, destination, { zoom, x, y }) {
  const filename = resolve(destination, String(zoom), String(x), `${y}.pbf`);
  if (await stat(filename).then(s => s.isFile(), () => false)) return;
  const url = template.replace('{z}', String(zoom)).replace('{x}', String(x)).replace('{y}', String(y));
  for (let attempt = 0; ; attempt++) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(18000) });
      if (!response.ok) throw new Error(`${response.status} fetching ${zoom}/${x}/${y}`);
      let bytes = Buffer.from(await response.arrayBuffer());
      if (bytes[0] === 0x1f && bytes[1] === 0x8b) bytes = gunzipSync(bytes);
      if (bytes.length && bytes[0] !== 0x1a) throw new Error(`Unexpected vector tile response for ${zoom}/${x}/${y}`);
      await mkdir(dirname(filename), { recursive: true });
      await writeFile(`${filename}.tmp`, bytes);
      await rename(`${filename}.tmp`, filename);
      return;
    } catch (error) {
      if (attempt === 2) throw error;
      await new Promise(done => setTimeout(done, 500 * (attempt + 1)));
    }
  }
}

async function buildOverview(city, manifest) {
  const roads = [];
  const buildings = [];
  const destination = resolve(output, manifest.release);
  const supplemental = resolve(root, 'data/raw', `${city}_microsoft_buildings.geojsonl`);
  const hasSupplement = await stat(supplemental).then(s => s.isFile() && s.size > 0, () => false);
  const tiles = tilesIn(manifest.bounds).filter(({ zoom }) => zoom === 12 || zoom === manifest.maxzoom);
  for (const { zoom, x, y } of tiles) {
    if (hasSupplement && zoom === manifest.maxzoom) continue;
    const data = await readFile(resolve(destination, String(zoom), String(x), `${y}.pbf`));
    const vector = new VectorTile(new Pbf(data));
    const isBuilding = zoom === manifest.maxzoom;
    const layer = vector.layers[isBuilding ? 'building' : 'transportation'];
    for (let index = 0; index < (layer?.length ?? 0); index++) {
      const item = layer.feature(index);
      const props = item.properties;
      if (isBuilding) {
        if ([true, 1, 'true', '1'].includes(props.hide_3d)) continue;
        const [left, top, right, bottom] = item.bbox();
        const centerX = (left + right) / 2;
        const centerY = (top + bottom) / 2;
        if (centerX < 0 || centerY < 0 || centerX >= item.extent || centerY >= item.extent) continue;
      } else if (item.type !== 2 || ['path', 'rail', 'ferry', 'service'].includes(props.class)) continue;
      const { geometry } = item.toGeoJSON(x, y, zoom);
      const properties = isBuilding
        ? { render_height: Number(props.render_height) || 8, render_min_height: Number(props.render_min_height) || 0 }
        : { class: props.class || 'other' };
      (isBuilding ? buildings : roads).push({ type: 'Feature', geometry, properties });
    }
  }
  const cityOverviewBuildings = [];
  if (hasSupplement) {
    const [west, south, east, north] = JSON.parse(await readFile(resolve(root, 'networks', city, 'network_info.json'), 'utf8')).bbox;
    for await (const line of createInterface({ input: createReadStream(supplemental), crlfDelay: Infinity })) {
      const building = JSON.parse(line);
      let lowX = Infinity, lowY = Infinity, highX = -Infinity, highY = -Infinity;
      for (const [lon, lat] of building.geometry.coordinates[0]) {
        lowX = Math.min(lowX, lon);
        lowY = Math.min(lowY, lat);
        highX = Math.max(highX, lon);
        highY = Math.max(highY, lat);
      }
      const lon = (lowX + highX) / 2;
      const lat = (lowY + highY) / 2;
      if (lon >= west && lon <= east && lat >= south && lat <= north) continue;
      buildings.push(building);
      const boundingArea = (highX - lowX) * (highY - lowY) * 111320 ** 2 * Math.cos(lat * Math.PI / 180);
      if (boundingArea >= 260) cityOverviewBuildings.push(building);
    }
  }
  const extent = 8192;
  const buildingMaxzoom = hasSupplement ? 14 : 13;
  const roadIndex = new GeoJSONVT({ type: 'FeatureCollection', features: roads }, { extent, maxZoom: 11, tolerance: 5 });
  const buildingIndex = new GeoJSONVT({ type: 'FeatureCollection', features: buildings }, { extent, maxZoom: buildingMaxzoom, tolerance: 0.5 });
  const lowZoomBuildings = hasSupplement
    ? new GeoJSONVT({ type: 'FeatureCollection', features: cityOverviewBuildings }, { extent, maxZoom: 11, tolerance: 0.5 })
    : buildingIndex;
  for (const { zoom, x, y } of tilesIn(manifest.bounds).filter(tile => tile.zoom <= buildingMaxzoom)) {
    const layers = {};
    const roadTile = zoom < 12 ? roadIndex.getTile(zoom, x, y) : null;
    const buildingTile = (zoom < 12 ? lowZoomBuildings : buildingIndex).getTile(zoom, x, y);
    if (roadTile?.features.length) layers.transportation = roadTile;
    if (buildingTile?.features.length) layers.building = buildingTile;
    const target = resolve(destination, 'overview', city, String(zoom), String(x), `${y}.pbf`);
    await mkdir(dirname(target), { recursive: true });
    await writeFile(`${target}.tmp`, fromGeojsonVt(layers, { version: 2, extent }));
    await rename(`${target}.tmp`, target);
  }
  console.log(`${city}: city map uses ${roads.length} street segments and ${buildings.length} building footprints`);
  return { buildingMaxzoom, buildingCount: buildings.length, supplementalBuildings: hasSupplement };
}

async function saveManifest(city, manifest) {
  const target = resolve(output, `${city}.json`);
  await writeFile(`${target}.tmp`, JSON.stringify({ ...manifest, overview: true }));
  await rename(`${target}.tmp`, target);
}

const requestedCities = process.argv.slice(2).filter(arg => arg !== '--overview-only');
const selectedCities = requestedCities.length ? requestedCities : cities;
if (selectedCities.some(city => !cities.includes(city))) throw new Error('Unknown city');
if (process.argv.includes('--overview-only')) {
  for (const city of selectedCities) {
    const manifest = JSON.parse(await readFile(resolve(output, `${city}.json`), 'utf8'));
    await saveManifest(city, { ...manifest, ...await buildOverview(city, manifest) });
  }
  process.exit(0);
}

const response = await fetch(source, { signal: AbortSignal.timeout(18000) });
if (!response.ok) throw new Error(`OpenFreeMap catalog returned ${response.status}`);
const tilejson = await response.json();
const template = tilejson.tiles?.[0];
const release = typeof template === 'string' && template.match(/^https:\/\/tiles\.openfreemap\.org\/planet\/([\w-]+)\//)?.[1];
if (!release || !['{z}', '{x}', '{y}'].every(pattern => template.includes(pattern))) throw new Error('Unexpected OpenFreeMap tile catalog');
const destination = resolve(output, release);
for (const city of selectedCities) {
  const { onlineBounds: bounds } = JSON.parse(await readFile(resolve(root, 'networks', city, 'map_context.json'), 'utf8'));
  const tiles = tilesIn(bounds);
  let cursor = 0;
  let completed = 0;
  const errors = [];
  console.log(`${city}: caching ${tiles.length} vector tiles from ${release}`);
  await Promise.all(Array.from({ length: 8 }, async () => {
    while (cursor < tiles.length) {
      const tile = tiles[cursor++];
      try {
        await downloadTile(template, destination, tile);
        if (++completed % 30 === 0) console.log(`${city}: ${completed}/${tiles.length} ready`);
      } catch (error) {
        errors.push(error);
        if (errors.length >= 8) return;
      }
    }
  }));
  if (errors.length) throw new Error(`${city}: complete cache unavailable (${completed}/${tiles.length}). ${errors[0].message}`);
  const manifest = { release, minzoom, maxzoom, bounds, tileCount: tiles.length };
  await saveManifest(city, { ...manifest, ...await buildOverview(city, manifest) });
  console.log(`${city}: cached ${completed} tiles`);
}
