# Issues to close

1. **Bug:** freshers are missing from the feed. "0-2 yrs" and "1-3 years" posts are judged on the wrong number, and city/duplicate cleaning is case-sensitive. Make all tests in `tests/` pass without editing the tests.
2. **Backend track:** add `search(jobs, city=None, role_contains=None, fresher_only=True)` to `jobfeed/feed.py` and expose it as a small HTTP endpoint `GET /jobs?city=Pune&q=analyst` (any framework). Return JSON sorted newest first.
3. **Frontend track:** build one mobile-first page that shows the fresher feed from `data/jobs.json` with a city filter and a search box. Deploy it (Vercel, Netlify, GitHub Pages...) and send the link.
4. In `NOTES.md`, write what broke, what you changed and anything you threw away (max 10 lines).

We run our own hidden tests on your code, so please keep the function names above.
