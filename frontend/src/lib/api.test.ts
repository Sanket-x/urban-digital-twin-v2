import { afterEach, describe, expect, it, vi } from "vitest";
import { api, apiUrl, setNetworkId } from "./api";

function mockFetch() {
  const fetch = vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify({ job_id: "j1" }), { status: 200 }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
  setNetworkId("greater_noida");
});

describe("POST requests carry the selected city", () => {
  // the server falls back to the demo city when network_id is missing, so a Madrid study must say so
  it("adds network_id of the city chosen in the header", async () => {
    const fetch = mockFetch();
    setNetworkId("madrid_core");
    await api.detourStudy({ edge: "4297189", level: "peak" });
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/api/analysis/detour-study");
    expect(JSON.parse(String(init?.body))).toEqual({ network_id: "madrid_core", edge: "4297189", level: "peak" });
  });

  it("keeps an explicit network_id", async () => {
    const fetch = mockFetch();
    setNetworkId("madrid_core");
    await api.workzone({ network_id: "greater_noida", edges: ["a"] });
    expect(JSON.parse(String(fetch.mock.calls[0][1]?.body)).network_id).toBe("greater_noida");
  });

  it("reports the server's error detail", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "unknown edge" }), { status: 422 })));
    await expect(api.controlIncident({ edge: "nope" })).rejects.toThrow("unknown edge");
  });
});

describe("apiUrl", () => {
  it("leaves URLs unchanged outside the static demo", () => {
    expect(apiUrl("/api/runs?network_id=madrid_core&limit=50")).toBe("/api/runs?network_id=madrid_core&limit=50");
  });
});
