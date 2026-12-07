"""Speed guards on 100,000 posts. Limits are generous (CI machines are slow); they catch
a return to "clean everything on every request", which took ~0.75 s per query at this size."""
import random
import time

import pytest

from jobfeed.feed import JobIndex, load

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def big_index():
    base, rng = load(), random.Random(7)
    jobs = []
    for i in range(100_000):
        j = dict(rng.choice(base))
        j["company"] = f"{j['company']} {i % 33_000}"
        j["url"] = f"https://jobs.example.com/{i}"
        jobs.append(j)
    start = time.perf_counter()
    index = JobIndex(jobs)
    index.rows()
    return index, time.perf_counter() - start


def timed(fn, reps=20):
    start = time.perf_counter()
    for _ in range(reps):
        fn()
    return (time.perf_counter() - start) / reps


def test_build_is_one_time_and_bounded(big_index):
    index, seconds = big_index
    assert index.query(limit=1)[1] > 50_000
    assert seconds < 15


@pytest.mark.parametrize("kwargs, limit_s", [
    ({"limit": 100}, 0.005),
    ({"city": "Pune", "limit": 100}, 0.005),
    ({"city": "Pune", "role_contains": "analyst", "limit": 100}, 0.05),
    ({"role_contains": "analyst", "limit": 100}, 0.15),
])
def test_queries_are_fast(big_index, kwargs, limit_s):
    index, _ = big_index
    assert timed(lambda: index.query(**kwargs)) < limit_s
