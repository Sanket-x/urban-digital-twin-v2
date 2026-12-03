# Security notes

## Threat model

The web app is built for **one user or a small team on a trusted network** (a laptop, a lab machine, a
container behind a company proxy). It has **no user accounts and no authentication**: anyone who can reach the
port can read every result and start simulations. Do not expose port 8000 directly to the internet.

For a public link use the **read-only static export** (`python cli.py export-static`), which has no server code at
all. If the interactive app must be reachable from outside, put it behind a reverse proxy that adds
authentication, TLS and request rate limits (for example nginx or Caddy with basic auth or single sign-on).

## What the server protects against

| Risk | Protection | Where |
|---|---|---|
| Path traversal through ids or file names | network and run ids must match `[A-Za-z0-9][A-Za-z0-9_-]{0,79}`; table and figure names may not contain path separators and must end in `.csv` / `.png`; static files are served only from inside `frontend/dist` | `src/api/server.py` (`SAFE_ID`, `net_path`, `run_folder`, `table`, `figure`, `spa`) |
| Invalid or oversized scenarios | every scenario is validated before a simulation starts (demand, durations, incidents, events, policies, signal plan names) and rejected with HTTP 422 | `Scenario.validate` in `src/simulation/scenario.py` |
| Too many simulations at once | at most `UDT_MAX_PARALLEL_JOBS` simulation jobs run at the same time and at most `UDT_MAX_QUEUED_JOBS` are waiting or running; beyond that the API answers 429. Finished jobs are dropped from memory after an hour | `submit_job` in `src/api/server.py` |
| A SUMO crash taking the server down | simulations started from the UI run in a separate process (`cli.py run`) | `_run_subprocess` |
| Leaking internals in errors | unexpected exceptions return a short JSON message with an error id; the traceback is only in the server log | `unexpected_error` handler |
| Cross-site requests | CORS allows only the origins in `UDT_CORS_ORIGINS` (default: the Vite dev server) and only GET/POST | CORS middleware |
| HTML injection through map data | road, place and detector names come from OpenStreetMap and Madrid open data; they are HTML-escaped (`esc()`) before they go into map tooltips, and the app uses no `dangerouslySetInnerHTML` | `frontend/src/lib/util.ts`, `TwinMap.tsx`, `CityHome.tsx`, `RealTraffic.tsx` |
| Clickjacking and MIME sniffing | `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` on every response | `security_headers` middleware |
| Secrets in the repository | the code reads no API keys, tokens or passwords: every data source it uses is open (OpenStreetMap, Madrid open data). `.streamlit/secrets.toml` is git-ignored in case one is added later | `.gitignore` |

## Dependency audit (2026-11-02)

`pip-audit -r requirements.txt`: **no known vulnerabilities** (Pillow pinned to 13.0.0, Streamlit 1.66.1).

`npm audit` in `frontend/` (runtime and development packages): **0 vulnerabilities**. The advisories found
earlier were removed by upgrades, not by exceptions:

| Package | Advisory | Fix |
|---|---|---|
| maplibre-gl 4.7.1 | [GHSA-jrc7-96c5-q579](https://github.com/advisories/GHSA-jrc7-96c5-q579) XSS sanitizer bypass (critical) | maplibre-gl 6.16.0 with react-map-gl 8.1.3; MapLibre 6 starts its web worker from a separate module, which is now bundled as an asset and set with `setWorkerUrl` (`TwinMap.tsx`) |
| react-router 6.30.6 | [GHSA-wrjc-x8rr-h8h6](https://github.com/advisories/GHSA-wrjc-x8rr-h8h6), [GHSA-337j-9hxr-rhxg](https://github.com/advisories/GHSA-337j-9hxr-rhxg) (moderate) | react-router-dom 7.18.5 |
| fflate 0.7.4 (via @deck.gl/geo-layers → @loaders.gl) | [GHSA-px8p-9vwx-vf98](https://github.com/advisories/GHSA-px8p-9vwx-vf98) (moderate) | `overrides` pins the patched 0.7.5 (same minor version) |
| vite 5.4.19, esbuild 0.21, postcss 8.4, postcss-selector-parser 6.1.4 (build tools) | several dev-server and parser advisories | vite 6.4.5, postcss 8.5.30, override postcss-selector-parser 6.1.5 |
| vitest / tinypool (test runner) | path traversal and prototype-pollution advisories | vitest 4.1.12 |

React Router 7, MapLibre 6 and Vitest 4 declare Node.js 20 or newer (CI and the Docker image use Node 20). The
build and the tests also run on Node 18, but Node 18 is out of support: use Node 20 or 22 LTS.

Re-run both audits before every release:

```bash
python -m pip_audit -r requirements.txt
cd frontend && npm audit
```

## Reporting a problem

Open an issue in the project repository or contact the project team directly; please do not post exploit details
publicly before they are fixed.
