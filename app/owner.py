"""오너 데이터 (owner data): the real shop's menu, prices, settings and ad
pictures are not inside this program. They are kept in the owner's own
GitHub repository as one locked file (``OWNER_FILE``). On the first-run
screen "혹시 오너이신가요?" → the owner password → that file is downloaded,
unlocked with the password and put into this program.

The file is locked with the password, so the repository can be public: the
password is not in this program, only someone who knows it can open the file.
Locking uses only the Python standard library:
  key   = PBKDF2-HMAC-SHA256(password, salt, ITERATIONS) → 64 bytes
          (32 to lock, 32 to check)
  lock  = data XOR BLAKE2b(keyed, nonce ‖ counter) blocks (a stream cipher)
  check = HMAC-SHA256 over everything before it — a wrong password or a
          damaged file is found before anything is used.

Inside (a zip): ``menu.json`` and ``ads/<pictures>``. See ``build_zip``.
Without internet nothing happens; it runs only when the owner asks for it.
No tkinter here.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import os
import secrets
import struct
import urllib.error
import urllib.request
import zipfile

from . import models
from .db import transaction

log = logging.getLogger("salesslip")

GIT_URL = "https://github.com/jinhyyuk-kk/jihye-s-22.git"
OWNER_FILE = "jihye22.pack"
MAGIC = b"SSOWNER1"
ITERATIONS = 400_000
SALT_LEN = NONCE_LEN = 16
TAG_LEN = 32
MAX_SIZE = 50 * 1024 * 1024
TIMEOUT = 15
AD_EXTS = (".jpg", ".jpeg", ".png", ".gif")
# settings copied from the owner file (never passwords, links, devices…)
SETTINGS = ("group_sets", "cash_hundreds", "pay_methods", "table_on", "table_chars",
            "table_char_names")

NO_NET = "인터넷에 연결되어 있지 않아요. 연결한 뒤 다시 해 주세요."
NOT_FOUND = "오너 데이터를 찾지 못했어요. 저장소가 공개로 되어 있는지 확인해 주세요."
WRONG = "비밀번호가 맞지 않아요."
BROKEN = "받은 오너 데이터가 망가졌어요. 다시 해 주세요."
FAILED = "오너 데이터를 받지 못했어요. 잠시 뒤에 다시 해 주세요."


class OwnerError(Exception):
    """A simple Korean message for the user."""


# ------------------------------------------------------------------ address
def raw_url(git_url: str = GIT_URL, file: str = OWNER_FILE) -> str:
    """https://github.com/OWNER/REPO(.git) → the file on the default branch (HEAD)."""
    path = git_url.strip().rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    prefix = "https://github.com/"
    if not path.startswith(prefix) or path[len(prefix):].count("/") != 1:
        raise ValueError("not a GitHub repository address: " + git_url)
    return f"https://raw.githubusercontent.com/{path[len(prefix):]}/HEAD/{file}"


# --------------------------------------------------------------------- lock
def _keys(password: str, salt: bytes, iterations: int) -> tuple[bytes, bytes]:
    k = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=64)
    return k[:32], k[32:]


def _xor_stream(data: bytes, key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    block = 64
    step = block * 1024                     # 64 KiB at a time
    counter = 0
    for start in range(0, len(data), step):
        chunk = data[start:start + step]
        n = (len(chunk) + block - 1) // block
        ks = b"".join(hashlib.blake2b(nonce + struct.pack(">Q", counter + i), key=key,
                                      digest_size=block).digest() for i in range(n))
        counter += n
        x = int.from_bytes(chunk, "big") ^ int.from_bytes(ks[:len(chunk)], "big")
        out[start:start + len(chunk)] = x.to_bytes(len(chunk), "big")
    return bytes(out)


def seal(data: bytes, password: str, iterations: int = ITERATIONS) -> bytes:
    salt, nonce = secrets.token_bytes(SALT_LEN), secrets.token_bytes(NONCE_LEN)
    enc, mac = _keys(password, salt, iterations)
    head = MAGIC + struct.pack(">I", iterations) + salt + nonce
    body = head + _xor_stream(data, enc, nonce)
    return body + hmac.new(mac, body, hashlib.sha256).digest()


def unseal(blob: bytes, password: str) -> bytes:
    """The data, or OwnerError(WRONG) for a wrong password / BROKEN for a damaged file."""
    head_len = len(MAGIC) + 4 + SALT_LEN + NONCE_LEN
    if len(blob) < head_len + TAG_LEN or not blob.startswith(MAGIC):
        raise OwnerError(BROKEN)
    (iterations,) = struct.unpack(">I", blob[len(MAGIC):len(MAGIC) + 4])
    if not 10_000 <= iterations <= 10_000_000:
        raise OwnerError(BROKEN)
    salt = blob[len(MAGIC) + 4:len(MAGIC) + 4 + SALT_LEN]
    nonce = blob[len(MAGIC) + 4 + SALT_LEN:head_len]
    body, tag = blob[:-TAG_LEN], blob[-TAG_LEN:]
    enc, mac = _keys(password, salt, iterations)
    if not hmac.compare_digest(hmac.new(mac, body, hashlib.sha256).digest(), tag):
        raise OwnerError(WRONG)
    return _xor_stream(body[head_len:], enc, nonce)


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


def download(url: str | None = None, opener=None) -> bytes:
    url = url or raw_url()
    req = urllib.request.Request(url, headers={"User-Agent": "SalesSlip-owner"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
            data = r.read(MAX_SIZE + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise OwnerError(NOT_FOUND) from None
        log.warning("owner data: HTTP %s", e.code)
        raise OwnerError(FAILED) from None
    except (urllib.error.URLError, OSError) as e:
        log.info("owner data: no connection (%s)", e)
        raise OwnerError(NO_NET) from None
    if len(data) > MAX_SIZE:
        raise OwnerError(BROKEN)
    return data


def fetch(password: str, url: str | None = None, opener=None) -> tuple[dict, dict[str, bytes]]:
    """Download + unlock + read (for a background thread: no database, no tkinter)."""
    return read_zip(unseal(download(url, opener), password))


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
