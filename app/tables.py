"""Table numbers (테이블 1~8번) instead of order numbers. Pure Python, no tkinter.

When the mode is on, each sale takes a free table and that table becomes
"사용 중". Staff free it again (on the cashier or the table-manager laptop)
when the guests leave, and it goes back into the rotation. The next table is
picked round-robin after the last one given out, so a table that was just
freed gets a little time before it is used again.
"""
from __future__ import annotations

import datetime as _dt

from . import models
from .db import transaction

COUNT = 8
MANUAL = ""          # slip_no of a table marked busy by hand


def is_on(conn) -> bool:
    """Table-number mode: switched on and the 'tables' plugin unlocked."""
    from . import plugins
    return models.get_setting(conn, "table_on", "0") == "1" and plugins.enabled("tables")


def set_on(conn, on: bool) -> None:
    models.set_setting(conn, "table_on", "1" if on else "0")


def _ensure(conn) -> None:
    have = conn.execute("SELECT COUNT(*) FROM dining_tables").fetchone()[0]
    if have < COUNT:
        with transaction(conn):
            conn.executemany("INSERT OR IGNORE INTO dining_tables(no) VALUES (?)",
                             [(n,) for n in range(1, COUNT + 1)])


def states(conn) -> list[dict]:
    """[{no, busy, slip_no, since, order}] for tables 1..COUNT."""
    _ensure(conn)
    out = []
    for r in conn.execute("SELECT no, slip_no, since FROM dining_tables WHERE no BETWEEN 1 AND ? ORDER BY no",
                          (COUNT,)):
        slip = r["slip_no"]
        out.append({"no": r["no"], "busy": slip is not None, "slip_no": slip or "",
                    "since": r["since"] or "", "order": models.order_number(slip) if slip else 0})
    return out


def free_count(conn) -> int:
    return sum(1 for t in states(conn) if not t["busy"])


def next_free(conn) -> int | None:
    """The table the next sale gets (round-robin after the last one), or None if all are busy."""
    free = [t["no"] for t in states(conn) if not t["busy"]]
    if not free:
        return None
    try:
        last = int(models.get_setting(conn, "table_last", "0") or 0)
    except ValueError:
        last = 0
    after = [n for n in free if n > last]
    return (after or free)[0]


def _now(now=None) -> str:
    return (now or _dt.datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def take(conn, no: int, slip_no: str, now=None) -> None:
    """Give table ``no`` to a slip. Call inside the slip's transaction."""
    _ensure(conn)
    cur = conn.execute("UPDATE dining_tables SET slip_no = ?, since = ? WHERE no = ? AND slip_no IS NULL",
                       (slip_no, _now(now), int(no)))
    if cur.rowcount != 1:
        raise models.UserError(f"{no}번 테이블은 지금 사용 중이에요. 다시 해 주세요.")
    conn.execute("INSERT INTO settings(key, value) VALUES ('table_last', ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(int(no)),))


def free(conn, no: int, slip_no: str | None = None) -> bool:
    """Make a table free again. With ``slip_no`` only if that slip still holds it
    (a late repeat of an old request never frees a table given to a new guest).
    Returns True if something changed."""
    _ensure(conn)
    with transaction(conn):
        if slip_no is None:
            cur = conn.execute("UPDATE dining_tables SET slip_no = NULL, since = NULL "
                               "WHERE no = ? AND slip_no IS NOT NULL", (int(no),))
        else:
            cur = conn.execute("UPDATE dining_tables SET slip_no = NULL, since = NULL "
                               "WHERE no = ? AND slip_no = ?", (int(no), str(slip_no)))
    return cur.rowcount == 1


def mark_busy(conn, no: int, now=None) -> bool:
    """Mark a free table busy by hand (guests sat down without a new sale)."""
    _ensure(conn)
    with transaction(conn):
        cur = conn.execute("UPDATE dining_tables SET slip_no = ?, since = ? WHERE no = ? AND slip_no IS NULL",
                           (MANUAL, _now(now), int(no)))
    return cur.rowcount == 1


def free_slip(conn, slip_no: str) -> None:
    """A canceled slip gives its table back (inside the cancel transaction)."""
    conn.execute("UPDATE dining_tables SET slip_no = NULL, since = NULL WHERE slip_no = ? AND slip_no != ''",
                 (slip_no,))


def apply_request(conn, req: dict) -> bool:
    """A tap from the table-manager laptop: {"no": 3, "want": "free"|"busy", "slip": "..."}."""
    try:
        no = int(req.get("no"))
    except (TypeError, ValueError):
        return False
    if not 1 <= no <= COUNT:
        return False
    if req.get("want") == "free":
        return free(conn, no, str(req.get("slip") if req.get("slip") is not None else ""))
    if req.get("want") == "busy":
        return mark_busy(conn, no)
    return False


ITEM_LINES = 5        # lines per order sent over the network
NAME_CHARS = 14


def items_of(conn, slip_no: str, limit: int = ITEM_LINES) -> list[list]:
    """What a slip ordered: [[name, qty, 'part, part'], ...] (short, for screens).
    A last line ["외 N개", 0, ""] says how many more there are."""
    rows = conn.execute(
        "SELECT i.id, i.product_name, i.qty, i.is_set FROM slip_items i JOIN slips s ON s.id = i.slip_id "
        "WHERE s.slip_no = ? ORDER BY i.id", (slip_no,)).fetchall()
    out = []
    for r in rows[:limit]:
        parts = ""
        if r["is_set"]:
            names = [p["product_name"] for p in conn.execute(
                "SELECT product_name FROM slip_item_parts WHERE slip_item_id = ? ORDER BY id", (r["id"],))]
            parts = ", ".join(n[:NAME_CHARS] for n in names[:4])
        out.append([r["product_name"][:NAME_CHARS], r["qty"], parts])
    if len(rows) > limit:
        out.append([f"외 {len(rows) - limit}개", 0, ""])
    return out


def recent_orders(conn, n: int = 8, now=None) -> list[list]:
    """Today's newest sales for the kitchen laptop, oldest first:
    [[slip_no, order no, table no (0 = none), 'HH:MM', items], ...]."""
    day = (now or _dt.datetime.now()).strftime("%Y%m%d")
    rows = conn.execute(
        "SELECT slip_no, created_at, table_no FROM slips WHERE slip_no >= ? AND slip_no < ? AND canceled = 0 "
        "ORDER BY id DESC LIMIT ?", (day + "-", day + "-~", n)).fetchall()
    return [[r["slip_no"], models.order_number(r["slip_no"]), r["table_no"] or 0, (r["created_at"] or "")[11:16],
             items_of(conn, r["slip_no"])] for r in reversed(rows)]


def wire(conn, pics: dict | None = None, names: dict | None = None) -> list[list]:
    """Small list for the network:
    [[no, busy, order, 'HH:MM', slip_no, picture id, items, character name], ...]."""
    pics, names = pics or {}, names or {}
    return [[t["no"], 1 if t["busy"] else 0, t["order"], t["since"][11:16], t["slip_no"],
             pics.get(t["no"], ""), items_of(conn, t["slip_no"]) if t["slip_no"] else [],
             names.get(t["no"], "")]
            for t in states(conn)]


def congestion(conn, now=None) -> dict:
    """How busy the shop is right now, for the cashier's second screen.
    {"busy", "free", "count", "recent" (orders in the last 10 min), "oldest" (minutes
    the longest table has been taken, or 0), "oldest_no", "level", "advice"}."""
    now = now or _dt.datetime.now()
    st = states(conn)
    busy = [t for t in st if t["busy"]]
    since = (now - _dt.timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    recent = conn.execute("SELECT COUNT(*) FROM slips WHERE created_at >= ? AND created_at <= ? AND canceled = 0",
                          (since, now.strftime("%Y-%m-%d %H:%M:%S"))).fetchone()[0]
    oldest, oldest_no = 0, 0
    for t in busy:
        try:
            mins = int((now - _dt.datetime.strptime(t["since"], "%Y-%m-%d %H:%M:%S")).total_seconds() // 60)
        except (ValueError, TypeError):
            continue
        if mins > oldest:
            oldest, oldest_no = mins, t["no"]
    free = len(st) - len(busy)
    if free == 0:
        level, advice = "꽉 참", "빈 테이블이 없어요. 포장을 권하거나, 오래 앉은 테이블을 확인해 주세요."
    elif free <= 2 or recent >= 8:
        level, advice = "혼잡", "곧 꽉 차요. 다 먹은 테이블은 바로 비워 주세요."
    elif len(busy) >= len(st) // 2 or recent >= 4:
        level, advice = "보통", "손님이 꾸준히 와요."
    else:
        level, advice = "여유", "자리가 넉넉해요."
    return {"busy": len(busy), "free": free, "count": len(st), "recent": recent, "oldest": oldest,
            "oldest_no": oldest_no, "level": level, "advice": advice}
