"""Fill a THROWAWAY database with demo products, sets and slips.

    python tools/seed_demo.py --data-dir /tmp/demo              # products + ~80 slips
    python tools/seed_demo.py --data-dir /tmp/perf --slips 50000  # bulk, for performance checks
Refuses to touch an existing sales.db.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", required=True)
    p.add_argument("--slips", type=int, default=0)
    p.add_argument("--days", type=int, default=120)
    a = p.parse_args()
    from app import db, demo, paths
    paths.set_data_dir(a.data_dir)
    if os.path.exists(paths.db_path()):
        print("이미 sales.db 가 있어요. 빈 폴더를 지정해 주세요:", paths.db_path())
        return 1
    conn = db.connect()
    ids = demo.seed_products(conn)
    t0 = time.perf_counter()
    if a.slips:
        demo.seed_bulk(conn, ids, a.slips, days=a.days)
    else:
        demo.seed_slips(conn, ids, n=80, days=25)
    n_s = conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0]
    n_i = conn.execute("SELECT COUNT(*) FROM slip_items").fetchone()[0]
    print(f"slips={n_s} items={n_i} seeded in {time.perf_counter() - t0:.1f}s -> {paths.db_path()}")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
