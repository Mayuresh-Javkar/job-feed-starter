import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from jobfeed.api import app
from jobfeed.feed import (JobIndex, canonical_url, dedupe, load, min_years, normalize_city,
                          parse_cities, parse_date, safe_url, search)


def job(id, title="Data Analyst", company="Acme Labs", city="Pune", exp="Fresher", posted="2026-11-01", url=None):
    return {"id": id, "title": title, "company": company, "city": city, "experience": exp,
            "posted_on": posted, "url": url or f"https://x/{id}"}


# --- cities -----------------------------------------------------------------

@pytest.mark.parametrize("raw, want", [
    ("Navi-Mumbai", "Mumbai"), ("Bombay", "Mumbai"), ("Calcutta", "Kolkata"), ("trivandrum", "Thiruvananthapuram"),
    ("Bangalore Urban", "Bengaluru"), ("WFH", "Remote"), ("Work from home", "Remote"),
    ("HSR Layout, Bengaluru", "Bengaluru"), ("king's cross", "King's Cross"), ("HSR layout", "HSR Layout"),
    ("chennai", "Chennai"), ("Some New Town", "Some New Town"), (123, "123"), (["Pune"], ""), (True, ""),
])
def test_normalize_city_variants(raw, want):
    assert normalize_city(raw) == want


def test_multi_city_posts():
    assert parse_cities("Mumbai / Pune") == ("Mumbai", "Pune")
    assert parse_cities("bengaluru (remote)") == ("Bengaluru", "Remote")
    jobs = [job(1, city="Mumbai / Pune"), job(2, company="B", city="Pune")]
    assert [j["id"] for j in search(jobs, city="Mumbai")] == [1]
    assert {j["id"] for j in search(jobs, city="pune")} == {1, 2}
    assert search(jobs, city="Mumbai")[0]["city"] == "Mumbai"   # output keeps one primary city


# --- experience -------------------------------------------------------------

@pytest.mark.parametrize("raw, want", [
    ("6 months", 0), ("6-12 months", 0), ("18 months", 1), ("24 months", 2),
    ("2021 graduates", None), ("Batch 2025", None), ("Not specified", None),
    ("1 year 6 months", 1), ("Graduate trainee", 0), ("0", 0), (0, 0), (True, None),
])
def test_min_years_more(raw, want):
    assert min_years(raw) == want


# --- dates ------------------------------------------------------------------

@pytest.mark.parametrize("raw, want", [
    ("2026-11-30", date(2026, 11, 30)), ("2026-12-01T10:00:00+05:30", date(2026, 12, 1)),
    ("30/12/2026", date(2026, 12, 30)), ("05-12-2026", date(2026, 12, 5)), ("Dec 5, 2026", date(2026, 12, 5)),
    ("5 December 2026", date(2026, 12, 5)), ("yesterday", None), (None, None),
])
def test_parse_date(raw, want):
    assert parse_date(raw) == want


def test_sort_uses_real_dates_and_unknown_dates_go_last():
    jobs = [job("A", company="a", posted="2026-11-30"), job("B", company="b", posted="30/12/2026"),
            job("C", company="c", posted="Dec 5, 2026"), job("D", company="d", posted="2026-12-01T10:00:00+05:30"),
            job("E", company="e", posted="soon")]
    feed = search(jobs)
    assert [j["id"] for j in feed] == ["B", "C", "D", "A", "E"]
    assert feed[0]["posted_on"] == "2026-12-30"   # rewritten as ISO for the page
    assert feed[-1]["posted_on"] == "soon"        # unreadable dates are left as they were


# --- links ------------------------------------------------------------------

def test_links():
    assert safe_url("javascript:alert(1)") == "" and safe_url("data:text/html,x") == ""
    assert safe_url(" https://x/1 ") == "https://x/1"
    assert canonical_url("http://www.Jobs.example.com/1/?utm_source=a&b=2#top") == "https://jobs.example.com/1?b=2"
    assert canonical_url("https://jobs.example.com/1") == canonical_url("http://www.jobs.example.com/1/")
    assert search([job(1, url="javascript:alert(1)")])[0]["url"] == ""


# --- records ----------------------------------------------------------------

def test_bad_records_are_skipped_and_counted():
    index = JobIndex([None, "text", 5, job(1), job(2, exp="Any"), job(3, exp="5+ years"), job(4, title="DATA ANALYST")])
    items, total = index.query()
    assert [j["id"] for j in items] == [1] and total == 1
    r = index.reports[True]
    assert (r["not_a_record"], r["unknown_experience"], r["not_fresher"], r["duplicates"]) == (3, 1, 1, 1)


def test_untitled_posts_are_not_merged_by_city_alone():
    assert len(dedupe([{"city": "Pune"}, {"city": "pune", "title": ""}])) == 2
    assert len(dedupe([{"city": "Pune", "url": "https://x/1"}, {"url": "https://x/1?utm_source=a"}])) == 1


def test_load_accepts_wrapped_list_and_rejects_other_shapes(tmp_path):
    p = tmp_path / "j.json"
    p.write_text(json.dumps({"jobs": [job(1)]}), encoding="utf-8")
    assert len(load(p)) == 1
    p.write_text(json.dumps({"x": 1}), encoding="utf-8")
    with pytest.raises(ValueError):
        load(p)


# --- index and paging ---------------------------------------------------------

def test_index_paging_and_isolation():
    jobs = [job(i, company=f"c{i}", posted=f"2026-11-{i:02d}") for i in range(1, 21)]
    index = JobIndex(jobs)
    page, total = index.query(limit=5, offset=5)
    assert total == 20 and [j["id"] for j in page] == [15, 14, 13, 12, 11]
    page[0]["title"] = "changed"                       # callers get copies: the index is not touched
    assert index.query(limit=1, offset=5)[0][0]["title"] == "Data Analyst"
    assert index.query(city="Nowhere") == ([], 0)


def test_index_matches_search_on_real_data():
    data = load()
    index = JobIndex(data)
    for kwargs in ({}, {"city": "Bangalore"}, {"role_contains": "intern"}, {"city": "pune", "role_contains": "analyst"},
                   {"fresher_only": False}):
        assert index.query(**kwargs)[0] == search(data, **kwargs)


def test_http_returns_everything_without_limit():
    client = TestClient(app)
    full = search(load())
    r = client.get("/jobs")
    assert r.status_code == 200 and r.json() == full and len(full) > 100
    assert r.headers["X-Total-Count"] == str(len(full))
    assert client.get("/jobs", params={"offset": 170}).json() == full[170:]   # offset alone: the rest


def test_http_paging():
    client = TestClient(app)
    full = search(load())
    assert client.get("/jobs", params={"limit": 10, "offset": 10}).json() == full[10:20]
    r = client.get("/jobs", params={"limit": 10, "offset": 10})
    assert r.status_code == 200 and len(r.json()) == 10
    assert r.headers["X-Total-Count"] == str(len(search(load())))
    assert client.get("/jobs", params={"limit": 0}).status_code == 422
    assert client.get("/jobs", params={"limit": 5000}).status_code == 422
