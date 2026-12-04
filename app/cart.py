"""Cart logic (pure Python, no tkinter) with crash-safe draft autosave (§14).

Every change to the cart is written to ``cart_draft`` in a small transaction,
so a freeze, crash or power cut loses at most the very last click.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field

from . import models
from .db import transaction


@dataclass
class CartLine:
    product_id: int
    name: str
    unit_price: int
    qty: int
    is_set: bool = False
    parts: list = field(default_factory=list)  # [(name, qty per set)]
    choices: tuple = ()                        # set: chosen product id per slot

    @property
    def key(self) -> tuple:
        return (self.product_id, tuple(self.choices))

    @property
    def amount(self) -> int:
        return self.unit_price * self.qty


def _line_from_product(conn, p, qty: int, choices=None) -> CartLine:
    """Raises UserError if a set's choices are no longer valid."""
    parts, chosen = [], ()
    if p["is_set"]:
        picked = models.resolve_choices(conn, p["id"], choices)
        parts = [(row["name"], slot["qty"]) for slot, row in picked]
        chosen = tuple(row["product_id"] for _, row in picked)
    return CartLine(p["id"], p["name"], p["price"], qty, bool(p["is_set"]), parts, chosen)


def _choices_text(choices) -> str:
    return ",".join(str(c) for c in choices or ())


def _parse_choices(text) -> tuple:
    try:
        return tuple(int(x) for x in str(text or "").split(",") if x.strip())
    except ValueError:
        return ()


DRAFT_DISCOUNT = "draft_discount"     # settings key: discount of the unfinished cart ("won:500")


def _spec_text(spec) -> str:
    return f"{spec[0]}:{int(spec[1])}" if spec else ""


def _parse_spec(text):
    try:
        kind, value = str(text or "").split(":")
        if kind in ("won", "pct") and int(value) > 0:
            return (kind, int(value))
    except ValueError:
        pass
    return None


def save_draft(conn, lines, discount_spec=None) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM cart_draft")
        conn.executemany(
            "INSERT INTO cart_draft(pos, product_id, qty, unit_price, choices) VALUES (?,?,?,?,?)",
            [(i, ln.product_id, ln.qty, ln.unit_price, _choices_text(ln.choices))
             for i, ln in enumerate(lines, start=1)])
        if discount_spec and lines:
            conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?,?)",
                         (DRAFT_DISCOUNT, _spec_text(discount_spec)))
        else:
            conn.execute("DELETE FROM settings WHERE key = ?", (DRAFT_DISCOUNT,))


class Cart:
    def __init__(self, conn, autosave: bool = True):
        self.conn = conn
        self.autosave = autosave
        self.lines: list[CartLine] = []
        self.discount_spec = None          # None, ("won", n) or ("pct", p)

    # ---- queries
    @property
    def subtotal(self) -> int:
        """Before the discount."""
        return sum(ln.amount for ln in self.lines)

    @property
    def discount(self) -> int:
        """Won taken off (a won discount never goes over the subtotal)."""
        try:
            return models.discount_amount(self.subtotal, self.discount_spec)
        except models.UserError:
            return 0

    @property
    def total(self) -> int:
        """What the customer pays."""
        return self.subtotal - self.discount

    @property
    def unit_count(self) -> int:
        return sum(ln.qty for ln in self.lines)

    def is_empty(self) -> bool:
        return not self.lines

    def index_of(self, product_id: int, choices=None) -> int:
        """Row of this product. For sets, ``choices`` must match too
        (None matches the first row of that set)."""
        for i, ln in enumerate(self.lines):
            if ln.product_id == product_id and (choices is None or tuple(ln.choices) == tuple(choices)):
                return i
        return -1

    # ---- changes (each one autosaves)
    def _changed(self) -> None:
        if not self.lines:
            self.discount_spec = None          # an empty cart has no discount
        if self.autosave:
            save_draft(self.conn, self.lines, self.discount_spec)

    def set_discount(self, spec) -> int:
        """Set (or with None remove) the discount. Returns the won taken off."""
        if spec:
            spec = (spec[0], int(spec[1]))
            models.discount_amount(self.subtotal, spec)        # checks the value (UserError)
            if spec[1] == 0:
                spec = None
        self.discount_spec = spec or None
        self._changed()
        return self.discount

    def add(self, product_id: int, qty: int = 1, choices=None) -> int:
        """Add a product; adding the same product again increases its qty.
        A set with different picks (콜라 vs 사이다) becomes its own row.
        ``choices``: chosen product id per slot (None = first option)."""
        p = models.get_product(self.conn, product_id)
        if p is None or not p["active"]:
            raise models.UserError("지금은 팔 수 없는 상품이에요.")
        line = _line_from_product(self.conn, p, qty, choices)
        i = self.index_of(product_id, line.choices if p["is_set"] else None)
        if i >= 0:
            self.lines[i].qty += qty
        else:
            self.lines.append(line)
            i = len(self.lines) - 1
        self._changed()
        return i

    def inc(self, index: int) -> None:
        self.lines[index].qty += 1
        self._changed()

    def dec(self, index: int) -> None:
        self.set_qty(index, self.lines[index].qty - 1)

    def set_qty(self, index: int, qty: int) -> None:
        qty = int(qty)
        if qty <= 0:
            del self.lines[index]
        else:
            self.lines[index].qty = qty
        self._changed()

    def remove(self, index: int) -> None:
        del self.lines[index]
        self._changed()

    def clear(self) -> None:
        self.lines = []
        self._changed()

    def refresh_from_db(self) -> list[str]:
        """Re-read names/prices/set parts after products were edited, so the
        shown total equals what will be saved. Hidden products are removed;
        their names are returned."""
        removed, lines = [], []
        for ln in self.lines:
            p = models.get_product(self.conn, ln.product_id)
            if p is None or not p["active"]:
                removed.append(ln.name)
                continue
            try:
                lines.append(_line_from_product(self.conn, p, ln.qty, ln.choices or None))
            except models.UserError:          # a picked menu is gone / set changed
                removed.append(ln.name)
        changed = [(a.name, a.unit_price, a.parts) for a in self.lines] != \
                  [(b.name, b.unit_price, b.parts) for b in lines] or removed
        self.lines = lines
        if changed:
            self._changed()
        return removed

    def checkout(self, pay_method: str = "현금", memo: str = "",
                 now: _dt.datetime | None = None, table_no: int | None = None) -> tuple[int, str, int]:
        """Save the slip; the draft is cleared in the same transaction."""
        result = models.save_slip(self.conn, [(ln.product_id, ln.qty, ln.choices or None)
                                              for ln in self.lines],
                                  pay_method, memo, now, discount=self.discount, table_no=table_no)
        self.lines = []
        self.discount_spec = None
        return result


# ----------------------------------------------------------- recovery ---

@dataclass
class DraftRecovery:
    lines: list            # CartLine with current names/prices
    skipped: list          # names of products that are hidden/deleted now
    price_changes: list    # [(name, old_price, new_price)]
    discount_spec: tuple | None = None

    @property
    def subtotal(self) -> int:
        return sum(ln.amount for ln in self.lines)

    @property
    def total(self) -> int:
        try:
            return self.subtotal - models.discount_amount(self.subtotal, self.discount_spec)
        except models.UserError:
            return self.subtotal

    @property
    def unit_count(self) -> int:
        return sum(ln.qty for ln in self.lines)

    @property
    def empty(self) -> bool:
        return not self.lines and not self.skipped


def has_draft(conn) -> bool:
    return conn.execute("SELECT 1 FROM cart_draft LIMIT 1").fetchone() is not None


def load_draft(conn) -> DraftRecovery:
    lines, skipped, changes = [], [], []
    for r in conn.execute("SELECT product_id, qty, unit_price, choices FROM cart_draft ORDER BY pos").fetchall():
        p = models.get_product(conn, r["product_id"])
        if p is None or not p["active"]:
            skipped.append(p["name"] if p is not None else "(지워진 상품)")
            continue
        try:
            line = _line_from_product(conn, p, r["qty"], _parse_choices(r["choices"]) or None)
        except models.UserError:
            skipped.append(f"{p['name']} (세트 메뉴가 바뀜)")
            continue
        if r["unit_price"] and r["unit_price"] != p["price"]:
            changes.append((p["name"], r["unit_price"], p["price"]))
        lines.append(line)
    spec = _parse_spec(models.get_setting(conn, DRAFT_DISCOUNT, ""))
    return DraftRecovery(lines, skipped, changes, spec if lines else None)


def restore(cart: Cart, rec: DraftRecovery) -> None:
    cart.lines = list(rec.lines)
    cart.discount_spec = rec.discount_spec
    cart._changed()  # rewrite the draft with current prices / without skipped items


def discard_draft(conn) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM cart_draft")
        conn.execute("DELETE FROM settings WHERE key = ?", (DRAFT_DISCOUNT,))


def recovery_message(rec: DraftRecovery) -> str:
    msg = (f"지난번에 판매 완료하지 못한 장바구니가 있어요. "
           f"(상품 {rec.unit_count}개, 합계 {models.won(rec.total)}"
           f"{', ' + models.discount_text(rec.discount_spec) if rec.discount_spec else ''}) 불러올까요?")
    if rec.skipped:
        msg += "\n\n지금은 팔지 않는 상품은 빼고 불러와요: " + ", ".join(rec.skipped)
    if rec.price_changes:
        msg += "\n\n가격이 바뀐 상품이 있어요. 새 가격으로 불러와요:\n" + "\n".join(
            f"  {n}: {models.won(a)} → {models.won(b)}" for n, a, b in rec.price_changes)
    return msg


# ------------------------------------------------------------- change ---

def calc_change(total: int, received) -> int | None:
    """Change to give back. Returns None if ``received`` is not a valid amount.
    A negative result means not enough money was received."""
    try:
        r = models.parse_price(received)
    except ValueError:
        return None
    return r - total
