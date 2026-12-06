"""The example menu put in on the first start (so the program can be tried at
once): 4 single items and 2 sets where the customer picks one drink. It is an
ordinary example, not a real shop's menu — the real shop's data comes from the
owner's locked file (app/owner.py, "혹시 오너이신가요?").

Number keys on the Sell screen follow this order:
1 떡볶이 · 2 김밥 · 3 콜라 · 4 사이다 · 5 세트 (one button for both sets).
"""
from __future__ import annotations

from . import models
from .db import transaction

FESTIVAL_SHOP = "우리 가게"

FESTIVAL_PRODUCTS = [
    ("떡볶이", 3000, "음식"),
    ("김밥", 2500, "음식"),
    ("콜라", 1000, "음료"),
    ("사이다", 1000, "음료"),
]

# (set name, set price, [(names, qty)]) — "콜라/사이다" = pick one drink
FESTIVAL_SETS = [
    ("떡볶이 세트", 3700, [("떡볶이", 1), ("콜라/사이다", 1)]),
    ("김밥 세트", 3200, [("김밥", 1), ("콜라/사이다", 1)]),
]


def apply_festival_menu(conn, set_shop_name: bool = True) -> dict:
    """Add the example menu. Products/sets whose name already exists are left
    as they are. All or nothing. Returns {"added": n, "skipped": [names]}."""
    added, skipped = 0, []
    with transaction(conn):
        ids = {}
        for name, price, cat in FESTIVAL_PRODUCTS:
            row = models.get_product_by_name(conn, name)
            if row is not None:
                ids[name] = row["id"]
                skipped.append(name)
                if not row["active"]:
                    models.show_product(conn, row["id"])
                continue
            ids[name] = models.add_product(conn, name, price, cat)
            added += 1
        for name, price, comps in FESTIVAL_SETS:
            if models.get_product_by_name(conn, name) is not None:
                skipped.append(name)
                continue
            parts = []
            for names, qty in comps:
                if "/" in names:
                    parts.append(([ids[n] for n in names.split("/")], qty))
                else:
                    parts.append((ids[names], qty))
            models.create_set(conn, name, price, parts)
            added += 1
        models.set_setting(conn, "group_sets", "1")
        if set_shop_name and not models.get_setting(conn, "shop_name"):
            models.set_setting(conn, "shop_name", FESTIVAL_SHOP)
    return {"added": added, "skipped": skipped}


def has_products(conn) -> bool:
    return conn.execute("SELECT 1 FROM products LIMIT 1").fetchone() is not None
