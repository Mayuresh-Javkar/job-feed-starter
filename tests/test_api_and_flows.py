"""HTTP API (in-process and as a real server) and the page-build flow."""
import json
import os
import subprocess
import sys
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from jobfeed.api import app
from jobfeed.build_web import OUT, build
from jobfeed.feed import load, search

from conftest import ROOT, free_port

client = TestClient(app)
DATA = load()


def get(**params):
    return client.get("/jobs", params=params)


# ============================================================================
# GET /jobs
# ============================================================================

class TestJobsEndpoint:
    def test_issue_example(self):
        r = get(city="Pune", q="analyst")
        assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
        assert r.json() == search(DATA, city="Pune", role_contains="analyst")
        assert r.json(), "the ISSUE example should return something"

    def test_no_params_returns_the_whole_fresher_feed(self):
        r = get()
        assert r.json() == search(DATA) and len(r.json()) == 176
        assert r.headers["X-Total-Count"] == "176"

    @pytest.mark.parametrize("params", [
        {"city": "bangalore"}, {"city": "BENGALURU"}, {"city": "Gurgaon"}, {"city": "Remote"}, {"q": "intern"},
        {"q": "ENGINEER"}, {"city": "Mumbai", "q": "sales"}, {"fresher_only": "false"}, {"fresher_only": "true"},
        {"fresher_only": "0"}, {"fresher_only": "1"}, {"city": ""}, {"q": ""}, {"city": "Atlantis"}, {"q": "पायलट"},
    ])
    def test_matches_search(self, params):
        fresher = params.get("fresher_only", "true") in ("true", "1")
        want = search(DATA, params.get("city"), params.get("q"), fresher)
        r = get(**params)
        assert r.status_code == 200 and r.json() == want
        assert r.headers["X-Total-Count"] == str(len(want))

    def test_items_have_the_original_fields(self):
        item = get(limit=1).json()[0]
        assert set(item) == {"id", "title", "company", "city", "experience", "posted_on", "url"}

    def test_sorted_newest_first(self):
        dates = [j["posted_on"] for j in get(fresher_only="false").json()]
        assert dates == sorted(dates, reverse=True)

    @pytest.mark.parametrize("limit, offset", [(1, 0), (10, 0), (10, 170), (50, 100), (1000, 0), (5, 176), (5, 5000)])
    def test_paging(self, limit, offset):
        full = search(DATA)
        r = get(limit=limit, offset=offset)
        assert r.json() == full[offset:offset + limit]
        assert r.headers["X-Total-Count"] == str(len(full))

    def test_offset_without_limit(self):
        assert get(offset=170).json() == search(DATA)[170:]

    def test_total_respects_filters(self):
        r = get(city="Pune", limit=1)
        assert len(r.json()) == 1 and r.headers["X-Total-Count"] == str(len(search(DATA, city="Pune")))

    @pytest.mark.parametrize("params", [
        {"limit": 0}, {"limit": 1001}, {"limit": -1}, {"limit": "ten"}, {"offset": -1}, {"offset": "x"},
        {"fresher_only": "maybe"}, {"q": "x" * 101}, {"city": "x" * 101},
    ])
    def test_bad_input_is_rejected(self, params):
        r = get(**params)
        assert r.status_code == 422 and "detail" in r.json()

    def test_unknown_params_are_ignored(self):
        assert get(foo="bar").json() == get().json()

    def test_only_get_is_allowed(self):
        assert client.post("/jobs").status_code == 405
        assert client.delete("/jobs").status_code == 405

    def test_unknown_route(self):
        assert client.get("/nope").status_code == 404

    def test_cors_lets_any_site_read_it(self):
        r = client.get("/jobs", params={"limit": 1}, headers={"Origin": "https://example.org"})
        assert r.headers["access-control-allow-origin"] == "*"
        assert "x-total-count" in r.headers["access-control-expose-headers"].lower()
        pre = client.options("/jobs", headers={"Origin": "https://example.org", "Access-Control-Request-Method": "GET"})
        assert pre.status_code == 200

    def test_docs_describe_the_endpoint(self):
        assert client.get("/docs").status_code == 200
        params = {p["name"] for p in client.get("/openapi.json").json()["paths"]["/jobs"]["get"]["parameters"]}
        assert params == {"city", "q", "fresher_only", "limit", "offset"}

    def test_repeated_calls_are_stable(self):
        assert get(city="pune").json() == get(city="pune").json()


# ============================================================================
# Page build (python -m jobfeed.build_web)
# ============================================================================

class TestBuild:
    def test_build_writes_the_fresher_feed(self, tmp_path):
        out = tmp_path / "deep" / "jobs.json"
        count, report = build(out=out)
        feed = json.loads(out.read_text(encoding="utf-8"))
        assert count == len(feed) == 176 == report["kept"]
        assert [{k: v for k, v in j.items() if k != "cities"} for j in feed] == search(DATA)
        assert all(j["cities"] and j["cities"][0] == j["city"] for j in feed)

    def test_build_from_a_custom_file(self, tmp_path):
        src = tmp_path / "in.json"
        src.write_text(json.dumps([{"id": 1, "title": "A", "company": "B", "city": "Mumbai / Pune", "experience": "Fresher",
                                    "posted_on": "2026-11-01", "url": "https://x/1"}, None]), encoding="utf-8")
        count, report = build(src, tmp_path / "out.json")
        feed = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
        assert count == 1 and report["not_a_record"] == 1 and feed[0]["cities"] == ["Mumbai", "Pune"]

    def test_committed_page_data_is_up_to_date(self, tmp_path):
        # CI rebuilds it before deploying, but the copy in the repo should not go stale either.
        build(out=tmp_path / "fresh.json")
        assert json.loads(OUT.read_text(encoding="utf-8")) == json.loads((tmp_path / "fresh.json").read_text(encoding="utf-8"))

    def test_command_line(self, tmp_path):
        out = tmp_path / "j.json"
        r = subprocess.run([sys.executable, "-m", "jobfeed.build_web", str(out)], cwd=ROOT, capture_output=True,
                           text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        assert "Wrote 176 posts" in r.stdout and len(json.loads(out.read_text(encoding="utf-8"))) == 176


# ============================================================================
# Real server: uvicorn in its own process, called over the network
# ============================================================================

@pytest.fixture(scope="module")
def live_api():
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "jobfeed.api:app", "--port", str(port), "--log-level", "warning"],
                            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUTF8": "1"})
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(base + "/openapi.json", timeout=1)
            break
        except httpx.TransportError:
            if proc.poll() is not None:
                pytest.fail("server exited: " + proc.stdout.read().decode(errors="replace"))
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("server did not start in 10 s")
    yield base
    proc.terminate()
    proc.wait(timeout=10)


class TestRealServer:
    def test_issue_example_over_the_network(self, live_api):
        r = httpx.get(live_api + "/jobs", params={"city": "Pune", "q": "analyst"})
        assert r.status_code == 200 and r.json() == search(DATA, city="Pune", role_contains="analyst")

    def test_full_feed_and_pages(self, live_api):
        full = httpx.get(live_api + "/jobs").json()
        assert len(full) == 176
        pages = [httpx.get(live_api + "/jobs", params={"limit": 50, "offset": o}).json() for o in range(0, 176, 50)]
        assert sum(pages, []) == full

    def test_many_requests_at_once(self, live_api):
        import concurrent.futures as cf
        with httpx.Client(base_url=live_api) as http, cf.ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: http.get("/jobs", params={"city": "pune"}).json(), range(40)))
        assert all(r == results[0] for r in results)

    def test_bad_input_over_the_network(self, live_api):
        assert httpx.get(live_api + "/jobs", params={"limit": 0}).status_code == 422
