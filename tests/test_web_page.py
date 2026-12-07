"""The mobile page (web/index.html) in a real browser at phone size, via Playwright.

Skipped when no browser is available. Locally it uses Edge; on GitHub's runner, Chrome.
"""
import json

import pytest

from conftest import WEB

pytestmark = pytest.mark.browser

CITIES = ["Pune", "Mumbai", "Bengaluru", "Hyderabad", "Remote"]


def post(i, **kw):
    p = {"id": f"J{i:03d}", "title": ["Data Analyst", "Backend Engineer", "Marketing Intern"][i % 3],
         "company": f"Company {i}", "city": CITIES[i % 5], "cities": [CITIES[i % 5]], "experience": "Fresher",
         "posted_on": f"2026-11-{28 - i % 28:02d}", "url": f"https://jobs.example.com/{i}"}
    p.update(kw)
    return p


SPECIAL = [
    post(900, title='<img src=x onerror="alert(1)">Hacker', url="javascript:alert(1)", company="<b>Bold</b>"),
    post(901, title=None, company=None, experience=None, url=None, posted_on="soon"),
    post(902, title="Ops Analyst", city="Mumbai", cities=["Mumbai", "Pune"]),
    post(903, title="Remote Data Analyst", url="data:text/html,<script>alert(1)</script>"),
]
FIXTURE = SPECIAL + [post(i) for i in range(116)]           # 120 posts: three "pages" of 50


def open_page(page, url):
    page.goto(url)
    page.wait_for_function("document.getElementById('count').textContent !== 'Loading…'")
    return page


def count_text(page):
    return page.locator("#count").inner_text()


def cards(page):
    return page.locator("#list li:not(.empty)")


def set_search(page, text):
    page.fill("#q", text)
    page.wait_for_timeout(300)           # the box waits 120 ms after typing before filtering


@pytest.fixture
def fixture_page(phone, serve_page):
    return open_page(phone, serve_page(json.dumps(FIXTURE)))


class TestListing:
    def test_counts_and_first_page(self, fixture_page):
        assert count_text(fixture_page) == "120 of 120 jobs"
        assert cards(fixture_page).count() == 50
        assert fixture_page.locator("#more").inner_text() == "Show more (70 left)"

    def test_show_more_until_the_end(self, fixture_page):
        fixture_page.click("#more")
        assert cards(fixture_page).count() == 100
        fixture_page.click("#more")
        assert cards(fixture_page).count() == 120
        assert fixture_page.locator("#more").is_hidden()

    def test_keeps_the_order_of_the_data(self, fixture_page):
        titles = fixture_page.locator("#list .title").all_inner_texts()[:3]
        assert titles == ['<img src=x onerror="alert(1)">Hacker', "Untitled role", "Ops Analyst"]

    def test_card_shows_company_city_date_and_experience(self, fixture_page):
        first_normal = fixture_page.locator("#list li").nth(4)
        assert first_normal.locator(".meta").inner_text() == "Company 0 · Pune · 28 Nov"
        assert first_normal.locator(".tag").inner_text() == "Fresher"

    def test_no_script_errors(self, fixture_page):
        fixture_page.click("#more")
        set_search(fixture_page, "analyst")
        fixture_page.select_option("#city", "Pune")
        assert fixture_page.errors == []


class TestFilters:
    def test_city_list(self, fixture_page):
        options = fixture_page.locator("#city option").all_inner_texts()
        assert options == ["All cities"] + sorted(CITIES)

    @pytest.mark.parametrize("city", CITIES)
    def test_city_filter(self, fixture_page, city):
        fixture_page.select_option("#city", city)
        want = [p for p in FIXTURE if city in p["cities"]]
        assert count_text(fixture_page) == f"{len(want)} of 120 jobs"
        metas = fixture_page.locator("#list .meta").all_inner_texts()
        assert metas and all(city in m for m in metas)

    def test_post_listed_in_two_cities_shows_in_both(self, fixture_page):
        for city in ("Mumbai", "Pune"):
            fixture_page.select_option("#city", city)
            assert "Ops Analyst" in fixture_page.locator("#list .title").all_inner_texts()

    @pytest.mark.parametrize("q", ["analyst", "ANALYST", "  Analyst  ", "data an"])
    def test_search_is_case_free_and_trimmed(self, fixture_page, q):
        set_search(fixture_page, q)
        titles = fixture_page.locator("#list .title").all_inner_texts()
        assert titles and all(q.strip().lower() in t.lower() for t in titles)

    def test_search_matches_title_not_company(self, fixture_page):
        set_search(fixture_page, "Company 1")
        assert count_text(fixture_page) == "0 of 120 jobs"

    def test_city_and_search_together(self, fixture_page):
        fixture_page.select_option("#city", "Pune")
        set_search(fixture_page, "analyst")
        want = [p for p in FIXTURE if "Pune" in p["cities"] and p["title"] and "analyst" in p["title"].lower()]
        assert count_text(fixture_page) == f"{len(want)} of 120 jobs"

    def test_no_results_message_and_reset(self, fixture_page):
        set_search(fixture_page, "astronaut")
        assert fixture_page.locator("#list .empty").inner_text() == "No jobs match. Try another city or word."
        assert fixture_page.locator("#more").is_hidden()
        set_search(fixture_page, "")
        assert count_text(fixture_page) == "120 of 120 jobs" and cards(fixture_page).count() == 50

    def test_changing_a_filter_starts_from_the_first_page(self, fixture_page):
        fixture_page.click("#more")
        fixture_page.select_option("#city", "")
        set_search(fixture_page, "a")
        assert cards(fixture_page).count() <= 50


class TestSafety:
    def test_html_in_data_is_shown_as_text(self, fixture_page):
        hacker = fixture_page.locator("#list li").first
        assert hacker.locator(".title").inner_text().startswith("<img")
        assert "<b>Bold</b>" in hacker.locator(".meta").inner_text()
        assert fixture_page.locator("#list img, #list b").count() == 0
        assert fixture_page.errors == []                      # no alert() ran

    @pytest.mark.parametrize("title", ['<img src=x onerror="alert(1)">Hacker', "Remote Data Analyst"])
    def test_unsafe_links_are_not_clickable(self, fixture_page, title):
        card = fixture_page.locator("#list li", has_text=title).first
        assert card.locator("a").count() == 0 and card.locator(".card").count() == 1

    def test_real_links_open_safely_in_a_new_tab(self, fixture_page):
        link = fixture_page.locator("#list li a").first
        assert link.get_attribute("href").startswith("https://")
        assert link.get_attribute("target") == "_blank"
        assert set(link.get_attribute("rel").split()) >= {"noopener", "noreferrer"}

    def test_missing_fields(self, fixture_page):
        card = fixture_page.locator("#list li").nth(1)
        assert card.locator(".title").inner_text() == "Untitled role"
        assert card.locator(".tag").count() == 0
        text = fixture_page.locator("#list").inner_text()
        assert "undefined" not in text and "null" not in text and "NaN" not in text and "Invalid Date" not in text


class TestLoading:
    def test_missing_data_file(self, phone, serve_page):
        page = open_page(phone, serve_page(None))
        assert count_text(page) == "Could not load jobs. Please refresh."

    def test_broken_json(self, phone, serve_page):
        page = open_page(phone, serve_page("[{"))
        assert count_text(page) == "Could not load jobs. Please refresh."

    @pytest.mark.parametrize("data", ["{}", "[]", "null", '"text"'])
    def test_not_a_list(self, phone, serve_page, data):
        page = open_page(phone, serve_page(data))
        assert count_text(page) == "0 of 0 jobs"
        assert page.locator("#list .empty").count() == 1 and page.errors == []

    def test_junk_items_are_skipped(self, phone, serve_page):
        page = open_page(phone, serve_page(json.dumps([None, "x", 5, [], post(1), {"title": "Only title"}])))
        assert count_text(page) == "2 of 2 jobs" and page.errors == []
        assert page.locator("#city option").all_inner_texts() == ["All cities", "Mumbai"]

    def test_old_data_without_cities_list(self, phone, serve_page):
        old = [{k: v for k, v in post(i).items() if k != "cities"} for i in range(5)]
        page = open_page(phone, serve_page(json.dumps(old)))
        page.select_option("#city", "Pune")
        assert count_text(page) == "1 of 5 jobs"


class TestLayout:
    def test_fits_a_phone_screen(self, fixture_page):
        assert fixture_page.evaluate("document.documentElement.scrollWidth") <= 375
        box = fixture_page.locator("#q").bounding_box()
        assert box["width"] > 300                              # search box uses the full width
        assert fixture_page.locator("#q").get_attribute("type") == "search"

    def test_controls_stay_on_top_when_scrolling(self, fixture_page):
        fixture_page.mouse.wheel(0, 3000)
        fixture_page.wait_for_timeout(200)
        assert fixture_page.locator("#q").bounding_box()["y"] < 100

    def test_wide_screen_puts_controls_side_by_side(self, browser, serve_page):
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        open_page(page, serve_page(json.dumps(FIXTURE)))
        q, city = page.locator("#q").bounding_box(), page.locator("#city").bounding_box()
        assert abs(q["y"] - city["y"]) < 5 and city["x"] > q["x"]
        page.close()

    def test_labels_for_screen_readers(self, fixture_page):
        assert fixture_page.locator("#q").get_attribute("aria-label")
        assert fixture_page.locator("#city").get_attribute("aria-label")
        assert fixture_page.locator("#count").get_attribute("aria-live") == "polite"


def test_real_feed_matches_the_api(phone, serve_page):
    from fastapi.testclient import TestClient
    from jobfeed.api import app

    page = open_page(phone, serve_page((WEB / "jobs.json").read_text(encoding="utf-8")))
    assert count_text(page) == "176 of 176 jobs"
    api = TestClient(app)
    for city in ("Pune", "Bengaluru", "Remote"):
        page.select_option("#city", city)
        want = int(api.get("/jobs", params={"city": city, "limit": 1}).headers["X-Total-Count"])
        assert count_text(page) == f"{want} of 176 jobs"
    page.select_option("#city", "")
    set_search(page, "analyst")
    want = int(api.get("/jobs", params={"q": "analyst", "limit": 1}).headers["X-Total-Count"])
    assert count_text(page) == f"{want} of 176 jobs"
    assert page.errors == []
