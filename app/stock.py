"""Kitchen stock alerts (재고 부족 / 소진 위험) — pure Python, no tkinter.

The kitchen laptop marks a menu "재고 부족" (low: only a few left) or
"다 떨어짐" (out: none left), or "다시 있음" to take the mark away. The cashier
laptop saves the marks (setting ``stock_alerts``), pops up an alert and shows
other menus to recommend to the customer instead. The marks are copied to 계산
laptops with the menu.

The alert names normal menus (not sets); a set that holds a marked menu is
treated as marked too, so it is never recommended while the menu is out.
"""
from __future__ import annotations

import datetime as _dt
import json

LEVELS = ("low", "out")
LEVEL_NAMES = {"low": "재고 부족", "out": "다 떨어짐", "": "다시 있음"}
SUGGEST_MAX = 3


def level_name(level: str) -> str:
    return LEVEL_NAMES.get(level or "", LEVEL_NAMES[""])


def alerts(conn) -> dict[int, dict]:
    """{product id: {"level": "low"|"out", "at": "HH:MM", "from": kitchen name}}."""
    from . import models
    try:
        raw = json.loads(models.get_setting(conn, "stock_alerts") or "{}")
    except ValueError:
        raw = {}
    out = {}
    for k, v in (raw.items() if isinstance(raw, dict) else []):
        if str(k).isdigit() and isinstance(v, dict) and v.get("level") in LEVELS:
            out[int(k)] = {"level": v["level"], "at": str(v.get("at") or "")[:5],
                           "from": str(v.get("from") or "")[:40]}
    return out


def _save(conn, data: dict[int, dict]) -> None:
    from . import db, models
    with db.transaction(conn):
        models.set_setting(conn, "stock_alerts",
                           json.dumps({str(k): v for k, v in sorted(data.items())}, ensure_ascii=False))


def set_level(conn, pid: int, level: str, who: str = "", now: _dt.datetime | None = None) -> bool:
    """Mark a normal menu low / out, or clear it with level "". True if something changed."""
    from . import models
    level = level if level in LEVELS else ""
    p = models.get_product(conn, int(pid))
    if p is None or p["is_set"]:
        return False
    data = alerts(conn)
    old = data.get(p["id"], {}).get("level", "")
    if old == level:
        return False
    if level:
        data[p["id"]] = {"level": level, "at": (now or _dt.datetime.now()).strftime("%H:%M"),
                         "from": str(who or "")[:40]}
    else:
        data.pop(p["id"], None)
    _save(conn, data)
    return True


def clear_all(conn) -> None:
    _save(conn, {})


def marked(conn) -> dict[int, str]:
    """{product id: level} for every active menu that is marked, sets included.
    A set is "out" when a fixed menu in it is out, or every menu of a choice
    slot is out (nothing left to pick); it is "low" when some menu in it is
    marked but the set can still be made (e.g. 콜라 out, 사이다 still there)."""
    data = {pid: a["level"] for pid, a in alerts(conn).items()}
    if not data:
        return {}
    out = dict(data)
    slots: dict[tuple[int, int], list[str]] = {}
    for r in conn.execute("SELECT si.set_id, si.slot, si.product_id FROM set_items si "
                          "JOIN products p ON p.id = si.set_id "
                          "JOIN products c ON c.id = si.product_id "
                          "WHERE p.active = 1 AND c.active = 1"):
        slots.setdefault((r["set_id"], r["slot"]), []).append(data.get(r["product_id"], ""))
    for (set_id, _), levels in slots.items():
        if all(lv == "out" for lv in levels):
            lv = "out"
        elif any(levels):
            lv = "low"
        else:
            continue
        if out.get(set_id) != "out":
            out[set_id] = lv
    return out


def out_parts(conn, set_id: int, choices=None) -> list[str]:
    """Names of the menus that would go into this set (fixed ones + the picks)
    that the kitchen marked "다 떨어짐"."""
    from . import models
    data = {pid: a["level"] for pid, a in alerts(conn).items()}
    if not data:
        return []
    try:
        picked = models.resolve_choices(conn, set_id, choices)
    except models.UserError:
        return []                      # the cart says what is wrong with the picks
    return [row["name"] for _, row in picked if data.get(row["product_id"]) == "out"]


def suggest(conn, pid: int, limit: int = SUGGEST_MAX) -> list[dict]:
    """Other menus to recommend instead of ``pid``: active, not marked, not a set
    that holds ``pid``. Same category first, then the closest price."""
    from . import models
    p = models.get_product(conn, int(pid))
    if p is None:
        return []
    bad = marked(conn)
    rows = [r for r in models.list_products(conn) if r["id"] != p["id"] and r["id"] not in bad]
    rows.sort(key=lambda r: (r["category"] != p["category"], bool(r["is_set"]) != bool(p["is_set"]),
                             abs(r["price"] - p["price"]), r["id"]))
    return [{"id": r["id"], "name": r["name"], "price": r["price"], "is_set": bool(r["is_set"])}
            for r in rows[:limit]]


def apply_request(conn, req: dict) -> dict | None:
    """A kitchen request {"pid", "level", "from"}. Returns the alert to show
    {"pid", "name", "level", "from", "sets", "suggest"} or None (no change / bad)."""
    try:
        pid = int(req.get("pid"))
    except (TypeError, ValueError):
        return None
    level = req.get("level") if req.get("level") in LEVELS else ""
    who = str(req.get("from") or "")[:40]
    if not set_level(conn, pid, level, who):
        return None
    return describe(conn, pid, level, who)


def describe(conn, pid: int, level: str, who: str = "") -> dict | None:
    from . import models
    p = models.get_product(conn, int(pid))
    if p is None:
        return None
    sets = [r["name"] for r in conn.execute(
        "SELECT DISTINCT p.name FROM set_items si JOIN products p ON p.id = si.set_id "
        "WHERE si.product_id = ? AND p.active = 1 ORDER BY p.id", (p["id"],))]
    return {"pid": p["id"], "name": p["name"], "level": level, "from": who, "sets": sets,
            "suggest": suggest(conn, p["id"]) if level else []}


def alert_text(a: dict) -> tuple[str, str]:
    """(title, body) of the cashier's pop-up, in simple Korean."""
    who = f"{a['from']}에서 " if a.get("from") else "주방에서 "
    if not a.get("level"):
        return f"{a['name']} 다시 있어요", f"{who}'{a['name']}' 메뉴가 다시 들어왔다고 했어요."
    if a["level"] == "out":
        title = f"{a['name']} 다 떨어졌어요!"
        body = f"{who}'{a['name']}' 메뉴가 다 떨어졌다고 했어요."
    else:
        title = f"{a['name']} 재고 부족!"
        body = f"{who}'{a['name']}' 메뉴가 얼마 안 남았다고 했어요."
    if a.get("sets"):
        body += "\n이 메뉴가 든 세트: " + ", ".join(a["sets"][:4])
    if a.get("suggest"):
        body += "\n\n손님께 다른 메뉴를 추천해 주세요:\n" + "\n".join(
            f"· {s['name']} ({s['price']:,}원)" for s in a["suggest"])
    else:
        body += "\n\n손님께 다른 메뉴를 추천해 주세요."
    return title, body


def kitchen_menu(conn) -> list[list]:
    """For the kitchen laptop: [[id, name, category, level], ...] of active normal menus."""
    from . import models
    data = alerts(conn)
    return [[r["id"], r["name"], r["category"], data.get(r["id"], {}).get("level", "")]
            for r in models.list_products(conn, kind="normal")]
