// Map lighting: where and when the simulated day happens, and how high the sun is then.

/** Where and when the simulated day happens, for the lighting (config/networks.yaml: utc_offset_h, sky_date). */
export interface Sky {
  date: string;
  utcOffsetH: number;
  lat: number;
  lon: number;
}

/** UTC time (ms) of a local clock hour on the sky date. */
export function skyTime(sky: Sky, hour: number): number {
  return Date.parse(`${sky.date}T00:00:00Z`) + (hour - sky.utcOffsetH) * 3600_000;
}

/** Sun elevation in degrees (approximate solar coordinates of the US Naval Observatory, about 1° accurate:
 * https://aa.usno.navy.mil/faq/sun_approx). */
export function sunElevation(utcMs: number, lat: number, lon: number): number {
  const r = Math.PI / 180;
  const d = utcMs / 86_400_000 + 2440587.5 - 2451545.0; // days since J2000.0
  const g = (357.529 + 0.98560028 * d) * r;
  const q = 280.459 + 0.98564736 * d;
  const l = (q + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * r;
  const e = (23.439 - 0.00000036 * d) * r;
  const dec = Math.asin(Math.sin(e) * Math.sin(l));
  const ra = Math.atan2(Math.cos(e) * Math.sin(l), Math.cos(l));
  const gmst = (18.697374558 + 24.06570982441908 * d) % 24;
  const ha = (gmst * 15 + lon) * r - ra;
  return Math.asin(Math.sin(lat * r) * Math.sin(dec) + Math.cos(lat * r) * Math.cos(dec) * Math.cos(ha)) / r;
}

/** 0 at night, 1 in full daylight: from the sun's elevation at the network (ramp over civil twilight, -6° to +6°). */
export function daylight(hour: number | null | undefined, sky: Sky): number {
  if (hour === null || hour === undefined) return 0.35;
  return Math.max(0, Math.min(1, (sunElevation(skyTime(sky, hour), sky.lat, sky.lon) + 6) / 12));
}
