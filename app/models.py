"""Products, set menus, slips and settings.

All money values are integers (KRW). Every function takes an open connection
(see :mod:`app.db`). Errors meant for the user are raised as
:class:`UserError` with a short Korean message.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import hmac
import os
import re
import sqlite3

from .db import transaction

PAY_METHODS = ("현금", "카드", "계좌이체")
DEFAULT_CATEGORY = "기타"
SET_CATEGORY = "세트"


class UserError(Exception):
    """An error whose message is plain Korean and safe to show to the user."""


# ------------------------------------------------------------- helpers ---

def won(n: int) -> str:
    """12500 -> '12,500원'"""
    return f"{int(n):,}원"


_PRICE_RE = re.compile(r"^\d+$")


def parse_price(value) -> int:
    """Turn user input into a whole number of won >= 0.

    Accepts 1500, '1500', '1,500', '1500원', ' 1,500 원 ', 1500.0.
    Rejects 1500.5, negatives, text, empty, booleans. Raises ValueError.
    """
    if value is None or isinstance(value, bool):
        raise ValueError("empty")
    if isinstance(value, int):
        if value < 0:
            raise ValueError("negative")
        return value
    if isinstance(value, float):
        if value != value or value < 0 or not value.is_integer():
            raise ValueError("not whole")
        return int(value)
    s = str(value).strip().replace(",", "").replace(" ", "")
    if s.endswith("원"):
        s = s[:-1]
    if s.endswith(".0"):
        s = s[:-2]
    if not _PRICE_RE.match(s):
        raise ValueError("not a number")
    return int(s)


def _clean_name(name) -> str:
    return " ".join(str(name or "").split())


def _clean_category(cat, default=DEFAULT_CATEGORY) -> str:
    c = " ".join(str(cat or "").split())
    return c or default


def _check_price(price) -> int:
    try:
        return parse_price(price)
    except ValueError:
        raise UserError("가격에는 0 이상 숫자만 넣어 주세요. (예: 1500)") from None


def _check_name(conn, name, exclude_id=None) -> str:
    name = _clean_name(name)
    if not name:
        raise UserError("상품 이름을 넣어 주세요.")
    if len(name) > 40:
        raise UserError("이름이 너무 길어요. 40글자까지 쓸 수 있어요.")
    row = conn.execute("SELECT id FROM products WHERE name = ?", (name,)).fetchone()
    if row and row["id"] != exclude_id:
        raise UserError(f"'{name}' 은(는) 이미 있는 이름이에요. 다른 이름을 써 주세요.")
    return name


def _next_quick_order(conn) -> int:
    return conn.execute("SELECT COALESCE(MAX(quick_order), 0) + 1 FROM products").fetchone()[0]


# ------------------------------------------------------------ products ---

def get_product(conn, product_id: int):
    return conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()


def get_product_by_name(conn, name: str):
    return conn.execute("SELECT * FROM products WHERE name = ?", (_clean_name(name),)).fetchone()


def list_products(conn, include_hidden: bool = False, kind: str = "all"):
    """kind: 'all' | 'normal' | 'set'"""
    where = []
    if not include_hidden:
        where.append("active = 1")
    if kind == "normal":
        where.append("is_set = 0")
    elif kind == "set":
        where.append("is_set = 1")
    sql = "SELECT * FROM products"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY active DESC, is_set, quick_order, id"
    return conn.execute(sql).fetchall()


def quick_products(conn):
    return conn.execute(
        "SELECT * FROM products WHERE active = 1 AND is_quick = 1 ORDER BY quick_order, id"
    ).fetchall()


def categories(conn) -> list[str]:
    rows = conn.execute(
        "SELECT category, MIN(is_set) s, MIN(quick_order) q FROM products WHERE active = 1 "
        "GROUP BY category ORDER BY s, q"
    ).fetchall()
    return [r["category"] for r in rows]


def add_product(conn, name, price, category=DEFAULT_CATEGORY, is_quick=True) -> int:
    with transaction(conn):
        name = _check_name(conn, name)
        price = _check_price(price)
        cur = conn.execute(
            "INSERT INTO products(name, price, category, is_set, is_quick, quick_order) "
            "VALUES (?,?,?,?,?,?)",
            (name, price, _clean_category(category), 0, 1 if is_quick else 0,
             _next_quick_order(conn)),
        )
        return cur.lastrowid


def update_product(conn, product_id, name, price, category=DEFAULT_CATEGORY, is_quick=True) -> None:
    with transaction(conn):
        p = get_product(conn, product_id)
        if p is None:
            raise UserError("고칠 상품을 찾을 수 없어요.")
        if p["is_set"]:
            raise UserError("세트는 '세트 메뉴' 화면에서 고쳐 주세요.")
        name = _check_name(conn, name, exclude_id=product_id)
        price = _check_price(price)
        conn.execute(
            "UPDATE products SET name=?, price=?, category=?, is_quick=? WHERE id=?",
            (name, price, _clean_category(category), 1 if is_quick else 0, product_id),
        )


def sets_containing(conn, product_id: int, active_only: bool = True):
    sql = ("SELECT p.* FROM set_items si JOIN products p ON p.id = si.set_id "
           "WHERE si.product_id = ?")
    if active_only:
        sql += " AND p.active = 1"
    return conn.execute(sql + " ORDER BY p.id", (product_id,)).fetchall()


def hide_product(conn, product_id: int) -> list[str]:
    """Hide a product (active=0). Active sets that contain it are hidden too.

    Returns the names of the sets that were hidden along with it. The UI asks
    for confirmation first using :func:`sets_containing`.
    """
    with transaction(conn):
        if get_product(conn, product_id) is None:
            raise UserError("숨길 상품을 찾을 수 없어요.")
        sets = sets_containing(conn, product_id)
        conn.execute("UPDATE products SET active = 0 WHERE id = ?", (product_id,))
        for s in sets:
            conn.execute("UPDATE products SET active = 0 WHERE id = ?", (s["id"],))
        return [s["name"] for s in sets]


def show_product(conn, product_id: int) -> None:
    with transaction(conn):
        p = get_product(conn, product_id)
        if p is None:
            raise UserError("상품을 찾을 수 없어요.")
        if p["is_set"]:
            hidden = conn.execute(
                "SELECT p.name FROM set_items si JOIN products p ON p.id = si.product_id "
                "WHERE si.set_id = ? AND p.active = 0", (product_id,)).fetchall()
            if hidden:
                names = ", ".join(r["name"] for r in hidden)
                raise UserError(f"이 세트에 숨긴 상품({names})이 들어 있어요. "
                                "먼저 그 상품을 다시 보이게 해 주세요.")
        conn.execute("UPDATE products SET active = 1 WHERE id = ?", (product_id,))


def move_quick(conn, product_id: int, direction: int) -> bool:
    """Move a quick button up (-1) or down (+1). Returns True if it moved."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM products WHERE active = 1 AND is_quick = 1 ORDER BY quick_order, id"
        ).fetchall()
        ids = [r["id"] for r in rows]
        if product_id not in ids:
            return False
        i = ids.index(product_id)
        j = i + (1 if direction > 0 else -1)
        if j < 0 or j >= len(ids):
            return False
        ids[i], ids[j] = ids[j], ids[i]
        for order, pid in enumerate(ids, start=1):
            conn.execute("UPDATE products SET quick_order = ? WHERE id = ?", (order, pid))
        return True


# ----------------------------------------------------------- set menus ---

def get_set_items(conn, set_id: int):
    """Components of a set: rows with product_id, name, price, qty, active."""
    return conn.execute(
        "SELECT si.product_id, p.name, p.price, p.category, p.active, si.qty "
        "FROM set_items si JOIN products p ON p.id = si.product_id "
        "WHERE si.set_id = ? ORDER BY si.rowid", (set_id,)).fetchall()


def regular_total(conn, components) -> int:
    """Sum of component regular prices × qty. components: [(product_id, qty)]"""
    total = 0
    for pid, qty in components:
        p = get_product(conn, pid)
        if p is not None:
            total += p["price"] * int(qty)
    return total


def set_discount_text(regular: int, set_price: int) -> str:
    diff = regular - set_price
    if diff > 0:
        return f"정가 합계 {won(regular)} → 세트 {won(set_price)} ({won(diff)} 할인)"
    if diff == 0:
        return f"정가 합계 {won(regular)} → 세트 {won(set_price)} (할인 없음)"
    return f"정가 합계 {won(regular)} → 세트 {won(set_price)} (정가보다 {won(-diff)} 비싸요)"


def _check_components(conn, components) -> list[tuple[int, int]]:
    merged: dict[int, int] = {}
    order: list[int] = []
    for pid, qty in components:
        try:
            qty = int(qty)
        except (TypeError, ValueError):
            raise UserError("수량은 1 이상 숫자로 넣어 주세요.") from None
        if qty <= 0:
            raise UserError("수량은 1 이상 숫자로 넣어 주세요.")
        p = get_product(conn, pid)
        if p is None:
            raise UserError("구성품을 찾을 수 없어요.")
        if p["is_set"]:
            raise UserError("세트 안에 다른 세트는 넣을 수 없어요.")
        if not p["active"]:
            raise UserError(f"'{p['name']}' 은(는) 숨긴 상품이라 세트에 넣을 수 없어요.")
        if pid not in merged:
            order.append(pid)
            merged[pid] = 0
        merged[pid] += qty
    if sum(merged.values()) < 2:
        raise UserError("세트에는 상품이 2개 이상 들어가야 해요.")
    return [(pid, merged[pid]) for pid in order]


def create_set(conn, name, price, components, category=SET_CATEGORY, is_quick=True) -> int:
    with transaction(conn):
        name = _check_name(conn, name)
        price = _check_price(price)
        comps = _check_components(conn, components)
        cur = conn.execute(
            "INSERT INTO products(name, price, category, is_set, is_quick, quick_order) "
            "VALUES (?,?,?,?,?,?)",
            (name, price, _clean_category(category, SET_CATEGORY), 1, 1 if is_quick else 0,
             _next_quick_order(conn)),
        )
        set_id = cur.lastrowid
        conn.executemany("INSERT INTO set_items(set_id, product_id, qty) VALUES (?,?,?)",
                         [(set_id, pid, q) for pid, q in comps])
        return set_id


def update_set(conn, set_id, name, price, components, category=SET_CATEGORY, is_quick=True) -> None:
    with transaction(conn):
        p = get_product(conn, set_id)
        if p is None or not p["is_set"]:
            raise UserError("고칠 세트를 찾을 수 없어요.")
        name = _check_name(conn, name, exclude_id=set_id)
        price = _check_price(price)
        comps = _check_components(conn, components)
        conn.execute("UPDATE products SET name=?, price=?, category=?, is_quick=? WHERE id=?",
                     (name, price, _clean_category(category, SET_CATEGORY),
                      1 if is_quick else 0, set_id))
        conn.execute("DELETE FROM set_items WHERE set_id = ?", (set_id,))
        conn.executemany("INSERT INTO set_items(set_id, product_id, qty) VALUES (?,?,?)",
                         [(set_id, pid, q) for pid, q in comps])


def allocate(amount: int, weights: list[int], qtys: list[int] | None = None) -> list[int]:
    """Split ``amount`` in proportion to ``weights`` with integer math only (§5-1).

    1. share_i = amount * w_i // W
    2. leftover won go one by one to the largest remainders (ties: list order)
    3. if every weight is 0, split by ``qtys`` instead (or equally)
    The result always sums exactly to ``amount``.
    """
    n = len(weights)
    if n == 0:
        return []
    amount = int(amount)
    w = [int(x) for x in weights]
    if sum(w) <= 0:
        w = [int(q) for q in qtys] if qtys and sum(int(q) for q in qtys) > 0 else [1] * n
    total_w = sum(w)
    shares = [amount * wi // total_w for wi in w]
    rems = [amount * wi % total_w for wi in w]
    left = amount - sum(shares)
    order = sorted(range(n), key=lambda i: (-rems[i], i))
    k = 0
    while left > 0:
        shares[order[k % n]] += 1
        left -= 1
        k += 1
    return shares


# --------------------------------------------------------------- slips ---

def _now_str(now: _dt.datetime | None) -> str:
    return (now or _dt.datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def next_slip_no(conn, now: _dt.datetime | None = None) -> str:
    day = (now or _dt.datetime.now()).strftime("%Y%m%d")
    row = conn.execute(
        "SELECT slip_no FROM slips WHERE slip_no >= ? AND slip_no < ? "
        "ORDER BY length(slip_no) DESC, slip_no DESC LIMIT 1", (day + "-", day + "-~")).fetchone()
    n = int(row["slip_no"].split("-")[1]) + 1 if row else 1
    return f"{day}-{n:04d}"


def save_slip(conn, lines, pay_method: str = "현금", memo: str = "",
              now: _dt.datetime | None = None) -> tuple[int, str, int]:
    """Save one receipt. ``lines`` = [(product_id, qty), ...].

    Names, prices and set contents are read from the current product table
    and copied into the slip. Everything — slip, items, set parts and clearing
    the cart draft — happens in one transaction.
    Returns (slip_id, slip_no, total).
    """
    if pay_method not in PAY_METHODS:
        raise UserError("결제 방법을 골라 주세요.")
    lines = [(int(pid), int(q)) for pid, q in lines if int(q) > 0]
    if not lines:
        raise UserError("장바구니가 비어 있어요.")
    with transaction(conn):
        items = []
        for pid, qty in lines:
            p = get_product(conn, pid)
            if p is None:
                raise UserError("팔 수 없는 상품이 있어요. 장바구니를 다시 확인해 주세요.")
            amount = p["price"] * qty
            parts = []
            if p["is_set"]:
                comps = get_set_items(conn, pid)
                if not comps:
                    raise UserError(f"'{p['name']}' 세트에 구성품이 없어요.")
                weights = [c["price"] * c["qty"] for c in comps]
                allocs = allocate(amount, weights, [c["qty"] for c in comps])
                parts = [(c["product_id"], c["name"], c["qty"] * qty, a)
                         for c, a in zip(comps, allocs)]
            items.append((p, qty, amount, parts))
        total = sum(it[2] for it in items)
        slip_no = next_slip_no(conn, now)
        cur = conn.execute(
            "INSERT INTO slips(slip_no, created_at, pay_method, total, memo) VALUES (?,?,?,?,?)",
            (slip_no, _now_str(now), pay_method, total, memo or ""))
        slip_id = cur.lastrowid
        for p, qty, amount, parts in items:
            c2 = conn.execute(
                "INSERT INTO slip_items(slip_id, product_id, product_name, unit_price, qty, amount, is_set) "
                "VALUES (?,?,?,?,?,?,?)",
                (slip_id, p["id"], p["name"], p["price"], qty, amount, p["is_set"]))
            item_id = c2.lastrowid
            conn.executemany(
                "INSERT INTO slip_item_parts(slip_item_id, product_id, product_name, qty, alloc_amount) "
                "VALUES (?,?,?,?,?)", [(item_id, *part) for part in parts])
        conn.execute("DELETE FROM cart_draft")
        return slip_id, slip_no, total


def cancel_slip(conn, slip_id: int) -> None:
    with transaction(conn):
        cur = conn.execute("UPDATE slips SET canceled = 1 WHERE id = ?", (slip_id,))
        if cur.rowcount == 0:
            raise UserError("전표를 찾을 수 없어요.")


def get_slip(conn, slip_id: int):
    return conn.execute("SELECT * FROM slips WHERE id = ?", (slip_id,)).fetchone()


def get_slip_items(conn, slip_id: int) -> list[dict]:
    """Items of a slip; set items carry a ``parts`` list."""
    items = [dict(r) for r in conn.execute(
        "SELECT * FROM slip_items WHERE slip_id = ? ORDER BY id", (slip_id,))]
    for it in items:
        it["parts"] = [dict(r) for r in conn.execute(
            "SELECT * FROM slip_item_parts WHERE slip_item_id = ? ORDER BY id", (it["id"],))] \
            if it["is_set"] else []
    return items


def day_range(day: _dt.date) -> tuple[str, str]:
    """Index-friendly range strings for one day: [start, next day)."""
    nxt = day + _dt.timedelta(days=1)
    return day.strftime("%Y-%m-%d 00:00:00"), nxt.strftime("%Y-%m-%d 00:00:00")


def list_slips(conn, day: _dt.date, limit: int = 200, offset: int = 0):
    a, b = day_range(day)
    return conn.execute(
        "SELECT * FROM slips WHERE created_at >= ? AND created_at < ? "
        "ORDER BY created_at, id LIMIT ? OFFSET ?", (a, b, limit, offset)).fetchall()


def count_slips(conn, day: _dt.date) -> int:
    a, b = day_range(day)
    return conn.execute("SELECT COUNT(*) FROM slips WHERE created_at >= ? AND created_at < ?",
                        (a, b)).fetchone()[0]


# ------------------------------------------------------------ settings ---

def get_setting(conn, key: str, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key: str, value) -> None:
    conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))


def shop_name(conn) -> str:
    return get_setting(conn, "shop_name") or "우리 가게"


_PBKDF2_ITER = 120_000


def hash_password(password: str, salt: bytes | None = None, iterations: int = _PBKDF2_ITER) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password_hash(password: str, stored: str) -> bool:
    try:
        algo, it, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt_hex), int(it))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def has_password(conn) -> bool:
    return bool(get_setting(conn, "admin_password"))


def set_password(conn, password: str) -> None:
    if len(password or "") < 4:
        raise UserError("비밀번호는 4글자 이상으로 만들어 주세요.")
    set_setting(conn, "admin_password", hash_password(password))


def check_password(conn, password: str) -> bool:
    stored = get_setting(conn, "admin_password")
    return bool(stored) and verify_password_hash(password or "", stored)
