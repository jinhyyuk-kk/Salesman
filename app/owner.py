"""오너 데이터 (owner data): a shop's menu, prices, sets, settings and ad
pictures in one zip file (e.g. 지혜's 22). [설정] → [데이터 불러오기] (or the
first-run screen) → pick the zip → everything is put in at once. No internet.

Inside the zip: ``menu.json`` and ``ads/<pictures>`` (``source/`` is kept
for the owner and not used). See ``build_zip`` and tools/make_owner_pack.py.
menu.json may also have "plugins": [ids] (downloaded on this PC after the
warning) and "skin": "cute" etc. No tkinter here.
"""
from __future__ import annotations

import io
import json
import logging
import os
import zipfile

from . import models
from .db import transaction

log = logging.getLogger("salesslip")

MAX_SIZE = 50 * 1024 * 1024
AD_EXTS = (".jpg", ".jpeg", ".png", ".gif")
# settings copied from the owner file (never passwords, links, devices…)
SETTINGS = ("group_sets", "cash_hundreds", "pay_methods", "table_on", "table_chars",
            "table_char_names")

BROKEN = "이 파일은 매출 전표기 데이터 파일이 아니거나 망가졌어요."
TOO_BIG = "파일이 너무 커요. (50MB까지)"
CANT_READ = "파일을 열 수 없어요. 다른 프로그램에서 열려 있는지 확인해 주세요."


class OwnerError(Exception):
    """A simple Korean message for the user."""


# ---------------------------------------------------------------- the data
def build_zip(menu: dict, ads: dict[str, bytes], extra: dict[str, bytes] | None = None) -> bytes:
    """menu.json + ads/<name> (+ other files kept for the owner, e.g. source pictures)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("menu.json", json.dumps(menu, ensure_ascii=False, indent=1))
        for name, data in sorted(ads.items()):
            z.writestr("ads/" + name, data)
        for name, data in sorted((extra or {}).items()):
            z.writestr(name, data)
    return buf.getvalue()


def read_zip(data: bytes) -> tuple[dict, dict[str, bytes]]:
    """(menu, {ad file name: bytes}). OwnerError(BROKEN) if it is not right."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            menu = json.loads(z.read("menu.json").decode("utf-8"))
            ads = {}
            for info in z.infolist():
                name = info.filename
                if not name.startswith("ads/") or name.endswith("/"):
                    continue
                base = name[4:]
                if "/" in base or "\\" in base or base.startswith(".") \
                        or not base.lower().endswith(AD_EXTS):
                    continue                      # only plain picture names
                ads[base] = z.read(info)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        raise OwnerError(BROKEN) from None
    if not isinstance(menu, dict) or not isinstance(menu.get("products", []), list):
        raise OwnerError(BROKEN)
    return menu, ads


def load_file(path: str) -> tuple[dict, dict[str, bytes]]:
    """Read an owner data zip from the disk (for a background thread).
    OwnerError with a simple Korean message if it cannot be used."""
    try:
        size = os.path.getsize(path)
        if size > MAX_SIZE:
            raise OwnerError(TOO_BIG)
        with open(path, "rb") as f:
            data = f.read()
    except OwnerError:
        raise
    except OSError:
        raise OwnerError(CANT_READ) from None
    return read_zip(data)


# ------------------------------------------------------------------- apply
def _int(v) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise OwnerError(BROKEN)
    return v


def apply(conn, menu: dict, ads: dict[str, bytes] | None = None, ads_folder: str | None = None,
          remove_ads=()) -> dict:
    """Put the owner's menu and settings in (all or nothing) and the ad pictures
    into ``ads_folder``. Products not in the owner menu are hidden (never
    deleted: old sales stay right). ``remove_ads``: basic ad file names to take
    out of the folder (the owner's ads replace them).
    Returns {"products": n, "sets": n, "ads": n, "shop": name}."""
    products = menu.get("products") or []
    sets = menu.get("sets") or []
    with transaction(conn):
        ids: dict[str, int] = {}
        for p in products:
            name, price = str(p["name"]), _int(p["price"])
            cat, quick = str(p.get("category") or models.DEFAULT_CATEGORY), bool(p.get("quick", True))
            row = models.get_product_by_name(conn, name)
            if row is not None and row["is_set"]:
                raise OwnerError(BROKEN)
            if row is None:
                ids[name] = models.add_product(conn, name, price, cat, quick)
            else:
                ids[name] = row["id"]
                models.update_product(conn, row["id"], name, price, cat, quick)
                conn.execute("UPDATE products SET active = 1 WHERE id = ?", (row["id"],))
        for s in sets:
            name, price = str(s["name"]), _int(s["price"])
            cat, quick = str(s.get("category") or models.SET_CATEGORY), bool(s.get("quick", True))
            comps = []
            for names, qty in s["parts"]:
                opts = [ids[n] for n in names]
                comps.append((opts if len(opts) > 1 else opts[0], _int(qty)))
            row = models.get_product_by_name(conn, name)
            if row is None:
                ids[name] = models.create_set(conn, name, price, comps, cat, quick)
            elif row["is_set"]:
                ids[name] = row["id"]
                models.update_set(conn, row["id"], name, price, comps, cat, quick)
                conn.execute("UPDATE products SET active = 1 WHERE id = ?", (row["id"],))
            else:
                raise OwnerError(BROKEN)
        keep = set(ids.values())
        for (pid,) in conn.execute("SELECT id FROM products WHERE active = 1").fetchall():
            if pid not in keep:
                conn.execute("UPDATE products SET active = 0 WHERE id = ?", (pid,))
        order = [ids[str(p["name"])] for p in products] + [ids[str(s["name"])] for s in sets]
        for i, pid in enumerate(order):
            conn.execute("UPDATE products SET quick_order = ? WHERE id = ?", (i, pid))
        for key, value in (menu.get("settings") or {}).items():
            if key in SETTINGS:
                models.set_setting(conn, key, value if isinstance(value, str) else json.dumps(value))
        shop = " ".join(str(menu.get("shop_name") or "").split())[:40]
        if shop:
            models.set_setting(conn, "shop_name", shop)
    n_ads = 0
    if ads and ads_folder:
        os.makedirs(ads_folder, exist_ok=True)
        for name, data in ads.items():
            tmp = os.path.join(ads_folder, name + ".part")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(ads_folder, name))
            n_ads += 1
        for name in remove_ads:
            if name not in ads:
                try:
                    os.remove(os.path.join(ads_folder, name))
                except OSError:
                    pass
    log.info("owner data applied: %d products, %d sets, %d ads", len(products), len(sets), n_ads)
    return {"products": len(products), "sets": len(sets), "ads": n_ads, "shop": shop}


def export_menu(conn) -> dict:
    """The menu in this program as owner-file data (for tools/make_owner_pack.py)."""
    products, sets = [], []
    for p in models.list_products(conn):
        if p["is_set"]:
            parts = [[[o["name"] for o in slot["options"]], slot["qty"]]
                     for slot in models.get_set_slots(conn, p["id"])]
            sets.append({"name": p["name"], "price": p["price"], "category": p["category"],
                         "quick": bool(p["is_quick"]), "parts": parts})
        else:
            products.append({"name": p["name"], "price": p["price"], "category": p["category"],
                             "quick": bool(p["is_quick"])})
    settings = {k: models.get_setting(conn, k) for k in SETTINGS
                if models.get_setting(conn, k) is not None}
    return {"version": 1, "shop_name": models.get_setting(conn, "shop_name") or "",
            "products": products, "sets": sets, "settings": settings}
