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

from .db import transaction

PAY_METHODS = ("현금", "카드", "계좌이체")


def pay_methods(conn) -> tuple[str, ...]:
    """The ways this shop takes money (설정: 현금 / 카드 / 계좌이체 on or off). Never empty."""
    raw = get_setting(conn, "pay_methods")
    if raw is None:
        return PAY_METHODS
    on = tuple(m for m in PAY_METHODS if m in raw.split(","))
    return on or PAY_METHODS


def set_pay_methods(conn, methods) -> tuple[str, ...]:
    """Turn payment methods on/off. At least one must stay on (UserError)."""
    on = tuple(m for m in PAY_METHODS if m in set(methods))
    if not on:
        raise UserError("계산 방법을 하나 이상 켜 주세요.")
    set_setting(conn, "pay_methods", ",".join(on))
    return on
DEFAULT_CATEGORY = "기타"
SET_CATEGORY = "세트"


class UserError(Exception):
    """An error whose message is plain Korean and safe to show to the user."""


# ------------------------------------------------------------- helpers ---

def won(n: int) -> str:
    """12500 -> '12,500원'"""
    return f"{int(n):,}원"


_PRICE_RE = re.compile(r"^\d+$")
BAD_NAME_RE = re.compile(r"[,，、/／|]")   # used as separators in the Excel set format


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
    if BAD_NAME_RE.search(name):
        raise UserError("이름에는 쉼표( , )와 빗금( / )을 쓸 수 없어요. (세트를 적을 때 쓰는 기호예요.)")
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
    """Categories that have active products (for the Sell filter), in the
    order set on the 분류 page."""
    rows = conn.execute(
        "SELECT p.category FROM products p LEFT JOIN categories c ON c.name = p.category "
        "WHERE p.active = 1 GROUP BY p.category "
        "ORDER BY COALESCE(MIN(c.sort_order), 1000000), MIN(p.is_set), MIN(p.quick_order)"
    ).fetchall()
    return [r["category"] for r in rows]


# ---------------------------------------------------------- categories ---

FIXED_CATEGORIES = (DEFAULT_CATEGORY, SET_CATEGORY)   # cannot be deleted / renamed


def list_categories(conn) -> list[dict]:
    """All categories with how many products (shown + hidden) use each."""
    rows = conn.execute(
        "SELECT c.name, c.sort_order, "
        "  (SELECT COUNT(*) FROM products p WHERE p.category = c.name) AS n "
        "FROM categories c ORDER BY c.sort_order, c.name").fetchall()
    return [dict(r) for r in rows]


def category_names(conn) -> list[str]:
    return [r["name"] for r in list_categories(conn)]


def _check_category_name(name) -> str:
    name = " ".join(str(name or "").split())
    if not name:
        raise UserError("분류 이름을 넣어 주세요.")
    if len(name) > 12:
        raise UserError("분류 이름은 12글자까지 쓸 수 있어요.")
    return name


def ensure_category(conn, name: str) -> None:
    """Make sure a category exists (used when a product gets a new one).
    Call inside a transaction."""
    if conn.execute("SELECT 1 FROM categories WHERE name = ?", (name,)).fetchone() is None:
        nxt = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM categories").fetchone()[0]
        conn.execute("INSERT INTO categories(name, sort_order) VALUES (?, ?)", (name, nxt))
        # keep 기타 at the end
        conn.execute("UPDATE categories SET sort_order = ? WHERE name = ?", (nxt + 1, DEFAULT_CATEGORY))


def add_category(conn, name) -> str:
    name = _check_category_name(name)
    with transaction(conn):
        if conn.execute("SELECT 1 FROM categories WHERE name = ?", (name,)).fetchone():
            raise UserError(f"'{name}' 분류는 이미 있어요.")
        ensure_category(conn, name)
    return name


def rename_category(conn, old: str, new) -> str:
    new = _check_category_name(new)
    with transaction(conn):
        if old in FIXED_CATEGORIES:
            raise UserError(f"'{old}' 분류는 이름을 바꿀 수 없어요.")
        if conn.execute("SELECT 1 FROM categories WHERE name = ?", (old,)).fetchone() is None:
            raise UserError("바꿀 분류를 찾을 수 없어요.")
        if new != old and conn.execute("SELECT 1 FROM categories WHERE name = ?", (new,)).fetchone():
            raise UserError(f"'{new}' 분류는 이미 있어요.")
        conn.execute("UPDATE categories SET name = ? WHERE name = ?", (new, old))
        conn.execute("UPDATE products SET category = ? WHERE category = ?", (new, old))
    return new


def delete_category(conn, name: str) -> int:
    """Delete a category. Its products move to '기타'. Returns how many moved."""
    with transaction(conn):
        if name in FIXED_CATEGORIES:
            raise UserError(f"'{name}' 분류는 지울 수 없어요.")
        if conn.execute("SELECT 1 FROM categories WHERE name = ?", (name,)).fetchone() is None:
            raise UserError("지울 분류를 찾을 수 없어요.")
        ensure_category(conn, DEFAULT_CATEGORY)
        moved = conn.execute("UPDATE products SET category = ? WHERE category = ?",
                             (DEFAULT_CATEGORY, name)).rowcount
        conn.execute("DELETE FROM categories WHERE name = ?", (name,))
    return moved


def move_category(conn, name: str, direction: int) -> bool:
    with transaction(conn):
        names = [r["name"] for r in conn.execute("SELECT name FROM categories ORDER BY sort_order, name")]
        if name not in names:
            return False
        i = names.index(name)
        j = i + (1 if direction > 0 else -1)
        if j < 0 or j >= len(names):
            return False
        names[i], names[j] = names[j], names[i]
        conn.executemany("UPDATE categories SET sort_order = ? WHERE name = ?",
                         [(k, n) for k, n in enumerate(names, start=1)])
        return True


def add_product(conn, name, price, category=DEFAULT_CATEGORY, is_quick=True) -> int:
    with transaction(conn):
        name = _check_name(conn, name)
        price = _check_price(price)
        category = _clean_category(category)
        ensure_category(conn, category)
        cur = conn.execute(
            "INSERT INTO products(name, price, category, is_set, is_quick, quick_order) "
            "VALUES (?,?,?,?,?,?)",
            (name, price, category, 0, 1 if is_quick else 0, _next_quick_order(conn)),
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
        category = _clean_category(category)
        ensure_category(conn, category)
        conn.execute(
            "UPDATE products SET name=?, price=?, category=?, is_quick=? WHERE id=?",
            (name, price, category, 1 if is_quick else 0, product_id),
        )


def sets_containing(conn, product_id: int, active_only: bool = True):
    """Sets that have this product in any slot (fixed or as a choice)."""
    sql = ("SELECT DISTINCT p.* FROM set_items si JOIN products p ON p.id = si.set_id "
           "WHERE si.product_id = ?")
    if active_only:
        sql += " AND p.active = 1"
    return conn.execute(sql + " ORDER BY p.id", (product_id,)).fetchall()


def sets_broken_by_hiding(conn, product_id: int):
    """Active sets that could no longer be sold if this product were hidden:
    some slot would have no shown product left. (A set where it is just one
    of several choices stays on sale; it simply leaves the choice list.)"""
    broken = []
    for s in sets_containing(conn, product_id):
        for slot in get_set_slots(conn, s["id"]):
            left = [o for o in slot["options"] if o["active"] and o["product_id"] != product_id]
            if not left:
                broken.append(s)
                break
    return broken


def hide_product(conn, product_id: int) -> list[str]:
    """Hide a product (active=0). Active sets that can no longer be sold
    without it are hidden too (see :func:`sets_broken_by_hiding`).

    Returns the names of the sets that were hidden along with it. The UI asks
    for confirmation first.
    """
    with transaction(conn):
        if get_product(conn, product_id) is None:
            raise UserError("숨길 상품을 찾을 수 없어요.")
        sets = sets_broken_by_hiding(conn, product_id)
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
            empty = [s for s in get_set_slots(conn, product_id)
                     if not any(o["active"] for o in s["options"])]
            if empty:
                names = ", ".join("/".join(o["name"] for o in s["options"]) for s in empty)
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
    """Every row of a set: slot, product_id, name, price, category, active, qty."""
    return conn.execute(
        "SELECT si.slot, si.product_id, p.name, p.price, p.category, p.active, si.qty "
        "FROM set_items si JOIN products p ON p.id = si.product_id "
        "WHERE si.set_id = ? ORDER BY si.slot, si.rowid", (set_id,)).fetchall()


def get_set_slots(conn, set_id: int) -> list[dict]:
    """A set as a list of slots: {"slot", "qty", "options": [rows]}.
    One option = fixed component, several = the customer picks one."""
    slots: list[dict] = []
    for r in get_set_items(conn, set_id):
        if not slots or slots[-1]["slot"] != r["slot"]:
            slots.append({"slot": r["slot"], "qty": r["qty"], "options": []})
        slots[-1]["options"].append(r)
    return slots


def set_has_choice(conn, set_id: int) -> bool:
    return any(len(s["options"]) > 1 for s in get_set_slots(conn, set_id))


def slot_text(names: list[str], qty: int) -> str:
    """'버거 ×1'  /  '콜라·사이다 중 1개 ×1'"""
    if len(names) == 1:
        return f"{names[0]} ×{qty}"
    return f"{' / '.join(names)} 중 고르기 ×{qty}"


def default_choices(conn, set_id: int) -> tuple[int, ...]:
    """First shown option of every slot."""
    out = []
    for s in get_set_slots(conn, set_id):
        act = [o for o in s["options"] if o["active"]]
        if not act:
            raise UserError("이 세트에 지금 팔 수 없는 상품이 들어 있어요.")
        out.append(act[0]["product_id"])
    return tuple(out)


def resolve_choices(conn, set_id: int, choices=None) -> list[tuple[dict, object]]:
    """Check the customer's picks and return [(slot, chosen_row), ...].
    ``choices``: one product id per slot (None = first option of each slot)."""
    slots = get_set_slots(conn, set_id)
    if not slots:
        p = get_product(conn, set_id)
        raise UserError(f"'{p['name'] if p else '세트'}' 세트에 구성품이 없어요.")
    if not choices:
        choices = default_choices(conn, set_id)
    choices = [int(c) for c in choices]
    if len(choices) != len(slots):
        raise UserError("세트 메뉴가 바뀌었어요. 세트를 다시 골라 주세요.")
    out = []
    for slot, cid in zip(slots, choices):
        row = next((o for o in slot["options"] if o["product_id"] == cid), None)
        if row is None:
            raise UserError("세트 메뉴가 바뀌었어요. 세트를 다시 골라 주세요.")
        if not row["active"]:
            raise UserError(f"'{row['name']}' 은(는) 지금 팔지 않아요. 다른 메뉴를 골라 주세요.")
        out.append((slot, row))
    return out


def regular_total(conn, components) -> int:
    """Sum of component regular prices × qty, using the first option of a
    choice slot. components: see :func:`normalize_slots`."""
    total = 0
    for opts, qty in normalize_slots(components):
        p = get_product(conn, opts[0])
        if p is not None:
            total += p["price"] * int(qty)
    return total


def regular_range(conn, components) -> tuple[int, int]:
    """(cheapest, most expensive) regular total over all possible choices."""
    lo = hi = 0
    for opts, qty in normalize_slots(components):
        prices = [p["price"] for p in (get_product(conn, o) for o in opts) if p is not None]
        if prices:
            lo += min(prices) * int(qty)
            hi += max(prices) * int(qty)
    return lo, hi


def set_discount_text(regular, set_price: int) -> str:
    """``regular`` is a number, or a (low, high) pair when choices change it."""
    if isinstance(regular, (tuple, list)):
        lo, hi = regular
        if lo != hi:
            return (f"정가 합계 {lo:,}~{won(hi)} → 세트 {won(set_price)} "
                    f"(고르는 메뉴에 따라 {max(lo - set_price, 0):,}~{won(max(hi - set_price, 0))} 할인)")
        regular = lo
    diff = regular - set_price
    if diff > 0:
        return f"정가 합계 {won(regular)} → 세트 {won(set_price)} ({won(diff)} 할인)"
    if diff == 0:
        return f"정가 합계 {won(regular)} → 세트 {won(set_price)} (할인 없음)"
    return f"정가 합계 {won(regular)} → 세트 {won(set_price)} (정가보다 {won(-diff)} 비싸요)"


def normalize_slots(components) -> list[tuple[list[int], int]]:
    """Accepts [(product_id, qty)] (fixed components) and/or
    [([id1, id2, ...], qty)] (choice slots). Returns [(option_ids, qty)]."""
    out = []
    for item in components:
        opts, qty = item[0], item[1]
        if isinstance(opts, (list, tuple)):
            ids = [int(o) for o in opts]
        else:
            ids = [int(opts)]
        out.append((ids, qty))
    return out


def _check_components(conn, components) -> list[tuple[list[int], int]]:
    """Validate set slots. Fixed slots with the same product are merged
    (2 rows of 콜라 ×1 → 콜라 ×2)."""
    slots: list[list] = []
    fixed_index: dict[int, int] = {}
    for opts, qty in normalize_slots(components):
        try:
            qty = int(qty)
        except (TypeError, ValueError):
            raise UserError("수량은 1 이상 숫자로 넣어 주세요.") from None
        if qty <= 0:
            raise UserError("수량은 1 이상 숫자로 넣어 주세요.")
        if not opts:
            raise UserError("고르는 칸에 메뉴를 하나 이상 넣어 주세요.")
        if len(set(opts)) != len(opts):
            raise UserError("고르는 칸에 같은 상품이 두 번 들어 있어요.")
        for pid in opts:
            p = get_product(conn, pid)
            if p is None:
                raise UserError("구성품을 찾을 수 없어요.")
            if p["is_set"]:
                raise UserError("세트 안에 다른 세트는 넣을 수 없어요.")
            if not p["active"]:
                raise UserError(f"'{p['name']}' 은(는) 숨긴 상품이라 세트에 넣을 수 없어요.")
        if len(opts) == 1 and opts[0] in fixed_index:
            slots[fixed_index[opts[0]]][1] += qty
            continue
        if len(opts) == 1:
            fixed_index[opts[0]] = len(slots)
        slots.append([list(opts), qty])
    if sum(q for _, q in slots) < 2:
        raise UserError("세트에는 상품이 2개 이상 들어가야 해요.")
    return [(o, q) for o, q in slots]


def _write_set_items(conn, set_id: int, slots) -> None:
    conn.execute("DELETE FROM set_items WHERE set_id = ?", (set_id,))
    conn.executemany("INSERT INTO set_items(set_id, slot, product_id, qty) VALUES (?,?,?,?)",
                     [(set_id, n, pid, q) for n, (opts, q) in enumerate(slots) for pid in opts])


def create_set(conn, name, price, components, category=SET_CATEGORY, is_quick=True) -> int:
    """components: [(product_id, qty)] for fixed parts and/or
    [([product_id, ...], qty)] for a slot where the customer picks one."""
    with transaction(conn):
        name = _check_name(conn, name)
        price = _check_price(price)
        comps = _check_components(conn, components)
        category = _clean_category(category, SET_CATEGORY)
        ensure_category(conn, category)
        cur = conn.execute(
            "INSERT INTO products(name, price, category, is_set, is_quick, quick_order) "
            "VALUES (?,?,?,?,?,?)",
            (name, price, category, 1, 1 if is_quick else 0, _next_quick_order(conn)),
        )
        set_id = cur.lastrowid
        _write_set_items(conn, set_id, comps)
        return set_id


def update_set(conn, set_id, name, price, components, category=SET_CATEGORY, is_quick=True) -> None:
    with transaction(conn):
        p = get_product(conn, set_id)
        if p is None or not p["is_set"]:
            raise UserError("고칠 세트를 찾을 수 없어요.")
        name = _check_name(conn, name, exclude_id=set_id)
        price = _check_price(price)
        comps = _check_components(conn, components)
        category = _clean_category(category, SET_CATEGORY)
        ensure_category(conn, category)
        conn.execute("UPDATE products SET name=?, price=?, category=?, is_quick=? WHERE id=?",
                     (name, price, category, 1 if is_quick else 0, set_id))
        _write_set_items(conn, set_id, comps)


def set_components(conn, set_id: int) -> list[tuple]:
    """The stored set in the same form create_set takes: fixed slots as
    (product_id, qty), choice slots as ([ids], qty)."""
    out = []
    for s in get_set_slots(conn, set_id):
        ids = [o["product_id"] for o in s["options"]]
        out.append((ids[0], s["qty"]) if len(ids) == 1 else (ids, s["qty"]))
    return out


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


def order_number(slip_no: str) -> int:
    """Today's order number (the paper 주문서 number): 20261203-0007 -> 7."""
    try:
        return int(str(slip_no).rsplit("-", 1)[1])
    except (IndexError, ValueError):
        return 0


def discount_amount(subtotal: int, spec) -> int:
    """How many won a discount takes off. ``spec``: None, ("won", n) or ("pct", p).
    Percent is rounded down to the won (integer math). Never more than the subtotal."""
    if not spec:
        return 0
    kind, value = spec[0], int(spec[1])
    if kind == "won":
        if value < 0:
            raise UserError("할인 금액은 0원 이상으로 넣어 주세요.")
        return min(value, int(subtotal))
    if kind == "pct":
        if not 0 <= value <= 100:
            raise UserError("할인은 0~100% 사이로 넣어 주세요.")
        return int(subtotal) * value // 100
    raise UserError("할인 방법을 골라 주세요.")


def discount_text(spec) -> str:
    if not spec:
        return ""
    return f"{int(spec[1])}% 할인" if spec[0] == "pct" else f"{int(spec[1]):,}원 할인"


def save_slip(conn, lines, pay_method: str = "현금", memo: str = "",
              now: _dt.datetime | None = None, discount: int = 0,
              table_no: int | None = None, clear_draft: bool = True) -> tuple[int, str, int]:
    """Save one receipt. ``lines`` = [(product_id, qty), ...] or
    [(product_id, qty, choices), ...] where ``choices`` is the product id
    the customer picked for each slot of a set (None = first option).

    Names, prices and set contents are read from the current product table
    and copied into the slip. ``discount`` (won) is shared out over the lines
    in proportion to their amounts (integer math, exact to the won), so every
    report adds up to the slip total. ``table_no`` (table-number mode) gives that
    free table to the slip. Everything — slip, items, set parts, the table and
    clearing the cart draft — happens in one transaction.
    Returns (slip_id, slip_no, total).
    """
    if pay_method not in PAY_METHODS:
        raise UserError("결제 방법을 골라 주세요.")
    norm = []
    for ln in lines:
        pid, q = int(ln[0]), int(ln[1])
        if q > 0:
            norm.append((pid, q, ln[2] if len(ln) > 2 else None))
    if not norm:
        raise UserError("장바구니가 비어 있어요.")
    discount = int(discount or 0)
    if discount < 0:
        raise UserError("할인 금액은 0원 이상으로 넣어 주세요.")
    with transaction(conn):
        rows = []
        for pid, qty, choices in norm:
            p = get_product(conn, pid)
            if p is None:
                raise UserError("팔 수 없는 상품이 있어요. 장바구니를 다시 확인해 주세요.")
            rows.append((p, qty, choices))
        gross = [p["price"] * qty for p, qty, _ in rows]
        if discount > sum(gross):
            raise UserError("할인이 합계보다 많아요.")
        cut = allocate(discount, gross) if discount else [0] * len(rows)
        items = []
        for (p, qty, choices), g, c in zip(rows, gross, cut):
            amount = g - c
            parts = []
            if p["is_set"]:
                picked = resolve_choices(conn, p["id"], choices)
                weights = [row["price"] * slot["qty"] for slot, row in picked]
                allocs = allocate(amount, weights, [slot["qty"] for slot, _ in picked])
                parts = [(row["product_id"], row["name"], slot["qty"] * qty, a)
                         for (slot, row), a in zip(picked, allocs)]
            items.append((p, qty, amount, parts))
        total = sum(it[2] for it in items)
        slip_no = next_slip_no(conn, now)
        cur = conn.execute(
            "INSERT INTO slips(slip_no, created_at, pay_method, total, memo, discount) VALUES (?,?,?,?,?,?)",
            (slip_no, _now_str(now), pay_method, total, memo or "", discount))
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
        if table_no is not None:
            from . import tables
            tables.take(conn, table_no, slip_no, now)
            conn.execute("UPDATE slips SET table_no = ? WHERE id = ?", (int(table_no), slip_id))
        if clear_draft:        # False: a sale from another laptop must not empty this laptop's cart
            conn.execute("DELETE FROM cart_draft")
            conn.execute("DELETE FROM settings WHERE key = 'draft_discount'")
        return slip_id, slip_no, total


def refund_line_amount(item, k: int) -> int:
    """Won given back for ``k`` more units of one slip line (``item`` from get_slip_items)."""
    left_q = item["qty"] - item["refund_qty"]
    left_a = item["amount"] - item["refund_amount"]
    if k <= 0 or left_q <= 0:
        return 0
    return left_a if k >= left_q else left_a * k // left_q


def refund_slip(conn, slip_id: int, qtys: dict, memo: str = "",
                now: _dt.datetime | None = None) -> int:
    """Give money back for some (or all) items of a slip.
    ``qtys``: {slip_item_id: how many to give back}. A set is given back as a
    whole set. Returns the won to give back. All in one transaction.

    Each line's refund is its remaining amount × (given back / remaining qty),
    rounded down, and the last unit always takes exactly what is left, so the
    refunds of a line never add up to more or less than what was paid."""
    with transaction(conn):
        slip = get_slip(conn, slip_id)
        if slip is None:
            raise UserError("전표를 찾을 수 없어요.")
        if slip["canceled"]:
            raise UserError("취소한 전표는 환불할 수 없어요.")
        if slip["refunded"]:
            raise UserError("이미 모두 환불한 전표예요.")
        items = {it["id"]: it for it in get_slip_items(conn, slip_id)}
        todo = []
        for item_id, k in (qtys or {}).items():
            k = int(k)
            if k == 0:
                continue
            it = items.get(int(item_id))
            if it is None:
                raise UserError("이 전표에 없는 상품이에요.")
            left_q = it["qty"] - it["refund_qty"]
            if k < 0 or k > left_q:
                raise UserError(f"'{it['product_name']}'은(는) {left_q}개까지만 환불할 수 있어요.")
            todo.append((it, k))
        if not todo:
            raise UserError("환불할 상품과 개수를 골라 주세요.")
        total = 0
        cur = conn.execute("INSERT INTO refunds(slip_id, created_at, amount, memo) VALUES (?,?,0,?)",
                           (slip_id, _now_str(now), memo or ""))
        refund_id = cur.lastrowid
        for it, k in todo:
            left_q = it["qty"] - it["refund_qty"]
            amount = refund_line_amount(it, k)
            total += amount
            conn.execute("UPDATE slip_items SET refund_qty = refund_qty + ?, refund_amount = refund_amount + ? "
                         "WHERE id = ?", (k, amount, it["id"]))
            conn.execute("INSERT INTO refund_items(refund_id, slip_item_id, product_name, qty, amount) "
                         "VALUES (?,?,?,?,?)", (refund_id, it["id"], it["product_name"], k, amount))
            parts = it["parts"]
            if parts:
                left = [pt["alloc_amount"] - pt["refund_amount"] for pt in parts]
                if k == left_q:
                    shares = left
                else:
                    shares = allocate(amount, left, [pt["qty"] - pt["refund_qty"] for pt in parts])
                for pt, a in zip(parts, shares):
                    per_set = pt["qty"] // it["qty"]
                    conn.execute("UPDATE slip_item_parts SET refund_qty = refund_qty + ?, "
                                 "refund_amount = refund_amount + ? WHERE id = ?",
                                 (per_set * k, a, pt["id"]))
        done = conn.execute("SELECT COALESCE(SUM(qty - refund_qty), 0) FROM slip_items WHERE slip_id = ?",
                            (slip_id,)).fetchone()[0] == 0
        conn.execute("UPDATE refunds SET amount = ? WHERE id = ?", (total, refund_id))
        conn.execute("UPDATE slips SET refund_amount = refund_amount + ?, refunded = ? WHERE id = ?",
                     (total, 1 if done else 0, slip_id))
        return total


def list_refunds(conn, slip_id: int) -> list[dict]:
    """Refunds of a slip, oldest first, each with its items."""
    out = []
    for r in conn.execute("SELECT * FROM refunds WHERE slip_id = ? ORDER BY id", (slip_id,)).fetchall():
        d = dict(r)
        d["items"] = [dict(x) for x in conn.execute(
            "SELECT product_name, qty, amount FROM refund_items WHERE refund_id = ? ORDER BY id", (r["id"],))]
        out.append(d)
    return out


def slip_status(slip) -> str:
    """'취소' / '환불' / '일부 환불' / '' for a slip row."""
    if slip["canceled"]:
        return "취소"
    if slip["refunded"]:
        return "환불"
    if slip["refund_amount"]:
        return "일부 환불"
    return ""


def slip_notes(slip) -> list[tuple[str, str]]:
    """Extra lines for a printed slip: [(title, text)] for discount / refund / state."""
    out = []
    if slip["discount"]:
        out.append(("할인", f"{slip['discount']:,}원 (상품 금액에 나눠서 뺐어요)"))
    if slip["refund_amount"]:
        out.append(("환불", f"{slip['refund_amount']:,}원 돌려줌 → 남은 금액 "
                           f"{slip['total'] - slip['refund_amount']:,}원"))
    if slip["canceled"]:
        out.append(("상태", "취소된 전표"))
    elif slip["refunded"]:
        out.append(("상태", "모두 환불한 전표"))
    return out


def cancel_slip(conn, slip_id: int) -> None:
    with transaction(conn):
        cur = conn.execute("UPDATE slips SET canceled = 1 WHERE id = ?", (slip_id,))
        if cur.rowcount == 0:
            raise UserError("전표를 찾을 수 없어요.")
        row = conn.execute("SELECT slip_no FROM slips WHERE id = ?", (slip_id,)).fetchone()
        from . import tables
        tables.free_slip(conn, row["slip_no"])      # a canceled sale gives its table back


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
