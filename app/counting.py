"""카운팅 스타 밤하늘에 펄 (plugin "counting") — who came in, at what time,
and how many times they came back in (재입장). No tkinter here.

Works on its own: nothing to do with selling or table numbers.
- enter(name): one 입장. The first one of the day is 첫 입장, every later
  one is a 재입장.
- leave(name): one 나감 (optional; only used for "지금 안에 몇 명").
- Saved at once (one small transaction per tap), so nothing is lost when the
  computer turns off. A day is the local date of the tap.
"""
from __future__ import annotations

import datetime as _dt

from .db import transaction

NAME_MAX = 20


class CountError(Exception):
    """A problem with a simple Korean message."""


def clean_name(text: str) -> str:
    name = " ".join(str(text or "").split())
    if not name:
        raise CountError("이름이나 번호를 넣어 주세요.")
    if len(name) > NAME_MAX:
        raise CountError(f"이름은 {NAME_MAX}글자까지 넣을 수 있어요.")
    return name


def _now(now: _dt.datetime | None) -> _dt.datetime:
    return (now or _dt.datetime.now()).replace(microsecond=0)


def _person(conn, day: str, name: str, create: bool):
    row = conn.execute("SELECT id FROM count_people WHERE day = ? AND name = ?", (day, name)).fetchone()
    if row is not None:
        return row[0]
    if not create:
        return None
    return conn.execute("INSERT INTO count_people (day, name) VALUES (?, ?)", (day, name)).lastrowid


def _state(conn, pid: int) -> dict:
    r = conn.execute(
        "SELECT SUM(kind = 'in'), MIN(CASE WHEN kind = 'in' THEN at END), "
        "MAX(CASE WHEN kind = 'in' THEN at END), "
        "(SELECT kind FROM count_visits WHERE person_id = ? ORDER BY at DESC, id DESC LIMIT 1) "
        "FROM count_visits WHERE person_id = ?", (pid, pid)).fetchone()
    entries = int(r[0] or 0)
    return {"entries": entries, "reentries": max(0, entries - 1), "first_in": r[1] or "",
            "last_in": r[2] or "", "inside": r[3] == "in"}


def enter(conn, name: str, now: _dt.datetime | None = None) -> dict:
    """One 입장. Returns {"name", "entries", "reentries", "first_in", "last_in",
    "inside", "at", "first"} (first: the first 입장 today)."""
    name = clean_name(name)
    t = _now(now)
    with transaction(conn):
        pid = _person(conn, t.date().isoformat(), name, True)
        conn.execute("INSERT INTO count_visits (person_id, kind, at) VALUES (?, 'in', ?)",
                     (pid, t.isoformat(" ")))
        st = _state(conn, pid)
    return {"name": name, "at": t.isoformat(" "), "first": st["entries"] == 1, **st}


def leave(conn, name: str, now: _dt.datetime | None = None) -> dict:
    """One 나감 (only for someone who came in today)."""
    name = clean_name(name)
    t = _now(now)
    with transaction(conn):
        pid = _person(conn, t.date().isoformat(), name, False)
        if pid is None:
            raise CountError(f"'{name}' 님은 오늘 들어온 기록이 없어요.")
        if not _state(conn, pid)["inside"]:
            raise CountError(f"'{name}' 님은 이미 나갔어요.")
        conn.execute("INSERT INTO count_visits (person_id, kind, at) VALUES (?, 'out', ?)",
                     (pid, t.isoformat(" ")))
        st = _state(conn, pid)
    return {"name": name, "at": t.isoformat(" "), **st}


def people(conn, day: str) -> list[dict]:
    """Everyone of ``day`` (newest 입장 first): name, first_in, last_in, entries,
    reentries, inside."""
    rows = conn.execute(
        "SELECT p.id, p.name, "
        " SUM(v.kind = 'in'), MIN(CASE WHEN v.kind = 'in' THEN v.at END), "
        " MAX(CASE WHEN v.kind = 'in' THEN v.at END), "
        " (SELECT kind FROM count_visits WHERE person_id = p.id ORDER BY at DESC, id DESC LIMIT 1) "
        "FROM count_people p JOIN count_visits v ON v.person_id = p.id "
        "WHERE p.day = ? GROUP BY p.id ORDER BY MAX(v.at) DESC, p.id DESC", (day,)).fetchall()
    out = []
    for pid, name, entries, first, last, kind in rows:
        entries = int(entries or 0)
        out.append({"id": pid, "name": name, "entries": entries, "reentries": max(0, entries - 1),
                    "first_in": first or "", "last_in": last or "", "inside": kind == "in"})
    return out


def history(conn, person_id: int) -> list[tuple[str, str]]:
    """[(kind, at)] of one person, oldest first."""
    return [(k, a) for k, a in conn.execute(
        "SELECT kind, at FROM count_visits WHERE person_id = ? ORDER BY at, id", (person_id,))]


def summary(conn, day: str) -> dict:
    """{"people", "entries", "reentries", "inside"} for ``day``."""
    rows = people(conn, day)
    return {"people": len(rows), "entries": sum(r["entries"] for r in rows),
            "reentries": sum(r["reentries"] for r in rows), "inside": sum(r["inside"] for r in rows)}


def names(conn, day: str, prefix: str = "", limit: int = 8) -> list[str]:
    """Names of ``day`` that start with ``prefix`` (to tap instead of typing again)."""
    like = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    return [r[0] for r in conn.execute(
        "SELECT name FROM count_people WHERE day = ? AND name LIKE ? ESCAPE '\\' ORDER BY name LIMIT ?",
        (day, like, limit))]


def hm(at: str) -> str:
    """'2026-12-06 14:05:09' -> '14시 05분'."""
    return f"{at[11:13]}시 {at[14:16]}분" if len(at) >= 16 else ""
