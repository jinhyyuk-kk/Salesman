"""Demo data for screenshots and performance tests (never used on the real data)."""
from __future__ import annotations

import datetime as _dt
import random

from . import models
from .db import transaction

DEMO_SHOP = "2026 겨울 학교 장터"

PRODUCTS = [
    ("콜라", 1500, "음료"), ("사이다", 1500, "음료"), ("오렌지주스", 2000, "음료"), ("생수", 800, "음료"),
    ("감자칩", 1000, "과자"), ("초코과자", 1200, "과자"), ("젤리", 700, "과자"),
    ("떡볶이", 3000, "음식"), ("김밥", 2500, "음식"), ("핫도그", 2000, "음식"), ("버거", 3000, "음식"),
]
SETS = [
    # "콜라/사이다/오렌지주스" = the customer picks one drink
    ("버거세트", 4000, [("버거", 1), ("콜라/사이다/오렌지주스", 1)]),
    ("분식세트", 5800, [("떡볶이", 1), ("김밥", 1), ("생수", 1)]),
]


def seed_products(conn) -> dict[str, int]:
    ids = {}
    for name, price, cat in PRODUCTS:
        ids[name] = models.add_product(conn, name, price, cat)
    for name, price, comps in SETS:
        ids[name] = models.create_set(
            conn, name, price,
            [(ids[n], q) if "/" not in n else ([ids[x] for x in n.split("/")], q) for n, q in comps])
    models.set_setting(conn, "shop_name", DEMO_SHOP)
    models.set_setting(conn, "group_sets", "0")    # the demo shows every set as its own button
    return ids


def seed_slips(conn, ids: dict[str, int], n: int = 60, days: int = 20, seed: int = 7,
               end: _dt.datetime | None = None) -> None:
    """A few slips through the normal save path (for screenshots)."""
    rnd = random.Random(seed)
    end = end or _dt.datetime.now().replace(microsecond=0)
    names = list(ids)
    for i in range(n):
        t = end - _dt.timedelta(days=rnd.randint(0, days - 1), hours=rnd.randint(0, 6),
                                minutes=rnd.randint(0, 59))
        t = t.replace(hour=max(9, min(17, t.hour)))
        if t > end:
            t -= _dt.timedelta(days=1)
        lines = {}
        for _ in range(rnd.randint(1, 4)):
            pid = ids[rnd.choice(names)]
            choices = tuple(rnd.choice(s["options"])["product_id"]
                            for s in models.get_set_slots(conn, pid))   # () for normal products
            lines[(pid, choices)] = lines.get((pid, choices), 0) + rnd.randint(1, 2)
        sid, _, _ = models.save_slip(conn, [(pid, q, ch or None) for (pid, ch), q in lines.items()],
                                     rnd.choice(models.PAY_METHODS), now=t)
        if rnd.random() < 0.03:
            models.cancel_slip(conn, sid)


def seed_bulk(conn, ids: dict[str, int], n_slips: int, days: int = 120, seed: int = 1,
              end: _dt.date | None = None) -> None:
    """Fast bulk insert for performance tests (one transaction, same rules as save_slip)."""
    rnd = random.Random(seed)
    end = end or _dt.date.today()
    prods = {r["id"]: r for r in conn.execute("SELECT * FROM products")}
    # first menu of every slot (what the set gives when nothing else is picked)
    set_parts = {sid: [(s["options"][0]["product_id"], s["options"][0]["name"], s["options"][0]["price"], s["qty"])
                       for s in models.get_set_slots(conn, sid)]
                 for sid, p in prods.items() if p["is_set"]}
    pids = list(prods)
    per_day: dict[str, int] = {}
    stamps = []
    for _ in range(n_slips):
        d = end - _dt.timedelta(days=rnd.randint(0, days - 1))
        stamps.append(_dt.datetime(d.year, d.month, d.day, rnd.randint(9, 17), rnd.randint(0, 59), rnd.randint(0, 59)))
    stamps.sort()
    with transaction(conn):
        slip_id = conn.execute("SELECT COALESCE(MAX(id),0) FROM slips").fetchone()[0]
        item_id = conn.execute("SELECT COALESCE(MAX(id),0) FROM slip_items").fetchone()[0]
        slips, items, parts = [], [], []
        for t in stamps:
            day = t.strftime("%Y%m%d")
            per_day[day] = per_day.get(day, 0) + 1
            slip_id += 1
            chosen = rnd.sample(pids, rnd.randint(1, 4))
            total = 0
            for pid in chosen:
                p = prods[pid]
                qty = rnd.randint(1, 3)
                amount = p["price"] * qty
                total += amount
                item_id += 1
                items.append((item_id, slip_id, pid, p["name"], p["price"], qty, amount, p["is_set"]))
                if p["is_set"]:
                    comps = set_parts[pid]
                    alloc = models.allocate(amount, [c[2] * c[3] for c in comps], [c[3] for c in comps])
                    for (cpid, cname, _, cq), a in zip(comps, alloc):
                        parts.append((item_id, cpid, cname, cq * qty, a))
            slips.append((slip_id, f"{day}-{per_day[day]:04d}", t.strftime("%Y-%m-%d %H:%M:%S"),
                          rnd.choice(models.PAY_METHODS), total, "", 1 if rnd.random() < 0.02 else 0))
        conn.executemany("INSERT INTO slips(id, slip_no, created_at, pay_method, total, memo, canceled) "
                         "VALUES (?,?,?,?,?,?,?)", slips)
        conn.executemany("INSERT INTO slip_items(id, slip_id, product_id, product_name, unit_price, qty, amount, is_set) "
                         "VALUES (?,?,?,?,?,?,?,?)", items)
        conn.executemany("INSERT INTO slip_item_parts(slip_item_id, product_id, product_name, qty, alloc_amount) "
                         "VALUES (?,?,?,?,?)", parts)
