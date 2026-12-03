import { describe, expect, it } from "vitest";
import { daylight, skyTime, sunElevation, type Sky } from "./sky";

// city centres and simulated days as in config/networks.yaml
const MADRID: Sky = { date: "2026-09-30", utcOffsetH: 2, lat: 40.45, lon: -3.67 };
const NOIDA: Sky = { date: "2026-10-14", utcOffsetH: 5.5, lat: 28.47, lon: 77.5 };

describe("skyTime", () => {
  it("converts a local clock hour to UTC", () => {
    expect(new Date(skyTime(MADRID, 19.5)).toISOString()).toBe("2026-09-30T17:30:00.000Z");
    expect(new Date(skyTime(NOIDA, 6)).toISOString()).toBe("2026-10-14T00:30:00.000Z");
  });
});

describe("sunElevation", () => {
  // the noon elevation is 90° - latitude + declination; the declination is about -2.9° a week after the
  // September equinox and about -8.4° in mid-October (the USNO formula is accurate to about 1°)
  it("matches the noon elevation in Madrid", () => {
    const noon = Math.max(...Array.from({ length: 121 }, (_, i) => sunElevation(Date.parse("2026-09-30T11:00:00Z") + i * 60_000, MADRID.lat, MADRID.lon)));
    expect(noon).toBeGreaterThan(90 - 40.45 - 2.9 - 1.5);
    expect(noon).toBeLessThan(90 - 40.45 - 2.9 + 1.5);
  });

  it("matches the noon elevation in Greater Noida", () => {
    const noon = Math.max(...Array.from({ length: 121 }, (_, i) => sunElevation(Date.parse("2026-10-14T05:30:00Z") + i * 60_000, NOIDA.lat, NOIDA.lon)));
    expect(noon).toBeGreaterThan(90 - 28.47 - 8.4 - 1.5);
    expect(noon).toBeLessThan(90 - 28.47 - 8.4 + 1.5);
  });
});

describe("daylight", () => {
  it("is light on a Madrid evening and dark at night", () => {
    expect(daylight(13, MADRID)).toBe(1);
    expect(daylight(19.5, MADRID)).toBeGreaterThan(0.8); // the sun sets after 20:00 local time in late September
    expect(daylight(22.5, MADRID)).toBe(0);
    expect(daylight(3, MADRID)).toBe(0);
  });

  it("follows the city: 19:30 is already dark in Greater Noida", () => {
    expect(daylight(19.5, NOIDA)).toBe(0);
    expect(daylight(12, NOIDA)).toBe(1);
  });

  it("uses a dim default when the clock is unknown", () => {
    expect(daylight(null, MADRID)).toBe(0.35);
  });
});
