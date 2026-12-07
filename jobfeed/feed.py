"""Tiny job feed for freshers. Read data/jobs.json, clean it, and filter it.

Big feeds: build a JobIndex once (clean once, query many times). search() is the one-shot helper.
"""
import json
import logging
import re
from collections import Counter
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "jobs.json"

# Keys are lower-case; hyphens, dots and extra spaces are ignored when looking up.
CITY_ALIASES = {
    "bangalore": "Bengaluru", "bangalore urban": "Bengaluru", "bengaluru urban": "Bengaluru",
    "gurgaon": "Gurugram", "delhi": "New Delhi", "navi mumbai": "Mumbai", "bombay": "Mumbai",
    "calcutta": "Kolkata", "madras": "Chennai", "trivandrum": "Thiruvananthapuram",
    "cochin": "Kochi", "mysore": "Mysuru", "baroda": "Vadodara", "poona": "Pune",
    "delhi ncr": "New Delhi", "ncr": "New Delhi",
    "wfh": "Remote", "work from home": "Remote", "work from anywhere": "Remote", "anywhere": "Remote",
}
KNOWN_CITIES = {
    "Ahmedabad", "Bengaluru", "Bhubaneswar", "Chandigarh", "Chennai", "Coimbatore", "Goa", "Gurugram",
    "Hyderabad", "Indore", "Jaipur", "Kochi", "Kolkata", "Lucknow", "Mumbai", "Mysuru", "Nagpur",
    "New Delhi", "Noida", "Pune", "Remote", "Thiruvananthapuram", "Vadodara", "Visakhapatnam",
}

_FRESHER_WORDS = re.compile(r"\b(fresher|freshers|intern|interns|internship|trainee|apprentice|no experience|entry[- ]level)\b")
# "Not for freshers", "no freshers", "non-fresher" are removed before looking for fresher words.
_NOT_FRESHER = re.compile(r"\b(?:not? (?:for )?|non[- ]?)freshers?\b")
# "Up to 2 years" means 0 is fine, but only when the number is experience: not "up to 10 LPA", "under 30 age".
_UP_TO = re.compile(r"\b(?:up ?to|upto|max(?:imum)?|less than|under|below)\s*\d+(?:\.\d+)?\s*(?:years?|yrs?|months?|mos?\b|$)")
_YEARS_AND_MONTHS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\s*(?:and\s*)?(\d+(?:\.\d+)?)\s*(?:months?|mos?)\b")
_NUMBER_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(months?|mos?\b|years?|yrs?)?")
_CITY_SPLIT = re.compile(r"\s+-\s+|\s*(?:[,/|;&+()]|\band\b|\bor\b)\s*", re.IGNORECASE)
_TRACKING_PARAMS = {"gclid", "fbclid", "ref"}
_DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y",
                 "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%d-%b-%Y",
                 "%d/%m/%y", "%d-%m-%y")  # Indian data: day before month
_CACHE = 65536  # distinct strings remembered; cities and experience labels repeat a lot


def _text(value):
    """Text or number -> trimmed string with single spaces. Anything else (None, list, bool) -> ''."""
    if isinstance(value, str):
        s = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        s = str(value)
    else:
        return ""
    return " ".join(s.split())


def load(path=DATA_PATH):
    """Read the posts. Accepts a JSON list, or an object holding the list under "jobs" or "data"."""
    with open(path, encoding="utf-8-sig") as f:   # -sig: also reads files saved with a BOM (Notepad, Excel)
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("jobs", data.get("data"))
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a list of job posts")
    return data


# --- cities -----------------------------------------------------------------

def _city_key(s):
    return " ".join(re.sub(r"[-_.]", " ", s).split()).casefold()


_CITY_LOOKUP = {c.casefold(): c for c in KNOWN_CITIES} | {"remote": "Remote"} | CITY_ALIASES


def _tidy_word(w):
    # Short all-caps words are kept as acronyms (HSR, BTM). Unlike str.title(), "king's" -> "King's".
    return w if len(w) <= 3 and w.isupper() else w[:1].upper() + w[1:].lower()


@lru_cache(maxsize=_CACHE)
def _parse_cities(c):
    if not c:
        return ()
    hit = _CITY_LOOKUP.get(_city_key(c))
    if hit:
        return (hit,)
    found = []
    for part in _CITY_SPLIT.split(c):            # "Mumbai / Pune", "HSR Layout, Bengaluru", "Pune (Remote)"
        hit = _CITY_LOOKUP.get(_city_key(part))
        if hit and hit not in found:
            found.append(hit)
    if found:
        return tuple(found)                       # parts we don't know are areas: dropped
    return (" ".join(_tidy_word(w) for w in c.split()),)


def parse_cities(city):
    """All cities a post names, cleaned, primary first: 'Pune (WFH)' -> ('Pune', 'Remote')."""
    return _parse_cities(_text(city))


def normalize_city(city):
    cities = parse_cities(city)
    return cities[0] if cities else ""


# --- experience -------------------------------------------------------------

@lru_cache(maxsize=_CACHE)
def _min_years(e):
    if not e:
        return None
    if _FRESHER_WORDS.search(_NOT_FRESHER.sub(" ", e)) or _UP_TO.search(e):
        return 0
    # "1 year 6 months" -> "1.5 years"
    e = _YEARS_AND_MONTHS.sub(lambda m: f"{float(m[1]) + float(m[2]) / 12} years", e)
    # Each number takes the next unit written after it: "6-12 months" -> both months; no unit -> years.
    years, pending = [], []
    for m in _NUMBER_UNIT.finditer(e):
        n = float(m[1])
        if n >= 1900:                     # a calendar year ("2021 batch"), not experience
            continue
        pending.append(n)
        if m[2]:
            per_year = 12 if m[2].startswith("mo") else 1
            years += [p / per_year for p in pending]
            pending = []
    years += pending
    return int(min(years)) if years else None


def min_years(experience):
    """Smallest number of years a post accepts. 'Fresher'/'Internship' = 0. None when unknown."""
    return _min_years(_text(experience).casefold())


def is_fresher(job):
    """A post is for freshers if it accepts 0 or 1 years."""
    if not isinstance(job, dict):
        return False
    y = min_years(job.get("experience"))
    return y is not None and y <= 1


# --- dates and links ------------------------------------------------------------

@lru_cache(maxsize=_CACHE)
def _parse_date(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).date()   # 2026-11-30, 2026-11-30T10:00:00+05:30
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_date(value):
    """posted_on -> date, or None when it can't be read."""
    return _parse_date(_text(value))


def safe_url(value):
    """The link if it is http(s), else '' (blocks javascript:, data:, ...)."""
    u = _text(value)
    scheme, sep, rest = u.partition("://")
    has_host = rest[:1] not in ("", "/", "?", "#")
    return u if sep and has_host and scheme.lower() in ("http", "https") else ""


def _is_tracking(param):
    k = param.split("=", 1)[0].lower()
    return k.startswith("utm_") or k in _TRACKING_PARAMS


def canonical_url(url):
    """Same-post key for a link: https, no www., no tracking params, fragment or trailing slash."""
    u = safe_url(url)
    if not u:
        return ""
    rest = u.split("://", 1)[1].partition("#")[0]
    host_path, has_query, query = rest.partition("?")
    host, _, path = host_path.partition("/")
    key = "https://" + host.lower().removeprefix("www.") + ("/" + path.rstrip("/") if path.rstrip("/") else "")
    if has_query:
        kept = sorted(p for p in query.split("&") if p and not _is_tracking(p))
        if kept:
            key += "?" + "&".join(kept)
    return key


# --- duplicates -------------------------------------------------------------

def dedupe(jobs):
    """Remove the same post listed twice (same company + title + city, or same link).

    Case, extra spaces, city aliases and tracking params are ignored. The first copy wins.
    Items that are not posts (None, text) are skipped. A post with no company and no title
    is matched by its link only, so two different untitled posts are not merged.
    """
    seen_keys, seen_urls, out = set(), set(), []
    for j in jobs:
        if not isinstance(j, dict):
            continue
        company, title = _text(j.get("company")).casefold(), _text(j.get("title")).casefold()
        k = (company, title, normalize_city(j.get("city")).casefold()) if (company or title) else None
        u = canonical_url(j.get("url"))
        if (k and k in seen_keys) or (u and u in seen_urls):
            continue
        if k:
            seen_keys.add(k)
        if u:
            seen_urls.add(u)
        out.append(j)
    return out


def _clean(job, cities, day):
    out = dict(job, city=cities[0] if cities else "")
    if day:
        out["posted_on"] = day.isoformat()
    if "url" in job:
        out["url"] = safe_url(job.get("url"))
    return out


def fresher_feed(jobs):
    # Filter before deduping, so a senior copy of a post can never hide the fresher one.
    return [_clean(j, parse_cities(j.get("city")), parse_date(j.get("posted_on")))
            for j in dedupe(j for j in jobs if is_fresher(j))]


# --- index: clean once, query many times ------------------------------------

class JobIndex:
    """Cleaned, deduped, newest-first posts plus a per-city lookup.

    Building costs O(n) once per view (fresher-only / all). A query then reads only the
    requested city's posts, and without a search word it only slices the page it returns.
    """

    def __init__(self, jobs):
        self._jobs = list(jobs)   # own copy of the list: later changes by the caller don't leak in
        self._views = {}
        self.reports = {}

    def rows(self, fresher_only=True):
        """[(title_casefolded, cities, job)] newest first."""
        return self._view(fresher_only)[0]

    def _view(self, fresher_only):
        view = self._views.get(fresher_only)
        if view is None:
            view = self._views[fresher_only] = self._build(fresher_only)
        return view

    def _build(self, fresher_only):
        report = Counter(total=len(self._jobs))
        pool = []
        for j in self._jobs:
            if not isinstance(j, dict):
                report["not_a_record"] += 1
                continue
            if fresher_only:
                y = min_years(j.get("experience"))
                if y is None:
                    report["unknown_experience"] += 1
                    continue
                if y > 1:
                    report["not_fresher"] += 1
                    continue
            pool.append(j)
        kept = dedupe(pool)
        report["duplicates"] = len(pool) - len(kept)

        keyed, unknown = [], Counter()
        for j in kept:
            cities, day = parse_cities(j.get("city")), parse_date(j.get("posted_on"))
            if not day:
                report["bad_date"] += 1
            if _text(j.get("url")) and not safe_url(j.get("url")):
                report["bad_url"] += 1
            if not cities:
                report["no_city"] += 1
            elif cities[0] not in KNOWN_CITIES:
                unknown[cities[0]] += 1
            keyed.append((day or date.min, (_text(j.get("title")).casefold(), cities, _clean(j, cities, day))))
        keyed.sort(key=lambda r: r[0], reverse=True)       # stable: same day keeps file order; no date goes last
        rows = [r for _, r in keyed]

        by_city = {}
        for r in rows:
            for c in r[1]:
                by_city.setdefault(c.casefold(), []).append(r)

        report["kept"], report["unknown_city"] = len(rows), sum(unknown.values())
        self.reports[fresher_only] = report
        log.info("jobfeed %s: %s", "fresher" if fresher_only else "all", dict(report))
        if unknown:
            log.warning("jobfeed: cities not in KNOWN_CITIES/CITY_ALIASES: %s", unknown.most_common(20))
        return rows, by_city

    def query(self, city=None, role_contains=None, fresher_only=True, limit=None, offset=0):
        """-> (page of posts, total matches). City accepts aliases; role is a piece of the title."""
        rows, by_city = self._view(fresher_only)
        if _text(city):
            wanted = parse_cities(city)
            rows = by_city.get(wanted[0].casefold(), []) if wanted else []
        q = _text(role_contains).casefold()
        if q:
            rows = [r for r in rows if q in r[0]]
        offset = max(0, offset or 0)
        end = None if limit is None else offset + max(0, limit)
        return [dict(r[2]) for r in rows[offset:end]], len(rows)


def search(jobs, city=None, role_contains=None, fresher_only=True):
    """Clean feed filtered by city and by a piece of the job title, newest first."""
    return JobIndex(jobs).query(city, role_contains, fresher_only)[0]
