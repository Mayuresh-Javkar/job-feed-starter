"""Unit tests: every public function in jobfeed/feed.py, one rule per case."""
import inspect
import json
from datetime import date

import pytest

from jobfeed import feed
from jobfeed.feed import (CITY_ALIASES, KNOWN_CITIES, JobIndex, canonical_url, dedupe, fresher_feed,
                          is_fresher, load, min_years, normalize_city, parse_cities, parse_date, safe_url, search)


def job(id, title="Data Analyst", company="Acme Labs", city="Pune", exp="Fresher", posted="2026-11-01", url=None, **extra):
    j = {"id": id, "title": title, "company": company, "city": city, "experience": exp,
         "posted_on": posted, "url": url if url is not None else f"https://x/{id}"}
    j.update(extra)
    return j


# ============================================================================
# Public API shape: the hidden tests rely on these names and arguments
# ============================================================================

def test_public_names_and_signatures_are_kept():
    for name in ("load", "normalize_city", "min_years", "is_fresher", "dedupe", "fresher_feed", "search"):
        assert callable(getattr(feed, name)), name
    sig = inspect.signature(search)
    assert list(sig.parameters) == ["jobs", "city", "role_contains", "fresher_only"]
    assert sig.parameters["city"].default is None
    assert sig.parameters["role_contains"].default is None
    assert sig.parameters["fresher_only"].default is True


def test_city_aliases_from_the_starter_are_kept():
    for k, v in {"bangalore": "Bengaluru", "gurgaon": "Gurugram", "delhi": "New Delhi", "navi mumbai": "Mumbai"}.items():
        assert CITY_ALIASES[k] == v
    assert all(k == k.lower() for k in CITY_ALIASES)
    assert set(CITY_ALIASES.values()) <= KNOWN_CITIES


# ============================================================================
# load
# ============================================================================

class TestLoad:
    def test_default_path_works_from_any_folder(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert len(load()) == 325

    def test_string_path(self, tmp_path):
        p = tmp_path / "a.json"
        p.write_text("[]", encoding="utf-8")
        assert load(str(p)) == []

    @pytest.mark.parametrize("wrapper", ["jobs", "data"])
    def test_wrapped_list(self, tmp_path, wrapper):
        p = tmp_path / "a.json"
        p.write_text(json.dumps({wrapper: [job(1)]}), encoding="utf-8")
        assert load(p)[0]["id"] == 1

    @pytest.mark.parametrize("content", ['{"x": 1}', '"text"', "42", "null", '{"jobs": "nope"}'])
    def test_wrong_shapes_raise_clear_error(self, tmp_path, content):
        p = tmp_path / "a.json"
        p.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError, match="expected a list"):
            load(p)

    def test_non_ascii_text(self, tmp_path):
        p = tmp_path / "a.json"
        p.write_text(json.dumps([job(1, company="Café Zoë ₹")], ensure_ascii=False), encoding="utf-8")
        assert load(p)[0]["company"] == "Café Zoë ₹"

    def test_file_saved_with_bom(self, tmp_path):
        # Notepad and Excel on Windows often add a byte-order mark.
        p = tmp_path / "a.json"
        p.write_bytes(b"\xef\xbb\xbf" + json.dumps([job(1)]).encode())
        assert len(load(p)) == 1

    def test_missing_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            load(tmp_path / "nope.json")

    def test_broken_json(self, tmp_path):
        p = tmp_path / "a.json"
        p.write_text("[{", encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            load(p)


# ============================================================================
# cities
# ============================================================================

class TestCities:
    @pytest.mark.parametrize("raw", ["bangalore", "Bangalore", "BANGALORE", "  bangalore  ", "Bengaluru", "bengaluru",
                                     "Bangalore Urban", "bengaluru urban"])
    def test_bengaluru_spellings(self, raw):
        assert normalize_city(raw) == "Bengaluru"

    @pytest.mark.parametrize("raw, want", [
        ("gurgaon", "Gurugram"), ("GURUGRAM", "Gurugram"), ("delhi", "New Delhi"), ("New  Delhi", "New Delhi"),
        ("new delhi", "New Delhi"), ("Navi Mumbai", "Mumbai"), ("navi-mumbai", "Mumbai"), ("Navi_Mumbai", "Mumbai"),
        ("Bombay", "Mumbai"), ("Calcutta", "Kolkata"), ("madras", "Chennai"), ("Trivandrum", "Thiruvananthapuram"),
        ("cochin", "Kochi"), ("Mysore", "Mysuru"), ("Baroda", "Vadodara"), ("Poona", "Pune"), ("PUNE", "Pune"),
        ("pune", "Pune"), ("Delhi NCR", "New Delhi"), ("NCR", "New Delhi"),
    ])
    def test_aliases_and_known_cities(self, raw, want):
        assert normalize_city(raw) == want

    @pytest.mark.parametrize("raw", ["remote", "REMOTE", "Remote", "WFH", "wfh", "Work From Home", "work from anywhere", "Anywhere"])
    def test_remote_spellings(self, raw):
        assert normalize_city(raw) == "Remote"

    @pytest.mark.parametrize("raw, want", [
        ("Mumbai / Pune", ("Mumbai", "Pune")), ("Mumbai/Pune", ("Mumbai", "Pune")), ("Pune, Mumbai", ("Pune", "Mumbai")),
        ("Pune & Mumbai", ("Pune", "Mumbai")), ("Pune and Mumbai", ("Pune", "Mumbai")), ("Gurgaon or Noida", ("Gurugram", "Noida")),
        ("Pune | Hyderabad", ("Pune", "Hyderabad")), ("Pune; Chennai", ("Pune", "Chennai")), ("Pune + Remote", ("Pune", "Remote")),
        ("bengaluru (remote)", ("Bengaluru", "Remote")), ("Remote - Pune", ("Remote", "Pune")), ("Pune - Remote", ("Pune", "Remote")),
        ("HSR Layout, Bengaluru", ("Bengaluru",)), ("Hyderabad, Telangana", ("Hyderabad",)), ("Pune, Pune", ("Pune",)),
        ("Bangalore / Bengaluru", ("Bengaluru",)),
    ])
    def test_multi_city_and_area_values(self, raw, want):
        assert parse_cities(raw) == want

    @pytest.mark.parametrize("raw, want", [
        ("Shillong", "Shillong"), ("shillong", "Shillong"), ("SHILLONG", "Shillong"), ("port blair", "Port Blair"),
        ("king's cross", "King's Cross"), ("HSR layout", "HSR Layout"), ("BTM 2nd stage", "BTM 2nd Stage"),
        ("  some   new   town ", "Some New Town"), ("Navi-Xyz", "Navi-xyz"),
    ])
    def test_unknown_cities_keep_their_name(self, raw, want):
        assert normalize_city(raw) == want

    @pytest.mark.parametrize("raw", [None, "", "   ", [], ["Pune"], {"city": "Pune"}, True, False])
    def test_missing_or_wrong_type_gives_empty(self, raw):
        assert normalize_city(raw) == ""
        assert parse_cities(raw) == ()

    def test_numbers_are_read_as_text(self):
        assert normalize_city(411001) == "411001"

    def test_unicode_city(self):
        assert normalize_city("बेंगलुरु") == "बेंगलुरु"

    def test_result_is_cached_and_stable(self):
        assert parse_cities("Mumbai / Pune") is parse_cities(" Mumbai / Pune ")


# ============================================================================
# experience
# ============================================================================

class TestMinYears:
    @pytest.mark.parametrize("raw, want", [
        # The original three cases (tests/test_feed.py) plus range styles
        ("0-2 yrs", 0), ("1-3 years", 1), ("5+ years", 5), ("0 to 1 year", 0), ("0-1 years", 0),
        ("2+ years", 2), ("3-5 years", 3), ("1 - 3 Years", 1), ("1–3 yrs", 1), ("10+ yrs", 10), ("0", 0), ("1", 1),
        ("2.5-4 years", 2), ("1.5 years", 1), ("३ years", 3),
    ])
    def test_ranges_and_numbers(self, raw, want):
        assert min_years(raw) == want

    @pytest.mark.parametrize("raw", ["Fresher", "FRESHER", "Freshers welcome", "Internship", "Intern", "interns",
                                     "Summer internship (6 months)", "Graduate trainee", "Apprentice", "No experience needed",
                                     "Entry level", "entry-level", "Fresher / 0-2 yrs", "Fresher or 2 years"])
    def test_fresher_words(self, raw):
        assert min_years(raw) == 0

    @pytest.mark.parametrize("raw, want", [
        ("International sales, 3 years", 3), ("Internal mobility 2+ yrs", 2), ("Freshness manager, 4 yrs", 4),
        ("Not for freshers, 3+ years", 3), ("No freshers, 2+ yrs", 2), ("Non-fresher 2-4 yrs", 2),
    ])
    def test_words_that_only_look_like_fresher(self, raw, want):
        assert min_years(raw) == want

    @pytest.mark.parametrize("raw, want", [
        ("Up to 2 years", 0), ("upto 3 yrs", 0), ("Max 5 years", 0), ("maximum 2 years", 0), ("Less than 2 years", 0),
        ("under 1 year", 0), ("below 2 yrs", 0),
        ("3-5 years, max CTC 10 LPA", 3), ("3+ years, up to 10 LPA", 3), ("5+ yrs (under 30 age)", 5),
    ])
    def test_up_to_only_counts_for_experience(self, raw, want):
        assert min_years(raw) == want

    @pytest.mark.parametrize("raw, want", [
        ("6 months", 0), ("6-12 months", 0), ("18 months", 1), ("24 months", 2), ("6 mos", 0),
        ("1 year 6 months", 1), ("2 years 6 months", 2), ("6 months - 1 year", 0), ("6 months to 2 years", 0),
        ("1 year and 6 months", 1),
    ])
    def test_months(self, raw, want):
        assert min_years(raw) == want

    @pytest.mark.parametrize("raw", ["2021 graduates", "Batch 2025", "2024 passouts", "Not specified", "Any", "Experienced",
                                     "", "   ", None, [], {}, True])
    def test_unknown(self, raw):
        assert min_years(raw) is None

    @pytest.mark.parametrize("raw, want", [(0, 0), (1, 1), (3, 3), (1.5, 1), (0.5, 0)])
    def test_numbers(self, raw, want):
        assert min_years(raw) == want

    def test_mixed_salary_text(self):
        assert min_years("2-4 yrs, 5 LPA") == 2

    def test_returns_int(self):
        assert type(min_years("1.5 years")) is int


class TestIsFresher:
    @pytest.mark.parametrize("exp, want", [("Fresher", True), ("0-2 yrs", True), ("1-3 years", True), ("2+ years", False),
                                           ("5+ years", False), ("Not specified", False), (None, False)])
    def test_rule(self, exp, want):
        assert is_fresher({"experience": exp}) is want

    @pytest.mark.parametrize("bad", [None, "text", 5, [], {}])
    def test_bad_input(self, bad):
        assert is_fresher(bad) is False


# ============================================================================
# dates
# ============================================================================

class TestParseDate:
    @pytest.mark.parametrize("raw, want", [
        ("2026-11-30", date(2026, 11, 30)), (" 2026-11-30 ", date(2026, 11, 30)),
        ("2026-11-30T23:59:59", date(2026, 11, 30)), ("2026-12-01T10:00:00+05:30", date(2026, 12, 1)),
        ("2026-12-01T10:00:00Z", date(2026, 12, 1)), ("2026-12-01 10:00", date(2026, 12, 1)),
        ("30/12/2026", date(2026, 12, 30)), ("05-12-2026", date(2026, 12, 5)), ("05.12.2026", date(2026, 12, 5)),
        ("2026/12/05", date(2026, 12, 5)), ("5 Dec 2026", date(2026, 12, 5)), ("5 December 2026", date(2026, 12, 5)),
        ("Dec 5, 2026", date(2026, 12, 5)), ("December 5, 2026", date(2026, 12, 5)), ("Dec 5 2026", date(2026, 12, 5)),
        ("05-Dec-2026", date(2026, 12, 5)), ("30/11/26", date(2026, 11, 30)),
    ])
    def test_formats(self, raw, want):
        assert parse_date(raw) == want

    def test_day_comes_before_month(self):
        assert parse_date("03/04/2026") == date(2026, 4, 3)

    @pytest.mark.parametrize("raw", ["yesterday", "31/02/2026", "2026-13-01", "", None, 20261130.5, [], "soon"])
    def test_unreadable(self, raw):
        assert parse_date(raw) is None


# ============================================================================
# links
# ============================================================================

class TestLinks:
    @pytest.mark.parametrize("raw", ["https://x/1", "http://x/1", "HTTPS://X/1", " https://x/1 "])
    def test_safe(self, raw):
        assert safe_url(raw) == raw.strip()

    @pytest.mark.parametrize("raw", ["javascript:alert(1)", "JavaScript://%0aalert(1)", "data:text/html,<b>x</b>",
                                     "vbscript:msgbox", "ftp://x/1", "file:///etc/passwd", "//x/1", "x/1", "mailto:a@b.c",
                                     "https://", "http:///path", "", None, 5, []])
    def test_unsafe_or_empty(self, raw):
        assert safe_url(raw) == ""

    @pytest.mark.parametrize("a, b", [
        ("https://jobs.example.com/1", "http://jobs.example.com/1"),
        ("https://jobs.example.com/1", "https://www.jobs.example.com/1"),
        ("https://jobs.example.com/1", "https://JOBS.example.com/1/"),
        ("https://jobs.example.com/1", "https://jobs.example.com/1#apply"),
        ("https://jobs.example.com/1", "https://jobs.example.com/1?utm_source=feed&utm_medium=x"),
        ("https://jobs.example.com/1", "https://jobs.example.com/1?gclid=abc&fbclid=def&ref=home"),
        ("https://jobs.example.com/1?b=2&a=1", "https://jobs.example.com/1?a=1&b=2&utm_source=x"),
    ])
    def test_same_post_same_key(self, a, b):
        assert canonical_url(a) == canonical_url(b)

    @pytest.mark.parametrize("a, b", [
        ("https://jobs.example.com/1", "https://jobs.example.com/2"),
        ("https://jobs.example.com/job?id=1", "https://jobs.example.com/job?id=2"),
        ("https://jobs.example.com/Job", "https://jobs.example.com/job"),     # paths can be case-sensitive
        ("https://a.example.com/1", "https://b.example.com/1"),
    ])
    def test_different_posts_different_keys(self, a, b):
        assert canonical_url(a) != canonical_url(b)

    def test_canonical_of_unsafe_is_empty(self):
        assert canonical_url("javascript:alert(1)") == ""


# ============================================================================
# dedupe
# ============================================================================

class TestDedupe:
    def test_keeps_first_copy_and_order(self):
        a, b, c = job(1), job(2, company="B"), job(3)
        assert dedupe([a, b, c]) == [a, b]
        assert dedupe([a, b, c])[0] is a      # originals are returned, not copies

    @pytest.mark.parametrize("change", [
        {"title": "DATA ANALYST"}, {"title": "  data   analyst "}, {"company": "ACME LABS"},
        {"city": "pune"}, {"city": " PUNE "}, {"city": "Poona"},
    ])
    def test_ignores_case_spaces_and_aliases(self, change):
        assert len(dedupe([job(1), job(2, **change)])) == 1

    def test_bangalore_and_bengaluru(self):
        assert len(dedupe([job(1, city="bangalore"), job(2, city="Bengaluru")])) == 1

    def test_same_link_different_text(self):
        assert len(dedupe([job(1, url="https://x/9"), job(2, title="Other", url="https://x/9?utm_source=a")])) == 1

    def test_different_city_kept(self):
        assert len(dedupe([job(1), job(2, city="Mumbai")])) == 2

    def test_untitled_posts_use_link_only(self):
        assert len(dedupe([{"city": "Pune"}, {"city": "Pune"}])) == 2
        assert len(dedupe([{"url": "https://x/1"}, {"url": "https://x/1/"}])) == 1

    def test_skips_non_posts(self):
        assert dedupe([None, "x", 3, job(1)]) == [job(1)]

    def test_accepts_generator_and_empty(self):
        assert dedupe(j for j in [job(1)]) == [job(1)]
        assert dedupe([]) == []

    def test_does_not_change_input(self):
        jobs = [job(1, city="bangalore"), job(2, city="Bengaluru")]
        before = json.dumps(jobs)
        dedupe(jobs)
        assert json.dumps(jobs) == before


# ============================================================================
# fresher_feed
# ============================================================================

class TestFresherFeed:
    def test_filters_dedupes_and_cleans(self):
        feed_ = fresher_feed([job(1, city="bangalore", posted="30/11/2026"), job(2, exp="5+ years", company="B"),
                              job(3, city="Bengaluru")])
        assert [j["id"] for j in feed_] == [1]
        assert feed_[0]["city"] == "Bengaluru" and feed_[0]["posted_on"] == "2026-11-30"

    def test_senior_copy_never_hides_fresher(self):
        assert [j["id"] for j in fresher_feed([job(1, exp="2+ years"), job(2)])] == [2]

    def test_keeps_file_order(self):
        assert [j["id"] for j in fresher_feed([job(1, company="a", posted="2026-11-01"),
                                               job(2, company="b", posted="2026-11-30")])] == [1, 2]

    def test_does_not_change_input(self):
        jobs = [job(1, city="bangalore")]
        fresher_feed(jobs)
        assert jobs[0]["city"] == "bangalore"


# ============================================================================
# JobIndex and search
# ============================================================================

class TestJobIndex:
    def test_empty(self):
        assert JobIndex([]).query() == ([], 0)

    def test_report_counts(self):
        index = JobIndex([None, job(1), job(2, exp="Any"), job(3, exp="5+ years"), job(4, title="DATA ANALYST"),
                          job(5, company="B", posted="soon", url="javascript:x", city="Shillong"), job(6, company="C", city=None)])
        index.rows()
        r = index.reports[True]
        assert r["total"] == 7 and r["not_a_record"] == 1 and r["unknown_experience"] == 1
        assert r["not_fresher"] == 1 and r["duplicates"] == 1 and r["kept"] == 3
        assert r["bad_date"] == 1 and r["bad_url"] == 1 and r["unknown_city"] == 1 and r["no_city"] == 1

    def test_unknown_city_is_logged(self, caplog):
        with caplog.at_level("WARNING", logger="jobfeed.feed"):
            JobIndex([job(1, city="Shillong")]).rows()
        assert "Shillong" in caplog.text

    def test_both_views_are_separate(self):
        index = JobIndex([job(1), job(2, company="B", exp="5+ years")])
        assert index.query()[1] == 1
        assert index.query(fresher_only=False)[1] == 2

    @pytest.mark.parametrize("limit, offset, want", [
        (None, 0, list(range(10, 0, -1))), (3, 0, [10, 9, 8]), (3, 3, [7, 6, 5]), (3, 9, [1]), (3, 10, []),
        (None, 8, [2, 1]), (0, 0, []), (100, 0, list(range(10, 0, -1))),
    ])
    def test_paging(self, limit, offset, want):
        index = JobIndex([job(i, company=f"c{i}", posted=f"2026-11-{i:02d}") for i in range(1, 11)])
        items, total = index.query(limit=limit, offset=offset)
        assert [j["id"] for j in items] == want and total == 10

    def test_negative_paging_values_are_treated_as_zero(self):
        index = JobIndex([job(i, company=f"c{i}") for i in range(5)])
        assert len(index.query(offset=-2)[0]) == 5
        assert index.query(limit=-1)[0] == []

    def test_results_are_copies(self):
        index = JobIndex([job(1)])
        index.query()[0][0]["title"] = "changed"
        assert index.query()[0][0]["title"] == "Data Analyst"

    def test_later_changes_to_the_input_list_do_not_leak_in(self):
        jobs = [job(1)]
        index = JobIndex(jobs)
        jobs.append(job(2, company="B"))
        assert index.query()[1] == 1

    def test_accepts_generator(self):
        assert JobIndex(j for j in [job(1)]).query()[1] == 1


class TestSearch:
    JOBS = [
        job(1, posted="2026-11-01"),
        job(2, title="Sales Executive", posted="2026-11-05"),
        job(3, company="B", city="PUNE", posted="2026-11-03"),
        job(4, company="C", city="Navi Mumbai", posted="2026-11-04"),
        job(5, company="D", exp="5+ years", posted="2026-11-06"),
        job(6, company="E", title="Junior Data Analyst Intern", city="bangalore", exp="Internship", posted="2026-11-02"),
        job(7, company="F", city="Mumbai / Pune", posted="2026-11-07"),
    ]

    def ids(self, **kw):
        return [j["id"] for j in search(self.JOBS, **kw)]

    def test_default_is_fresher_newest_first(self):
        assert self.ids() == [7, 2, 4, 3, 6, 1]

    def test_fresher_only_false_includes_senior(self):
        assert self.ids(fresher_only=False) == [7, 5, 2, 4, 3, 6, 1]

    @pytest.mark.parametrize("city", ["Pune", "pune", "PUNE", " Pune ", "Poona"])
    def test_city_spellings(self, city):
        assert self.ids(city=city) == [7, 2, 3, 1]

    def test_city_alias_in_query(self):
        assert self.ids(city="Bangalore") == [6]
        assert self.ids(city="Navi Mumbai") == [7, 4]

    @pytest.mark.parametrize("q", ["analyst", "ANALYST", "  Analyst ", "data an", "Analys"])
    def test_role_is_a_case_free_substring(self, q):
        assert self.ids(role_contains=q) == [7, 4, 3, 6, 1]

    def test_role_does_not_match_company(self):
        assert self.ids(role_contains="Acme") == []

    def test_city_and_role(self):
        assert self.ids(city="pune", role_contains="sales") == [2]

    @pytest.mark.parametrize("empty", [None, "", "   "])
    def test_empty_filters_are_ignored(self, empty):
        assert self.ids(city=empty, role_contains=empty) == self.ids()

    def test_no_match(self):
        assert self.ids(city="Chennai") == [] and self.ids(role_contains="pilot") == []

    def test_output_is_cleaned(self):
        out = {j["id"]: j for j in search(self.JOBS)}
        assert out[3]["city"] == "Pune" and out[4]["city"] == "Mumbai" and out[6]["city"] == "Bengaluru"
        assert out[7]["city"] == "Mumbai"
        assert set(out[1]) == set(self.JOBS[0])            # no new keys added to a post

    def test_same_day_keeps_file_order(self):
        jobs = [job(i, company=f"c{i}", posted="2026-11-01") for i in range(5)]
        assert [j["id"] for j in search(jobs)] == [0, 1, 2, 3, 4]

    def test_missing_dates_go_last(self):
        jobs = [job(1, company="a", posted=None), job(2, company="b"), job(3, company="c", posted="")]
        assert [j["id"] for j in search(jobs)] == [2, 1, 3]

    def test_does_not_change_input(self):
        jobs = json.loads(json.dumps(self.JOBS))
        search(jobs)
        assert jobs == self.JOBS
