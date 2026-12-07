"""Property tests: thousands of messy random posts (fixed seed, so failures repeat).

Each test checks a rule that must hold for ANY data, or compares the fast index with a
deliberately simple reference implementation written separately here.
"""
import json
import random
from datetime import date

import pytest

from jobfeed.feed import (JobIndex, canonical_url, dedupe, fresher_feed, is_fresher, min_years, normalize_city,
                          parse_cities, parse_date, safe_url, search)

SEEDS = [1, 2, 3, 4, 5]
CITIES = ["Pune", "PUNE", " pune ", "Poona", "bangalore", "Bengaluru", "Bangalore Urban", "Gurgaon", "gurugram", "Delhi",
          "New Delhi", "Navi Mumbai", "navi-mumbai", "Mumbai", "Remote", "WFH", "Mumbai / Pune", "HSR Layout, Bengaluru",
          "Shillong", "", None, 42]
TITLES = ["Data Analyst", "DATA ANALYST", "data  analyst", "Backend Engineer", "Marketing Intern", "Sales Executive", "", None]
COMPANIES = ["Acme Labs", "ACME LABS", "Pixel Foods", "Kite Finance", "", None]
EXPERIENCE = ["Fresher", "Freshers welcome", "Internship", "0-1 years", "0-2 yrs", "1-3 years", "0 to 1 year", "2+ years",
              "3-5 years", "5+ years", "6 months", "Up to 2 years", "Not for freshers, 3+ years", "Any", "", None, 0, 3]
GARBAGE = [None, "text", 7, [], ["x"], {"nested": 1}, True]


def messy_date(rng):
    d = date(2026, rng.randint(1, 12), rng.randint(1, 28))
    return rng.choice([d.isoformat(), d.strftime("%d/%m/%Y"), d.strftime("%b %d, %Y"), f"{d.isoformat()}T09:30:00+05:30",
                       "soon", "", None])


def messy_url(rng, n):
    base = f"https://jobs.example.com/{n}"
    return rng.choice([base, base + "?utm_source=feed", base + "/", base.replace("https", "http"),
                       base.replace("jobs.", "www.jobs."), "javascript:alert(1)", "", None])


def make_jobs(seed, n=600):
    rng = random.Random(seed)
    jobs = []
    for i in range(n):
        if rng.random() < 0.03:
            jobs.append(rng.choice(GARBAGE))
            continue
        j = {"id": f"J{i}", "title": rng.choice(TITLES), "company": rng.choice(COMPANIES), "city": rng.choice(CITIES),
             "experience": rng.choice(EXPERIENCE), "posted_on": messy_date(rng), "url": messy_url(rng, rng.randint(0, n // 3))}
        for key in list(j):
            if key != "id" and rng.random() < 0.02:
                del j[key]                       # sometimes a field is missing entirely
        jobs.append(j)
    return jobs


# --- a deliberately simple reference, written without looking at the index code ---

def _s(v):
    return " ".join(v.split()) if isinstance(v, str) else (str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else "")


def reference_search(jobs, city=None, role=None, fresher_only=True):
    posts = [j for j in jobs if isinstance(j, dict)]
    if fresher_only:
        posts = [j for j in posts if is_fresher(j)]
    kept, keys, links = [], set(), set()
    for j in posts:
        c, t = _s(j.get("company")).lower(), _s(j.get("title")).lower()
        key = (c, t, normalize_city(j.get("city")).lower()) if (c or t) else None
        link = canonical_url(j.get("url"))
        if (key and key in keys) or (link and link in links):
            continue
        keys.add(key) if key else None
        links.add(link) if link else None
        kept.append(j)
    if city and _s(city):
        want = normalize_city(city).lower()
        kept = [j for j in kept if want in [c.lower() for c in parse_cities(j.get("city"))]]
    if role and _s(role):
        kept = [j for j in kept if _s(role).lower() in _s(j.get("title")).lower()]
    order = sorted(range(len(kept)), key=lambda i: (-(parse_date(kept[i].get("posted_on")) or date.min).toordinal(), i))
    return [kept[i].get("id") for i in order]


QUERIES = [{}, {"city": "Pune"}, {"city": "bangalore"}, {"city": "Remote"}, {"city": "Mumbai"}, {"city": "Shillong"},
           {"city": "Chennai"}, {"role": "analyst"}, {"role": "INTERN"}, {"city": "pune", "role": "data"},
           {"fresher_only": False}, {"fresher_only": False, "city": "Gurugram"}, {"city": "  ", "role": ""}]


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("q", QUERIES, ids=lambda q: json.dumps(q))
def test_search_matches_reference(seed, q):
    jobs = make_jobs(seed)
    got = [j.get("id") for j in search(jobs, q.get("city"), q.get("role"), q.get("fresher_only", True))]
    assert got == reference_search(jobs, q.get("city"), q.get("role"), q.get("fresher_only", True))


@pytest.mark.parametrize("seed", SEEDS)
def test_feed_invariants(seed):
    jobs = make_jobs(seed)
    out = search(jobs)
    ids = [j.get("id") for j in out]
    assert len(ids) == len(set(ids))                                           # nothing twice
    assert set(ids) <= {j.get("id") for j in jobs if isinstance(j, dict)}          # nothing invented
    assert all(is_fresher(j) for j in out)                                     # only freshers
    dates = [parse_date(j.get("posted_on")) or date.min for j in out]
    assert dates == sorted(dates, reverse=True)                                # newest first
    assert all(normalize_city(j["city"]) == j["city"] for j in out)            # cities already clean
    assert all(j.get("url", "") == "" or safe_url(j["url"]) for j in out)     # no unsafe links left
    links = [canonical_url(j.get("url")) for j in out if canonical_url(j.get("url"))]
    assert len(links) == len(set(links))                                       # no link twice


@pytest.mark.parametrize("seed", SEEDS)
def test_filters_only_narrow(seed):
    jobs = make_jobs(seed)
    every = {j.get("id") for j in search(jobs, fresher_only=False)}
    fresher = {j.get("id") for j in search(jobs)}
    pune = {j.get("id") for j in search(jobs, city="Pune")}
    pune_analyst = {j.get("id") for j in search(jobs, city="Pune", role_contains="analyst")}
    assert pune_analyst <= pune <= fresher
    assert len(fresher) <= len(every)


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("page", [1, 7, 50, 1000])
def test_pages_join_back_into_the_full_list(seed, page):
    index = JobIndex(make_jobs(seed))
    full, total = index.query()
    joined, offset = [], 0
    while True:
        items, t = index.query(limit=page, offset=offset)
        assert t == total
        if not items:
            break
        joined += items
        offset += page
    assert joined == full and len(full) == total


@pytest.mark.parametrize("seed", SEEDS)
def test_dedupe_is_idempotent_and_fresher_feed_agrees(seed):
    jobs = make_jobs(seed)
    once = dedupe(jobs)
    assert dedupe(once) == once
    assert {j.get("id") for j in fresher_feed(jobs)} == {j.get("id") for j in search(jobs)}


@pytest.mark.parametrize("seed", SEEDS)
def test_input_is_never_changed(seed):
    jobs = make_jobs(seed)
    before = json.dumps(jobs, sort_keys=True, default=str)
    search(jobs)
    search(jobs, city="Pune", fresher_only=False)
    fresher_feed(jobs)
    dedupe(jobs)
    assert json.dumps(jobs, sort_keys=True, default=str) == before


def random_text(rng, n):
    alphabet = "abcdefgh ijk-/,()&+|;.0123456789 YEARSmonthsyrsFresher intern up to max ñ€३\t\n"
    return "".join(rng.choice(alphabet) for _ in range(n))


@pytest.mark.parametrize("seed", range(10))
def test_text_parsers_never_crash(seed):
    rng = random.Random(seed)
    for _ in range(300):
        s = random_text(rng, rng.randint(0, 40))
        y = min_years(s)
        assert y is None or (isinstance(y, int) and y >= 0)
        assert normalize_city(normalize_city(s)) == normalize_city(s)       # cleaning twice changes nothing
        assert isinstance(parse_cities(s), tuple)
        d = parse_date(s)
        assert d is None or isinstance(d, date)
        u = safe_url(s)
        assert u == "" or u.lower().startswith(("http://", "https://"))
        assert isinstance(canonical_url(s), str)


@pytest.mark.parametrize("raw", sorted({c for c in CITIES if isinstance(c, str)}))
def test_city_cleaning_is_idempotent(raw):
    once = normalize_city(raw)
    assert normalize_city(once) == once
