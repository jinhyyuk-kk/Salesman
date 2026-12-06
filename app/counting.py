"""카운팅 스타 밤하늘에 펄 (plugin "counting") — the POS becomes an
입장권 (entry ticket) POS. No tkinter here.

- When the plugin is unlocked the ticket mode is on (setting "ticket_mode",
  can be switched off in 설정). The first time, a 입장권 product (category
  입장권) is made so there is something to sell.
- Selling: every unit of a product in category 입장권 is one ticket. Before the
  sale is saved the cashier types a name for each ticket; the sale and its
  tickets are saved in ONE transaction (issue() is called inside it).
- A ticket gets the next number of the day (001번, 002번 …). Buying = the first
  입장. Later 입장 with the number (or the name) = 재입장. 나감 is optional
  (only for "지금 안에 몇 명").
- A ticket whose slip was canceled can no longer be used.
"""
from __future__ import annotations

import datetime as _dt

from . import models, plugins
from .db import transaction

TICKET_CATEGORY = "입장권"
NAME_MAX = 20


class CountError(Exception):
    """A problem with a simple Korean message."""


# ------------------------------------------------------------------ mode
def mode_on(conn) -> bool:
    """Is this POS an 입장권 POS now? (plugin unlocked and not switched off)"""
    return plugins.enabled("counting") and models.get_setting(conn, "ticket_mode", "1") != "0"


def set_mode(conn, on: bool) -> None:
    models.set_setting(conn, "ticket_mode", "1" if on else "0")
    if on:
        ensure_ticket_product(conn)


def ticket_ready(conn) -> bool:
    """True once the 입장권 product was set up (its price chosen)."""
    return models.get_setting(conn, "ticket_seeded", "") == "1"


def needs_price(conn) -> bool:
    """입장권 POS is on but its price was never chosen (ask before selling)."""
    return mode_on(conn) and not ticket_ready(conn)


def ensure_ticket_product(conn, price: int = 0) -> bool:
    """The first time the ticket mode is used: a 입장권 product at ``price``
    (the price the user chose; it can be changed later in F2 상품). Never again
    after that (a hidden one stays hidden). A 입장권 product that already
    exists is left as it is. Returns True when it was made now."""
    if ticket_ready(conn):
        return False
    price = models.parse_price(price)
    with transaction(conn):
        models.ensure_category(conn, TICKET_CATEGORY)
        have = conn.execute("SELECT 1 FROM products WHERE category = ? AND active = 1 AND is_set = 0",
                            (TICKET_CATEGORY,)).fetchone()
        made = False
        if have is None:
            name = "입장권"
            n = 2
            while conn.execute("SELECT 1 FROM products WHERE name = ?", (name,)).fetchone():
                name, n = f"입장권 {n}", n + 1
            models.add_product(conn, name, price, TICKET_CATEGORY, True)
            made = True
        models.set_setting(conn, "ticket_seeded", "1")
    return made


def ticket_price(conn) -> int | None:
    """Price of the (first) 입장권 product, None if there is none."""
    row = conn.execute("SELECT price FROM products WHERE category = ? AND active = 1 AND is_set = 0 "
                       "ORDER BY id LIMIT 1", (TICKET_CATEGORY,)).fetchone()
    return None if row is None else int(row[0])


def ticket_units(conn, lines) -> list[dict]:
    """One {"product_id", "product_name", "price"} per ticket in the cart lines
    (every unit of a 입장권 product; sets are never tickets)."""
    out = []
    for ln in lines:
        if getattr(ln, "is_set", False):
            continue
        row = conn.execute("SELECT category FROM products WHERE id = ?", (ln.product_id,)).fetchone()
        if row is not None and row[0] == TICKET_CATEGORY:
            out += [{"product_id": ln.product_id, "product_name": ln.name, "price": ln.unit_price}] * ln.qty
    return out


# ------------------------------------------------------------------ names
def clean_name(text: str, required: bool = False) -> str:
    name = " ".join(str(text or "").split())
    if required and not name:
        raise CountError("이름을 넣어 주세요.")
    if len(name) > NAME_MAX:
        raise CountError(f"이름은 {NAME_MAX}글자까지 넣을 수 있어요.")
    return name


def number_text(seq: int) -> str:
    return f"{seq:03d}번"


def hm(at: str) -> str:
    """'2026-12-06 14:05:09' -> '14시 05분'."""
    return f"{at[11:13]}시 {at[14:16]}분" if len(at) >= 16 else ""


def _now(now) -> _dt.datetime:
    return (now or _dt.datetime.now()).replace(microsecond=0)


# ------------------------------------------------------------------ write
def issue(conn, slip_id: int, units: list[dict], names: list[str],
          now: _dt.datetime | None = None) -> list[dict]:
    """Give the tickets of a sale their numbers (call inside the sale's
    transaction). Buying = the first 입장. Returns [{"id", "seq", "no", "name",
    "product"}]."""
    if len(units) != len(names):
        raise ValueError("one name per ticket")
    t = _now(now)
    day, at = t.date().isoformat(), t.isoformat(" ")
    out = []
    with transaction(conn):
        seq = conn.execute("SELECT COALESCE(MAX(seq), 0) FROM tickets WHERE day = ?", (day,)).fetchone()[0]
        for u, name in zip(units, names):
            seq += 1
            name = clean_name(name)
            tid = conn.execute(
                "INSERT INTO tickets (day, seq, name, slip_id, product_name, price, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (day, seq, name, slip_id, u["product_name"], int(u["price"]), at)).lastrowid
            conn.execute("INSERT INTO ticket_visits (ticket_id, kind, at) VALUES (?, 'in', ?)", (tid, at))
            out.append({"id": tid, "seq": seq, "no": number_text(seq), "name": name,
                        "product": u["product_name"]})
    return out


def _ticket(conn, ticket_id: int):
    row = conn.execute(
        "SELECT t.id, t.seq, t.name, t.day, COALESCE(s.canceled, 0) FROM tickets t "
        "LEFT JOIN slips s ON s.id = t.slip_id WHERE t.id = ?", (ticket_id,)).fetchone()
    if row is None:
        raise CountError("그 입장권을 찾을 수 없어요.")
    return row


def _state(conn, ticket_id: int) -> dict:
    r = conn.execute(
        "SELECT SUM(kind = 'in'), MAX(CASE WHEN kind = 'in' THEN at END), "
        "(SELECT kind FROM ticket_visits WHERE ticket_id = ? ORDER BY at DESC, id DESC LIMIT 1) "
        "FROM ticket_visits WHERE ticket_id = ?", (ticket_id, ticket_id)).fetchone()
    entries = int(r[0] or 0)
    return {"entries": entries, "reentries": max(0, entries - 1), "last_in": r[1] or "",
            "inside": r[2] == "in"}


def reenter(conn, ticket_id: int, now: _dt.datetime | None = None) -> dict:
    """One 재입장 with this ticket. Returns {"id", "no", "name", "reentries", "at", ...}."""
    t = _now(now)
    with transaction(conn):
        tid, seq, name, day, canceled = _ticket(conn, ticket_id)
        if canceled:
            raise CountError(f"{number_text(seq)} 입장권은 취소된 전표라서 쓸 수 없어요.")
        conn.execute("INSERT INTO ticket_visits (ticket_id, kind, at) VALUES (?, 'in', ?)",
                     (tid, t.isoformat(" ")))
        st = _state(conn, tid)
    return {"id": tid, "no": number_text(seq), "name": name, "at": t.isoformat(" "), **st}


def leave(conn, ticket_id: int, now: _dt.datetime | None = None) -> dict:
    t = _now(now)
    with transaction(conn):
        tid, seq, name, day, canceled = _ticket(conn, ticket_id)
        if not _state(conn, tid)["inside"]:
            raise CountError(f"{number_text(seq)} {name or ''} 님은 이미 나갔어요.".replace("  ", " "))
        conn.execute("INSERT INTO ticket_visits (ticket_id, kind, at) VALUES (?, 'out', ?)",
                     (tid, t.isoformat(" ")))
        st = _state(conn, tid)
    return {"id": tid, "no": number_text(seq), "name": name, "at": t.isoformat(" "), **st}


def rename(conn, ticket_id: int, name: str) -> str:
    name = clean_name(name)
    with transaction(conn):
        _ticket(conn, ticket_id)
        conn.execute("UPDATE tickets SET name = ? WHERE id = ?", (name, ticket_id))
    return name


# ------------------------------------------------------------------ read
def tickets(conn, day: str) -> list[dict]:
    """Every ticket of ``day``, newest number first."""
    rows = conn.execute(
        "SELECT t.id, t.seq, t.name, t.product_name, t.price, t.created_at, COALESCE(s.canceled, 0), "
        " (SELECT SUM(kind = 'in') FROM ticket_visits v WHERE v.ticket_id = t.id), "
        " (SELECT MAX(at) FROM ticket_visits v WHERE v.ticket_id = t.id AND kind = 'in'), "
        " (SELECT kind FROM ticket_visits v WHERE v.ticket_id = t.id ORDER BY at DESC, id DESC LIMIT 1), "
        " s.slip_no "
        "FROM tickets t LEFT JOIN slips s ON s.id = t.slip_id WHERE t.day = ? ORDER BY t.seq DESC",
        (day,)).fetchall()
    out = []
    for tid, seq, name, prod, price, created, canceled, entries, last_in, kind, slip_no in rows:
        entries = int(entries or 0)
        out.append({"id": tid, "seq": seq, "no": number_text(seq), "name": name, "product": prod,
                    "price": price, "bought": created, "canceled": bool(canceled), "entries": entries,
                    "reentries": max(0, entries - 1), "last_in": last_in or "",
                    "inside": kind == "in" and not canceled, "slip_no": slip_no or ""})
    return out


def find(conn, day: str, text: str) -> list[dict]:
    """Tickets of ``day`` by number ('12', '012', '012번') or by name (start of name)."""
    q = "".join(str(text or "").split()).rstrip("번")
    rows = tickets(conn, day)
    if q.isdigit():
        return [r for r in rows if r["seq"] == int(q)]
    q = " ".join(str(text or "").split())
    if not q:
        return []
    exact = [r for r in rows if r["name"] == q]
    return exact or [r for r in rows if r["name"].startswith(q)]


def history(conn, ticket_id: int) -> list[tuple[str, str]]:
    return [(k, a) for k, a in conn.execute(
        "SELECT kind, at FROM ticket_visits WHERE ticket_id = ? ORDER BY at, id", (ticket_id,))]


def summary(conn, day: str) -> dict:
    """{"tickets", "entries", "reentries", "inside"} of ``day`` (canceled tickets not counted)."""
    rows = [r for r in tickets(conn, day) if not r["canceled"]]
    return {"tickets": len(rows), "entries": sum(r["entries"] for r in rows),
            "reentries": sum(r["reentries"] for r in rows), "inside": sum(r["inside"] for r in rows)}
