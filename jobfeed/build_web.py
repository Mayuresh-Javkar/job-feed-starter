"""Write web/jobs.json: the cleaned fresher feed, newest first, for the static page.

Run:  python -m jobfeed.build_web
"""
import json
from pathlib import Path

from .feed import JobIndex, load

OUT = Path(__file__).resolve().parent.parent / "web" / "jobs.json"

if __name__ == "__main__":
    index = JobIndex(load())
    # "cities" lets the page list a "Mumbai / Pune" post under both cities.
    feed = [dict(job, cities=list(cities)) for _, cities, job in index.rows()]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(feed, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {len(feed)} posts to {OUT}")
    print("Report:", dict(index.reports[True]))
