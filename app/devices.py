"""Connected laptops (기기 연결): one admin laptop and up to 10 other laptops.

How it works (pure Python, no tkinter; the network part is in link.py):
  * Every other laptop has its own id (data/device.json). Opened as a
    "연결 기기", it says hello on the local network and waits.
  * The admin laptop lists the laptops it hears. The admin gives each one a
    role and presses [기기 저장하기] (at most MAX_DEVICES laptops are saved).
  * A laptop that has a role waits on its "대기" screen until the admin laptop
    is unlocked (the admin typed the password and the program is running);
    then every saved laptop starts its screen together. Next time Windows
    starts, the laptop opens on its own (start-up list) and waits again.
  * 포스기 모드 of the admin laptop is passed on: the laptops do the same.

Roles: 계산 (a 2nd checkout: it sells, the sale is saved on the admin laptop),
손님 화면, 테이블 관리자, 주방, 종합 리더보드, 두 번째 화면 (계산원이 보는 테이블 현황·혼잡도).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import logging
import os
import socket
import uuid

from . import paths

log = logging.getLogger("salesslip")

MAX_DEVICES = 10
ROLES = ("", "pos", "customer", "table", "kitchen", "board", "second")
BOARD_ROLES = ("board", "second")      # laptops that get the board packet
ROLE_NAMES = {"": "권한 없음", "pos": "계산", "customer": "손님 화면", "table": "테이블 관리자",
              "kitchen": "주방", "board": "종합 리더보드",
              "second": "두 번째 화면"}
NAME_MAX = 20
SYNC_TABLES = ("categories", "products", "set_items")
SYNC_SETTINGS = ("shop_name", "group_sets", "cash_hundreds", "table_on", "stock_alerts",
                 "pay_methods")
BOARD_TOP = 10


def role_name(role: str) -> str:
    return ROLE_NAMES.get(role or "", ROLE_NAMES[""])


# ------------------------------------------------------- this laptop (device)
def _me_path(create: bool = True) -> str:
    return os.path.join(paths.data_dir(create), "device.json")


def load_me() -> dict:
    """This laptop as a connected device: id, name, role, the admin's link number…"""
    d = {"id": "", "name": "", "role": "", "code": "", "admin": "", "kiosk": False}
    try:
        with open(_me_path(create=False), encoding="utf-8") as f:
            got = json.load(f)
        if isinstance(got, dict):
            for k in d:
                if k in got:
                    d[k] = got[k]
    except (OSError, ValueError):
        pass
    if not isinstance(d["id"], str) or len(d["id"]) != 12:
        d["id"] = uuid.uuid4().hex[:12]
    d["name"] = clean_name(d["name"]) or clean_name(socket.gethostname()) or "노트북"
    d["role"] = d["role"] if d["role"] in ROLES else ""
    d["code"] = "".join(ch for ch in str(d["code"]) if ch.isdigit())[:4]
    d["kiosk"] = bool(d["kiosk"])
    return d


def save_me(me: dict) -> None:
    path = _me_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: me.get(k) for k in ("id", "name", "role", "code", "admin", "kiosk")}, f,
                  ensure_ascii=False)
    os.replace(tmp, path)


def is_device() -> bool:
    """This laptop was opened as a connected device before (it has a device.json)."""
    return os.path.exists(_me_path(create=False))


def forget_me() -> None:
    try:
        os.remove(_me_path(create=False))
    except OSError:
        pass


def clean_name(text) -> str:
    return " ".join(str(text or "").split())[:NAME_MAX]


def apply_assign(me: dict, msg: dict) -> tuple[dict, bool]:
    """Use an "assign" packet from the admin laptop. Returns (new me, changed).
    The first admin heard is remembered by its link number; others are ignored."""
    code = "".join(ch for ch in str(msg.get("code") or "") if ch.isdigit())[:4]
    if me.get("code") and code and code != me["code"]:
        return me, False
    devs = msg.get("devs")
    if not isinstance(devs, dict):
        return me, False
    new = dict(me)
    role = devs.get(me["id"], "")
    role = role if role in ROLES else ""
    new["role"] = role
    new["kiosk"] = bool(msg.get("kiosk"))
    if role:                       # saved by this admin: follow only it from now on
        new["code"] = code or new.get("code", "")
        new["admin"] = clean_name(msg.get("admin"))
    return new, new != me


# ------------------------------------------------------------ admin laptop
def saved(conn) -> list[dict]:
    """Devices the admin saved: [{"id", "name", "role"}] (at most MAX_DEVICES)."""
    from . import models
    try:
        rows = json.loads(models.get_setting(conn, "devices") or "[]")
    except ValueError:
        rows = []
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and isinstance(r.get("id"), str) and len(r["id"]) == 12:
            out.append({"id": r["id"], "name": clean_name(r.get("name")) or "노트북",
                        "role": r.get("role") if r.get("role") in ROLES else ""})
    return out[:MAX_DEVICES]


def save_devices(conn, rows) -> list[dict]:
    """Save the device list (id, name, role). More than MAX_DEVICES -> UserError."""
    from . import models
    clean, seen = [], set()
    for r in rows:
        did = str(r.get("id") or "")
        if len(did) != 12 or did in seen:
            continue
        seen.add(did)
        clean.append({"id": did, "name": clean_name(r.get("name")) or "노트북",
                      "role": r.get("role") if r.get("role") in ROLES else ""})
    if len(clean) > MAX_DEVICES:
        raise models.UserError(f"기기는 {MAX_DEVICES}대까지 저장할 수 있어요.\n안 쓰는 기기를 빼 주세요.")
    models.set_setting(conn, "devices", json.dumps(clean, ensure_ascii=False))
    return clean


def assignments(conn) -> dict:
    """{device id: role} for the "assign" packet."""
    return {d["id"]: d["role"] for d in saved(conn)}


# ------------------------------------------------- menu copy for 계산 laptops
def menu_snapshot(conn) -> dict:
    """The admin's menu (products, sets, categories) and a few settings, to copy to a 계산 laptop."""
    from . import models
    out = {"tables": {}, "settings": {}}
    for t in SYNC_TABLES:
        cur = conn.execute(f"SELECT * FROM {t}")
        cols = [c[0] for c in cur.description]
        out["tables"][t] = {"cols": cols, "rows": [list(r) for r in cur.fetchall()]}
    for k in SYNC_SETTINGS:
        v = models.get_setting(conn, k)
        if v is not None:
            out["settings"][k] = v
    out["ver"] = hashlib.sha1(json.dumps(out, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return out


def apply_menu(conn, snap: dict) -> bool:
    """Replace this laptop's menu with the admin's copy (one transaction). True if it changed."""
    from . import db, models
    if not isinstance(snap, dict) or not isinstance(snap.get("tables"), dict):
        return False
    if models.get_setting(conn, "menu_ver") == snap.get("ver"):
        return False
    allowed = {t: {r[1] for r in conn.execute(f"PRAGMA table_info({t})")} for t in SYNC_TABLES}
    with db.transaction(conn):
        conn.execute("DELETE FROM set_items")
        conn.execute("DELETE FROM products")
        conn.execute("DELETE FROM categories")
        for t in ("categories", "products", "set_items"):
            part = snap["tables"].get(t) or {}
            cols = [c for c in part.get("cols", []) if c in allowed[t]]
            idx = [part["cols"].index(c) for c in cols]
            if not cols:
                continue
            sql = f"INSERT INTO {t}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
            conn.executemany(sql, [[row[i] for i in idx] for row in part.get("rows", [])])
        for k, v in (snap.get("settings") or {}).items():
            if k in SYNC_SETTINGS:
                models.set_setting(conn, k, v)
        models.set_setting(conn, "menu_ver", snap.get("ver") or "")
    return True


# ------------------------------------------------------- sales from 계산 laptops
def new_uid() -> str:
    return uuid.uuid4().hex


def queue_sale(conn, lines, pay_method: str, discount: int, total: int, received=None,
               name: str = "") -> str:
    """계산 laptop: put a finished sale in the outbox and empty the cart (one transaction)."""
    from . import db
    uid = new_uid()
    payload = {"uid": uid, "lines": [[int(p), int(q), list(c) if c else None] for p, q, c in lines],
               "pay": pay_method, "discount": int(discount or 0), "total": int(total),
               "received": received, "from": clean_name(name)}
    with db.transaction(conn):
        conn.execute("INSERT INTO outbox(uid, payload, total) VALUES (?,?,?)",
                     (uid, json.dumps(payload, ensure_ascii=False), int(total)))
        conn.execute("DELETE FROM cart_draft")
        conn.execute("DELETE FROM settings WHERE key = 'draft_discount'")
    return uid


def pending_sales(conn) -> list[dict]:
    """Sales the admin laptop has not answered yet (oldest first)."""
    return [json.loads(r["payload"]) for r in
            conn.execute("SELECT payload FROM outbox WHERE result = '' ORDER BY created_at, rowid")]


def mark_answered(conn, uid: str, result: dict) -> bool:
    """Store the admin's answer. True the first time (so the screen shows it once)."""
    cur = conn.execute("UPDATE outbox SET result = ? WHERE uid = ? AND result = ''",
                       (json.dumps(result, ensure_ascii=False), uid))
    conn.commit() if not conn.in_transaction else None
    return cur.rowcount == 1


def save_remote_sale(conn, sale: dict) -> dict:
    """Admin laptop: save a sale from a 계산 laptop (once, even if sent again).
    Returns {"uid", "slip", "order", "table", "total"} or {"uid", "err"}."""
    from . import db, models, tables
    uid = str(sale.get("uid") or "")
    if not uid or len(uid) > 40:
        return {"uid": uid, "err": "잘못된 주문이에요."}
    row = conn.execute("SELECT result FROM remote_sales WHERE uid = ?", (uid,)).fetchone()
    if row:
        return json.loads(row["result"])
    try:
        lines = []
        for ln in sale.get("lines") or []:
            pid, qty = int(ln[0]), int(ln[1])
            ch = tuple(int(x) for x in ln[2]) if len(ln) > 2 and ln[2] else None
            lines.append((pid, qty, ch))
        pay = sale.get("pay") if sale.get("pay") in models.PAY_METHODS else "현금"
        who = clean_name(sale.get("from"))
        with db.transaction(conn):
            table = None
            if tables.is_on(conn):
                table = tables.next_free(conn) or 0          # no free table: take-out
            _, slip_no, total = models.save_slip(conn, lines, pay, f"계산 기기: {who}" if who else "계산 기기",
                                                 discount=int(sale.get("discount") or 0),
                                                 table_no=table or None, clear_draft=False)
            result = {"uid": uid, "slip": slip_no, "order": models.order_number(slip_no),
                      "table": table, "total": total}
            conn.execute("INSERT INTO remote_sales(uid, slip_no, result) VALUES (?,?,?)",
                         (uid, slip_no, json.dumps(result, ensure_ascii=False)))
        return result
    except models.UserError as e:
        return {"uid": uid, "err": str(e)}
    except (TypeError, ValueError, IndexError):
        log.exception("bad sale from a checkout laptop")
        return {"uid": uid, "err": "주문 내용을 읽을 수 없어요."}


# ---------------------------------------------------------------- leaderboard
def board_data(conn, now: _dt.date | None = None) -> dict:
    """종합 리더보드: today's total, number of orders, busy tables, best-selling menus."""
    from . import models, report, tables
    start, end = report.today(now)
    s = report.summary(conn, start, end)
    top = report.by_product(conn, start, end, "set", order="qty")[:BOARD_TOP]
    busy = cong = None
    if tables.is_on(conn):
        busy = sum(1 for t in tables.states(conn) if t.get("busy"))
        cong = tables.congestion(conn)
    return {"shop": models.shop_name(conn), "total": s["total"], "count": s["count"],
            "busy": busy, "cong": cong, "top": [[r["name"], int(r["qty"]), int(r["amount"])] for r in top],
            "at": _dt.datetime.now().strftime("%H:%M:%S")}
