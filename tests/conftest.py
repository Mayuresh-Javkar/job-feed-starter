"""Shared fixtures: a static file server for the web page, and a real browser (Edge/Chrome) via Playwright."""
import functools
import http.server
import shutil
import socket
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def serve_page(tmp_path):
    """serve_page(jobs_json_text or None) -> URL of web/index.html served next to that jobs.json."""
    servers = []

    def start(jobs_json):
        site = tmp_path / f"site{len(servers)}"
        site.mkdir()
        shutil.copy(WEB / "index.html", site / "index.html")
        if jobs_json is not None:
            (site / "jobs.json").write_text(jobs_json, encoding="utf-8")
        handler = functools.partial(_QuietHandler, directory=str(site))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", free_port()), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}/"

    yield start
    for s in servers:
        s.shutdown()


@pytest.fixture(scope="session")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api", reason="pip install -r requirements-dev.txt")
    with sync_api.sync_playwright() as p:
        last_error = None
        for kw in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
            try:
                b = p.chromium.launch(**kw)
                break
            except Exception as e:  # browser not installed on this machine
                last_error = e
        else:
            pytest.skip(f"no browser for Playwright: {last_error}")
        yield b
        b.close()


@pytest.fixture
def phone(browser):
    """A fresh mobile-sized page (iPhone-like width) that records page errors."""
    context = browser.new_context(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
    page = context.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("dialog", lambda d: (page.errors.append("dialog opened: " + d.message), d.dismiss()))
    yield page
    context.close()
