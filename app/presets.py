"""Ready-made menus. ``FESTIVAL`` is the school-festival menu board
(지혜's 22): 4 single items and 2 sets where the customer picks one drink.

Number keys on the Sell screen follow this order:
1 에그마요 · 2 햄치즈 · 3 망고주스 · 4 쿨피스 · 5 세트 (one button for both sets).
"""
from __future__ import annotations

from . import models
from .db import transaction

FESTIVAL_SHOP = "지혜's 22"

FESTIVAL_PRODUCTS = [
    ("에그마요", 2500, "음식"),
    ("햄치즈", 2000, "음식"),
    ("망고주스", 1500, "음료"),
    ("쿨피스", 1500, "음료"),
]

# (set name, set price, [(names, qty)]) — "망고주스/쿨피스" = pick one drink
FESTIVAL_SETS = [
    ("에그마요 세트", 3500, [("에그마요", 1), ("망고주스/쿨피스", 1)]),
    ("햄치즈 세트", 3000, [("햄치즈", 1), ("망고주스/쿨피스", 1)]),
]


def apply_festival_menu(conn, set_shop_name: bool = True) -> dict:
    """Add the festival menu. Products/sets whose name already exists are left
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
