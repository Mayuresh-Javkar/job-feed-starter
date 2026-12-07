# job-feed-starter (practice repo for a hiring task)

A small Python job feed. `jobfeed/feed.py` cleans `data/jobs.json` (325 fictional posts) into a fresher-only feed.
Run the tests: `pip install pytest && pytest -q`. Three tests fail today. See `ISSUE.md`.

## Run
- Tests: `pip install -r requirements-dev.txt && pytest -q` (572 tests, ~45 s). The browser tests use Edge or Chrome and are skipped if neither is installed. Skip groups with `-m "not browser"` or `-m "not slow"`.
- API: `uvicorn jobfeed.api:app --reload` then open `http://127.0.0.1:8000/jobs?city=Pune&q=analyst`. It returns every match; for pages add `&limit=50&offset=0` (limit 1-1000). The total is in the `X-Total-Count` header
- Web page: `python -m jobfeed.build_web` (writes `web/jobs.json`), then serve `web/` (`python -m http.server -d web`) or deploy the `web/` folder to any static host.
