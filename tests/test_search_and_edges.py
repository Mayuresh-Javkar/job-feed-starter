from fastapi.testclient import TestClient

from jobfeed.api import app
from jobfeed.feed import dedupe, fresher_feed, is_fresher, load, min_years, normalize_city, search


def job(id, title="Data Analyst", company="Acme Labs", city="Pune", exp="Fresher", posted="2026-11-01", url=None):
    return {"id": id, "title": title, "company": company, "city": city, "experience": exp,
            "posted_on": posted, "url": url or f"https://x/{id}"}


# --- edge cases -------------------------------------------------------------

def test_city_cleaning_edges():
    assert normalize_city("  navi   MUMBAI ") == "Mumbai"
    assert normalize_city("DELHI") == "New Delhi"
    assert normalize_city(None) == ""


def test_min_years_edges():
    assert min_years("Freshers welcome") == 0
    assert min_years("0 to 1 year") == 0
    assert min_years("Up to 2 years") == 0
    assert min_years("1.5-3 years") == 1
    assert min_years("International sales, 3 years") == 3   # 'intern' must be a whole word
    assert min_years("") is None and min_years(None) is None
    assert min_years("Experienced") is None


def test_is_fresher_tolerates_missing_experience():
    assert not is_fresher({"title": "x"})


def test_dedupe_uses_city_aliases_and_same_link():
    assert len(dedupe([job(1, city="bangalore"), job(2, city="Bengaluru")])) == 1
    assert len(dedupe([job(1, url="https://x/9"), job(2, title="Other", url="https://x/9?utm_medium=a")])) == 1


def test_senior_duplicate_does_not_hide_fresher_post():
    feed = fresher_feed([job(1, exp="2+ years"), job(2, exp="Fresher")])
    assert [j["id"] for j in feed] == [2]


# --- search -----------------------------------------------------------------

def test_search_filters_and_sorts_newest_first():
    jobs = [job(1, posted="2026-11-01"), job(2, title="Sales Executive", posted="2026-11-05"),
            job(3, company="B", city="PUNE", posted="2026-11-03"), job(4, company="C", city="Mumbai"),
            job(5, company="D", exp="5+ years")]
    assert [j["id"] for j in search(jobs, city="pune", role_contains="ANALYST")] == [3, 1]
    assert [j["id"] for j in search(jobs)] == [2, 3, 1, 4]
    assert 5 in [j["id"] for j in search(jobs, fresher_only=False)]
    assert search(jobs, city="Navi Mumbai")[0]["city"] == "Mumbai"


def test_real_data_feed_is_clean():
    feed = search(load())
    assert feed and all(is_fresher(j) for j in feed)
    assert len({(j["company"].lower(), j["title"].lower(), j["city"]) for j in feed}) == len(feed)
    assert [j["posted_on"] for j in feed] == sorted((j["posted_on"] for j in feed), reverse=True)
    assert {j["city"] for j in feed} <= {"Bengaluru", "Gurugram", "New Delhi", "Mumbai", "Pune", "Hyderabad", "Remote"}


# --- HTTP -------------------------------------------------------------------

def test_http_endpoint():
    client = TestClient(app)
    r = client.get("/jobs", params={"city": "Pune", "q": "analyst"})
    assert r.status_code == 200
    body = r.json()
    assert body and all(j["city"] == "Pune" and "analyst" in j["title"].lower() for j in body)
    assert body == search(load(), city="Pune", role_contains="analyst")
