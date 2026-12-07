"""Write web/jobs.json: the cleaned fresher feed, newest first, for the static page.

Run:  python -m jobfeed.build_web            (or add an output path)
"""
import json
from pathlib import Path

from .feed import DATA_PATH, JobIndex, load

OUT = Path(__file__).resolve().parent.parent / "web" / "jobs.json"


def build(src=DATA_PATH, out=OUT):
    """Clean `src` and write the page's feed to `out`. Returns (posts written, report)."""
    index = JobIndex(load(src))
    # "cities" lets the page list a "Mumbai / Pune" post under both cities.
    feed = [dict(job, cities=list(cities)) for _, cities, job in index.rows()]
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(feed, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(feed), dict(index.reports[True])


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT   # optional: python -m jobfeed.build_web other/path.json
    count, report = build(out=target)
    print(f"Wrote {count} posts to {target}")
    print("Report:", report)
