"""오너 데이터 (owner data): the real shop's menu, prices, settings and ad
pictures are not inside this program. They are kept on the owner's own server
(a Cloudflare Worker, repository Salesman-admin). On the first-run screen
"혹시 오너이신가요?" → the owner ID and password → the server checks them and
sends the data (a zip), which is put into this program.

The ID and password are made by the owner on the server itself the first time
it starts; they are not in this program. The server stores only a hash of the
password and blocks a place that guesses too often.

Inside (a zip): ``menu.json`` and ``ads/<pictures>``. See ``build_zip``.
Without internet nothing happens; it runs only when the owner asks for it.
No tkinter here.
"""
from __future__ import annotations

import io
import json
import logging
import os
import urllib.error
import urllib.request
import zipfile

from . import models
from .db import transaction

log = logging.getLogger("salesslip")

# the owner's server (Cloudflare Worker). "" = not set up yet.
WORKER_URL = ""
API_PATH = "/api/owner"
CODE_PATH = "/api/code"          # the 6-digit code from a 코드 받기 link page
MAX_SIZE = 50 * 1024 * 1024
TIMEOUT = 20
AD_EXTS = (".jpg", ".jpeg", ".png", ".gif")
# settings copied from the owner file (never passwords, links, devices…)
SETTINGS = ("group_sets", "cash_hundreds", "pay_methods", "table_on", "table_chars",
            "table_char_names")

NO_NET = "인터넷에 연결되어 있지 않아요. 연결한 뒤 다시 해 주세요."
NOT_READY = "오너 서버가 아직 준비되지 않았어요."
WRONG = "아이디나 비밀번호가 맞지 않아요."
TOO_MANY = "너무 많이 시도했어요. 잠시 뒤에 다시 해 주세요. (많이 틀리면 15분 동안 막혀요)"
BROKEN = "받은 오너 데이터가 망가졌어요. 다시 해 주세요."
FAILED = "오너 데이터를 받지 못했어요. 잠시 뒤에 다시 해 주세요."
WRONG_CODE = "코드가 맞지 않거나 시간이 지났어요.\n코드 받기 사이트에서 새 코드를 만들어 넣어 주세요."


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


def api_url(base: str | None = None) -> str:
    base = (WORKER_URL if base is None else base).strip().rstrip("/")
    if not base.startswith("https://"):
        raise OwnerError(NOT_READY)
    return base + API_PATH


def clean_code(text: str) -> str:
    """'123 456' / '123-456' -> '123456'; '' when it is not 6 digits."""
    digits = "".join(ch for ch in str(text) if ch.isdigit())
    return digits if len(digits) == 6 else ""


def download(user_id: str, password: str, base: str | None = None, opener=None) -> bytes:
    """Ask the owner server: the ID and password → the owner data (zip bytes).
    This computer's device number goes along: the server answers with a
    license for every plugin (header X-Plugin-License), kept by app/plugins.py."""
    return _post(api_url(base), {"id": user_id, "password": password},
                 {401: WRONG, 429: TOO_MANY, 503: NOT_READY, 404: NOT_READY}, opener)


def download_code(code: str, base: str | None = None, opener=None) -> bytes:
    """The 6-digit code (made on the server's 코드 받기 page) → the owner data."""
    code = clean_code(code)
    if not code:
        raise OwnerError(WRONG_CODE)
    url = api_url(base)[:-len(API_PATH)] + CODE_PATH
    return _post(url, {"code": code}, {404: WRONG_CODE, 400: WRONG_CODE, 429: TOO_MANY,
                                       503: NOT_READY}, opener)


def _post(url: str, payload: dict, errors: dict, opener=None) -> bytes:
    from . import plugins
    body = json.dumps({**payload, "device": plugins.device_id()}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "SalesSlip-owner"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
            data = r.read(MAX_SIZE + 1)
            lic = (getattr(r, "headers", None) or {}).get("X-Plugin-License")
    except urllib.error.HTTPError as e:
        msg = errors.get(e.code)
        if msg is None:
            log.warning("owner data: HTTP %s", e.code)
            msg = FAILED
        raise OwnerError(msg) from None
    except (urllib.error.URLError, OSError) as e:
        log.info("owner data: no connection (%s)", e)
        raise OwnerError(NO_NET) from None
    if len(data) > MAX_SIZE:
        raise OwnerError(BROKEN)
    if lic:
        try:
            plugins.add_license(lic)            # the owner: every plugin unlocked
        except plugins.PluginError:
            log.warning("owner data: plugin license not valid")
        except OSError:
            log.exception("owner data: plugin license not saved")
    return data


def fetch(user_id: str, password: str, base: str | None = None, opener=None) -> tuple[dict, dict[str, bytes]]:
    """Download + read (for a background thread: no database, no tkinter)."""
    return read_zip(download(user_id, password, base, opener))


def fetch_code(code: str, base: str | None = None, opener=None) -> tuple[dict, dict[str, bytes]]:
    """Same with the 6-digit code."""
    return read_zip(download_code(code, base, opener))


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
