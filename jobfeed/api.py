"""HTTP API: GET /jobs?city=Pune&q=analyst  ->  JSON list, newest first.

No limit: every match. Paging is optional: ?limit=50&offset=100 (limit 1-1000).
The X-Total-Count header always holds the number of all matches.
Run:  uvicorn jobfeed.api:app --reload
"""
from fastapi import FastAPI, Query, Response
from fastapi.middleware.cors import CORSMiddleware

from .feed import JobIndex, load

app = FastAPI(title="Fresher job feed")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], expose_headers=["X-Total-Count"])

INDEX = JobIndex(load())  # cleaned once at start-up; every request only filters
INDEX.rows(fresher_only=True)  # build the default view now, not on the first request


@app.get("/jobs")
def jobs(
    response: Response,
    city: str | None = Query(None, max_length=100),
    q: str | None = Query(None, max_length=100),
    fresher_only: bool = True,
    limit: int | None = Query(None, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    items, total = INDEX.query(city, q, fresher_only, limit, offset)
    response.headers["X-Total-Count"] = str(total)
    return items
