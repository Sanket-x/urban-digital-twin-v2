"""Browser tests of the built web app (frontend/dist) with Playwright: every page of every city opens without a
JavaScript error, an error screen or a failed map worker. The app is served by uvicorn on a free local port.

Needs ``pip install -r requirements-dev.txt`` (Playwright) and a browser: Playwright's own Chromium (``python -m playwright install
chromium``) or an installed Microsoft Edge / Google Chrome (set UDT_BROWSER_CHANNEL to force one).
Opt-in (about 3 minutes): UDT_BROWSER_TESTS=1 python -m pytest tests/test_browser.py. Skipped when the frontend
is not built or no browser is available."""
import os
import socket
import threading
import time

import pytest

from tests.conftest import ROOT

pw = pytest.importorskip("playwright.sync_api")
pytest.importorskip("fastapi")
DIST = ROOT / "frontend" / "dist" / "index.html"
pytestmark = [
    pytest.mark.skipif(os.environ.get("UDT_BROWSER_TESTS") != "1", reason="browser tests are opt-in: set UDT_BROWSER_TESTS=1"),
    pytest.mark.skipif(not DIST.exists(), reason="frontend not built (cd frontend && npm run build)"),
]

ROUTES = ["/", "/real", "/live", "/day", "/lab", "/compare", "/control", "/detour", "/workzone", "/commute",
          "/ai", "/experiments", "/platform", "/demo"]
# map tiles come from openstreetmap.org; an offline test machine must not fail on them
EXTERNAL = ("tile.openstreetmap.org", "basemaps.cartocdn.com")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def base_url():
    import httpx
    import uvicorn

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config("src.api.server:app", host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{url}/api/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    else:
        pytest.fail("test server did not start")
    yield url
    server.should_exit = True
    t.join(timeout=10)


@pytest.fixture(scope="module")
def browser():
    channels = [os.environ["UDT_BROWSER_CHANNEL"]] if os.environ.get("UDT_BROWSER_CHANNEL") else [None, "msedge", "chrome"]
    with pw.sync_playwright() as p:
        last = None
        for ch in channels:
            try:
                b = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                break
            except pw.Error as e:
                last = e
        else:
            pytest.skip(f"no browser for Playwright ({str(last).splitlines()[0]})")
        yield b
        b.close()


@pytest.fixture(scope="module")
def cities(base_url):
    import httpx

    return [c for c in httpx.get(f"{base_url}/api/cities").json()["cities"]]


def _open(browser, base_url, city_id, path, width=1280):
    """Open a page for a city; return (page, problems) where problems lists JS errors and failed requests."""
    ctx = browser.new_context(viewport={"width": width, "height": 800})
    ctx.add_init_script(f"localStorage.setItem('udt-city', '{city_id}')")
    page = ctx.new_page()
    problems: list[str] = []
    page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
    page.on("console", lambda m: m.type == "error" and not any(h in m.text for h in EXTERNAL)
            and "Failed to load resource" not in m.text and problems.append(f"console: {m.text}"))
    page.on("requestfailed", lambda r: not any(h in r.url for h in EXTERNAL) and r.failure != "net::ERR_ABORTED"
            and problems.append(f"request failed: {r.url} {r.failure}"))
    page.on("response", lambda r: r.status >= 500 and problems.append(f"HTTP {r.status}: {r.url}"))
    page.goto(base_url + path, wait_until="load")
    page.wait_for_selector("main", timeout=15_000)
    page.wait_for_timeout(2500)          # lazy page chunks, data queries and the first map frames
    return page, problems


def test_every_page_of_every_city_opens(browser, base_url, cities):
    assert cities, "no cities listed"
    for c in cities:
        for path in ROUTES:
            page, problems = _open(browser, base_url, c["id"], path)
            try:
                page.wait_for_function("document.querySelector('main').innerText.trim().length > 40", timeout=20_000)
            except pw.TimeoutError:
                pytest.fail(f"{c['id']} {path}: still empty after 20 s: {page.inner_text('main')[:200]!r}")
            text = page.inner_text("main")
            assert "This page could not be shown" not in text, f"{c['id']} {path}: error screen\n{text[:300]}"
            assert not problems, f"{c['id']} {path}:\n" + "\n".join(problems)
            page.wait_for_function("label => document.title.includes(label)", arg=c["label"], timeout=10_000)
            page.context.close()


def test_map_draws_and_its_worker_loads(browser, base_url, cities):
    city = next((c for c in cities if c.get("simulation_ready")), None)
    if city is None:
        pytest.skip("no simulation-ready city")
    page, problems = _open(browser, base_url, city["id"], "/live")
    page.wait_for_timeout(2000)
    assert page.locator("canvas").count() >= 1
    workers = page.evaluate("performance.getEntriesByType('resource').filter(r => r.name.includes('maplibre-gl-worker'))"
                            ".map(r => r.responseStatus)")
    assert workers and all(s == 200 for s in workers), workers
    assert not problems, "\n".join(problems)
    page.context.close()


def test_report_page(browser, base_url, cities):
    import httpx

    for c in cities:
        runs = httpx.get(f"{base_url}/api/runs", params={"network_id": c["id"], "limit": 1}).json()["runs"]
        if not runs:
            continue
        page, problems = _open(browser, base_url, c["id"], f"/report/{runs[0]['run_id']}")
        assert "This page could not be shown" not in page.inner_text("main")
        assert not problems, f"{c['id']} report:\n" + "\n".join(problems)
        page.context.close()


def test_unknown_stored_city_falls_back(browser, base_url, cities):
    page, problems = _open(browser, base_url, "no_such_city", "/")
    assert page.evaluate("localStorage.getItem('udt-city')") == cities[0]["id"]
    assert not problems, "\n".join(problems)
    page.context.close()


def test_narrow_screen_has_no_horizontal_scroll(browser, base_url, cities):
    for c in cities:
        for path in ("/", "/live", "/workzone", "/platform"):
            page, _ = _open(browser, base_url, c["id"], path, width=375)
            over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            assert over <= 1, f"{c['id']} {path}: page is {over}px wider than a 375px screen"
            page.context.close()
