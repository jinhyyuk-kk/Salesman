"""Sales aggregation. Everything is computed in SQL (SUM / COUNT / GROUP BY).

Canceled slips are always excluded. Dates are filtered with index-friendly
range comparisons on ``created_at`` (>= start AND < day after end).

Set views (§5-1):
- ``"set"``    : a set is counted as its own product ("세트 그대로")
- ``"unpack"`` : set lines are replaced by their parts and allocated amounts
                 ("구성품으로 풀기")
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field

VIEWS = ("set", "unpack")
WEEKDAYS = "월화수목금토일"


# ------------------------------------------------------------- periods ---

def today(now: _dt.date | None = None) -> tuple[_dt.date, _dt.date]:
    d = now or _dt.date.today()
    return d, d


def this_week(now: _dt.date | None = None) -> tuple[_dt.date, _dt.date]:
    d = now or _dt.date.today()
    start = d - _dt.timedelta(days=d.weekday())  # Monday
    return start, start + _dt.timedelta(days=6)


def this_month(now: _dt.date | None = None) -> tuple[_dt.date, _dt.date]:
    d = now or _dt.date.today()
    start = d.replace(day=1)
    nxt = (start + _dt.timedelta(days=32)).replace(day=1)
    return start, nxt - _dt.timedelta(days=1)


def range_args(start: _dt.date, end: _dt.date) -> tuple[str, str]:
    if end < start:
        start, end = end, start
    return (start.strftime("%Y-%m-%d 00:00:00"),
            (end + _dt.timedelta(days=1)).strftime("%Y-%m-%d 00:00:00"))


def period_text(start: _dt.date, end: _dt.date) -> str:
    def f(d):
        return f"{d:%Y-%m-%d}({WEEKDAYS[d.weekday()]})"
    return f(start) if start == end else f"{f(start)} ~ {f(end)}"


# canceled slips and slips that were given back completely are left out of every total;
# partly refunded slips count with what is left (total - refund_amount, qty - refund_qty).
_WHERE = "s.created_at >= ? AND s.created_at < ? AND s.canceled = 0 AND s.refunded = 0"
_NET = "(s.total - s.refund_amount)"


def _rows(conn, sql, args):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _add_share(rows, key="amount"):
    total = sum(r[key] for r in rows)
    for r in rows:
        r["share"] = (r[key] * 100.0 / total) if total else 0.0  # display only
    return rows


# --------------------------------------------------------------- views ---

def summary(conn, start, end) -> dict:
    a, b = range_args(start, end)
    r = conn.execute(f"SELECT COALESCE(SUM({_NET}),0) t, COUNT(*) n FROM slips s WHERE {_WHERE}",
                     (a, b)).fetchone()
    total, count = r["t"], r["n"]
    avg = (total + count // 2) // count if count else 0
    best = by_product(conn, start, end, "set", order="qty")
    return {"total": total, "count": count, "avg": avg,
            "best": best[0]["name"] if best else "-",
            "best_qty": best[0]["qty"] if best else 0}


def by_date(conn, start, end):
    a, b = range_args(start, end)
    return _add_share(_rows(conn, f"""
        SELECT substr(s.created_at,1,10) AS day, COUNT(*) AS count, SUM({_NET}) AS amount
        FROM slips s WHERE {_WHERE} GROUP BY day ORDER BY day""", (a, b)))


def by_payment(conn, start, end):
    a, b = range_args(start, end)
    return _add_share(_rows(conn, f"""
        SELECT s.pay_method AS name, COUNT(*) AS count, SUM({_NET}) AS amount
        FROM slips s WHERE {_WHERE} GROUP BY s.pay_method ORDER BY amount DESC, name""", (a, b)))


def by_hour(conn, start, end):
    a, b = range_args(start, end)
    return _add_share(_rows(conn, f"""
        SELECT CAST(substr(s.created_at,12,2) AS INTEGER) AS hour, COUNT(*) AS count,
               SUM({_NET}) AS amount
        FROM slips s WHERE {_WHERE} GROUP BY hour ORDER BY hour""", (a, b)))


def _lines_sql(view: str) -> str:
    """SQL yielding (name, pid, qty, amount) per sold line for the given set view."""
    if view == "set":
        return f"""
            SELECT i.product_name AS name, i.product_id AS pid, i.qty - i.refund_qty AS qty,
                   i.amount - i.refund_amount AS amount
            FROM slips s JOIN slip_items i ON i.slip_id = s.id WHERE {_WHERE} AND i.qty > i.refund_qty"""
    if view == "unpack":
        return f"""
            SELECT i.product_name AS name, i.product_id AS pid, i.qty - i.refund_qty AS qty,
                   i.amount - i.refund_amount AS amount
            FROM slips s JOIN slip_items i ON i.slip_id = s.id
            WHERE {_WHERE} AND i.is_set = 0 AND i.qty > i.refund_qty
            UNION ALL
            SELECT pt.product_name, pt.product_id, pt.qty - pt.refund_qty, pt.alloc_amount - pt.refund_amount
            FROM slips s JOIN slip_items i ON i.slip_id = s.id
                 JOIN slip_item_parts pt ON pt.slip_item_id = i.id
            WHERE {_WHERE} AND i.is_set = 1 AND pt.qty > pt.refund_qty"""
    raise ValueError(view)


def _nargs(view, a, b):
    return (a, b) if view == "set" else (a, b, a, b)


def by_product(conn, start, end, view: str = "set", order: str = "amount"):
    a, b = range_args(start, end)
    order_sql = "qty DESC, amount DESC, name" if order == "qty" else "amount DESC, qty DESC, name"
    return _add_share(_rows(conn, f"""
        SELECT x.name AS name, COALESCE(MAX(p.category), '기타') AS category,
               SUM(x.qty) AS qty, SUM(x.amount) AS amount
        FROM ({_lines_sql(view)}) x LEFT JOIN products p ON p.id = x.pid
        GROUP BY x.name ORDER BY {order_sql}""", _nargs(view, a, b)))


def by_category(conn, start, end, view: str = "set"):
    a, b = range_args(start, end)
    return _add_share(_rows(conn, f"""
        SELECT COALESCE(p.category, '기타') AS name, SUM(x.qty) AS qty, SUM(x.amount) AS amount
        FROM ({_lines_sql(view)}) x LEFT JOIN products p ON p.id = x.pid
        GROUP BY COALESCE(p.category, '기타') ORDER BY amount DESC, name""", _nargs(view, a, b)))


def by_set(conn, start, end):
    a, b = range_args(start, end)
    return _add_share(_rows(conn, f"""
        SELECT i.product_name AS name, SUM(i.qty - i.refund_qty) AS qty,
               SUM(i.amount - i.refund_amount) AS amount
        FROM slips s JOIN slip_items i ON i.slip_id = s.id
        WHERE {_WHERE} AND i.is_set = 1 AND i.qty > i.refund_qty
        GROUP BY i.product_name ORDER BY amount DESC, name""", (a, b)))


def compute_all(conn, start, end) -> dict:
    """Everything the tab can show, both set views (runs in the worker)."""
    return {
        "summary": summary(conn, start, end),
        "date": by_date(conn, start, end),
        "product:set": by_product(conn, start, end, "set"),
        "product:unpack": by_product(conn, start, end, "unpack"),
        "category:set": by_category(conn, start, end, "set"),
        "category:unpack": by_category(conn, start, end, "unpack"),
        "payment": by_payment(conn, start, end),
        "hour": by_hour(conn, start, end),
        "set": by_set(conn, start, end),
    }


# ------------------------------------------------------ detail (export) ---

def slips_in_range(conn, start, end):
    a, b = range_args(start, end)
    return _rows(conn, f"""SELECT s.id, s.slip_no, s.created_at, s.pay_method, {_NET} AS total,
               s.memo, s.discount, s.refund_amount
        FROM slips s WHERE {_WHERE} ORDER BY s.created_at, s.id""", (a, b))


def items_in_range(conn, start, end):
    """Item lines with set parts: list of dicts (slip_no, created_at, name,
    unit_price, qty, amount, is_set, parts=[{name, qty, alloc_amount}])."""
    a, b = range_args(start, end)
    items = _rows(conn, f"""
        SELECT i.id, s.slip_no, s.created_at, i.product_name AS name, i.unit_price,
               i.qty - i.refund_qty AS qty, i.amount - i.refund_amount AS amount, i.is_set
        FROM slips s JOIN slip_items i ON i.slip_id = s.id WHERE {_WHERE} AND i.qty > i.refund_qty
        ORDER BY s.created_at, s.id, i.id""", (a, b))
    parts: dict[int, list] = {}
    for r in conn.execute(f"""
        SELECT pt.slip_item_id, pt.product_name AS name, pt.qty - pt.refund_qty AS qty,
               pt.alloc_amount - pt.refund_amount AS alloc_amount
        FROM slips s JOIN slip_items i ON i.slip_id = s.id
             JOIN slip_item_parts pt ON pt.slip_item_id = i.id
        WHERE {_WHERE} AND i.is_set = 1 AND pt.qty > pt.refund_qty ORDER BY pt.id""", (a, b)):
        parts.setdefault(r["slip_item_id"], []).append(
            {"name": r["name"], "qty": r["qty"], "alloc_amount": r["alloc_amount"]})
    for it in items:
        it["parts"] = parts.get(it["id"], [])
    return items


@dataclass
class Report:
    shop: str
    start: _dt.date
    end: _dt.date
    summary: dict
    by_date: list
    by_product: list          # set view
    by_component: list        # unpacked view
    by_set: list
    by_payment: list
    by_category: list = field(default_factory=list)
    by_hour: list = field(default_factory=list)
    slips: list = field(default_factory=list)
    items: list = field(default_factory=list)
    created: _dt.datetime = field(default_factory=_dt.datetime.now)

    @property
    def period(self) -> str:
        return period_text(self.start, self.end)


def build_report(conn, start, end, shop: str, with_detail: bool = True) -> Report:
    return Report(
        shop=shop, start=start, end=end,
        summary=summary(conn, start, end),
        by_date=by_date(conn, start, end),
        by_product=by_product(conn, start, end, "set"),
        by_component=by_product(conn, start, end, "unpack"),
        by_set=by_set(conn, start, end),
        by_payment=by_payment(conn, start, end),
        by_category=by_category(conn, start, end, "set"),
        by_hour=by_hour(conn, start, end),
        slips=slips_in_range(conn, start, end) if with_detail else [],
        items=items_in_range(conn, start, end) if with_detail else [],
    )
