"""§13: 50,000 slips -> the report tab's '이번 달' query must finish in under 2 s."""
import datetime as dt
import time

from app import demo, report


def test_50k_slips_this_month_under_2s(conn):
    ids = demo.seed_products(conn)
    today = dt.date.today()
    # worst case: all 50,000 slips fall inside the current month
    demo.seed_bulk(conn, ids, 50_000, days=today.day, end=today)
    assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 50_000
    start, end = report.this_month(today)
    t0 = time.perf_counter()
    data = report.compute_all(conn, start, end)
    elapsed = time.perf_counter() - t0
    print(f"\n50k slips, 이번 달, all views: {elapsed:.3f}s")
    assert elapsed < 2.0
    s = data["summary"]
    assert s["count"] > 45_000
    assert sum(x["amount"] for x in data["product:set"]) == s["total"]
    assert sum(x["amount"] for x in data["product:unpack"]) == s["total"]
