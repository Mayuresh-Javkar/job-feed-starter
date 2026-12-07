# Notes
**What broke:** `min_years` took the *last* number ("0-2 yrs" -> 2); city aliases and dedupe were case-sensitive and dedupe used raw cities. Hidden: dedupe ran *before* the fresher filter, so a "2+ years" copy erased the fresher copy.
**Changed (feed.py):** lowest number wins; months -> years; "up to N" = 0; 1900+ numbers are years, not experience; whole-word "intern"/"fresher"/"trainee".
Cities: case/space/hyphen-proof aliases (Bombay, WFH -> Remote...), "Mumbai / Pune" listed under both, `capwords`-style casing; unknown cities are kept and logged.
Dedupe: (company, title, city) OR same link (https, no www./utm_*). Untitled posts match by link only. Filter, then dedupe. Non-post items skipped and counted.
Dates read in ISO, dd/mm/yyyy and "Dec 5, 2026" and sorted as dates; unreadable ones go last. Only http(s) links are kept (no `javascript:`).
**Scale:** `JobIndex` cleans once at start-up (repeated strings cached) and indexes by city; `/jobs` returns all matches; optional `limit` (max 1000) + `offset` for pages, total in `X-Total-Count`. 1M posts: 7.7 s -> 0.07 ms per page, 25 ms city+q.
**Added:** `search()`, FastAPI `GET /jobs`, mobile page `web/` (50 cards at a time) fed by `python -m jobfeed.build_web`. Original tests unchanged; 53 new tests.
**Threw away:** cleaning rules in JS (page reads Python's output); stdlib `http.server` API; turning unknown cities into "Other" (hides real cities).
**Not done:** SQLite store (in-memory index is enough at this size); titles that contradict experience ("Senior ...", 0-1 yrs) are kept; whole file is still read into memory.
