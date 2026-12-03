// Download and crop Microsoft's Global ML Building Footprints to the city map extents.
import { createWriteStream } from 'node:fs';
import { readFile, rename } from 'node:fs/promises';
import { once } from 'node:events';
import { createInterface } from 'node:readline';
import { Readable } from 'node:stream';
import { finished } from 'node:stream/promises';
import { createGunzip } from 'node:zlib';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const catalog = 'https://bfppub.blob.core.windows.net/%24web/2026-08-13/dataset-links.csv';
const countries = { greater_noida: 'India', madrid_core: 'Spain' };
const zoom = 9;

function tileXY(lon, lat) {
  const world = 2 ** zoom;
  return [Math.floor((lon + 180) / 360 * world), Math.floor((1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2 * world)];
}

function quadKey(x, y) {
  let key = '';
  for (let bit = zoom - 1; bit >= 0; bit--) key += ((x >> bit) & 1) + 2 * ((y >> bit) & 1);
  return key;
}

async function get(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(150000) });
  if (!response.ok) throw new Error(`Microsoft dataset returned ${response.status} for ${url}`);
  return response;
}

const rows = (await (await get(catalog)).text()).split(/\r?\n/).map(row => row.split(','));
const cities = process.argv.slice(2);
for (const city of cities.length ? cities : Object.keys(countries)) {
  if (!(city in countries)) throw new Error(`Unknown city ${city}`);
  const { onlineBounds: [west, south, east, north] } = JSON.parse(await readFile(resolve(root, 'networks', city, 'map_context.json'), 'utf8'));
  const [x0, y0] = tileXY(west, north);
  const [x1, y1] = tileXY(east, south);
  const keys = new Set();
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) keys.add(quadKey(x, y));
  const sources = rows.filter(([country, key]) => countries[city] === country && keys.has(key));
  if (!sources.length) throw new Error(`No building archives found for ${city}`);
  const target = resolve(root, 'data/raw', `${city}_microsoft_buildings.geojsonl`);
  const out = createWriteStream(`${target}.tmp`);
  let count = 0;
  try {
    for (const [, key, url, size] of sources) {
      if (new URL(url).hostname !== 'bfppub.z5.web.core.windows.net') throw new Error('Unexpected footprint archive host');
      console.log(`${city}: reading footprint archive ${key} (${size})`);
      const response = await get(url);
      const stream = Readable.fromWeb(response.body);
      const decoded = response.headers.get('content-encoding') === 'gzip' ? stream : stream.pipe(createGunzip());
      for await (const line of createInterface({ input: decoded, crlfDelay: Infinity })) {
        const feature = JSON.parse(line);
        if (feature.geometry?.type !== 'Polygon') continue;
        const ring = feature.geometry.coordinates[0];
        const [lon, lat] = ring[0];
        if (lon < west || lon > east || lat < south || lat > north) continue;
        const height = Number(feature.properties?.height);
        feature.properties = { render_height: height > 0 ? height : 8 };
        if (!out.write(`${JSON.stringify(feature)}\n`)) await once(out, 'drain');
        count++;
      }
    }
    if (!count) throw new Error(`No buildings intersected ${city}`);
    out.end();
    await finished(out);
    await rename(`${target}.tmp`, target);
    console.log(`${city}: saved ${count.toLocaleString()} footprints in the city extent`);
  } finally {
    out.destroy();
  }
}
