import pytest

from app import cart as c, models as m


def draft_rows(conn):
    return [tuple(r) for r in conn.execute("SELECT pos, product_id, qty FROM cart_draft ORDER BY pos")]


def test_same_product_increments_qty(conn, shop):
    cart = c.Cart(conn)
    for _ in range(3):
        cart.add(shop["콜라"])
    cart.add(shop["감자칩"])
    assert [(ln.name, ln.qty) for ln in cart.lines] == [("콜라", 3), ("감자칩", 1)]
    assert cart.total == 5500
    assert cart.unit_count == 4


def test_every_change_autosaves(conn, shop):
    cart = c.Cart(conn)
    cart.add(shop["콜라"])
    assert draft_rows(conn) == [(1, shop["콜라"], 1)]
    cart.add(shop["버거세트"])
    cart.inc(0)
    assert draft_rows(conn) == [(1, shop["콜라"], 2), (2, shop["버거세트"], 1)]
    cart.dec(0)
    assert draft_rows(conn)[0][2] == 1
    cart.set_qty(1, 4)
    assert draft_rows(conn)[1][2] == 4
    cart.dec(0)  # qty 0 removes the row
    assert draft_rows(conn) == [(1, shop["버거세트"], 4)]
    cart.remove(0)
    assert draft_rows(conn) == []
    cart.add(shop["콜라"])
    cart.clear()
    assert draft_rows(conn) == []


def test_set_line_has_parts(conn, shop):
    cart = c.Cart(conn)
    cart.add(shop["버거세트"])
    ln = cart.lines[0]
    assert ln.is_set and ln.parts == [("버거", 1), ("콜라", 1)]
    assert ln.amount == 4000


def test_checkout_clears_cart_and_draft(conn, shop):
    cart = c.Cart(conn)
    cart.add(shop["버거세트"])
    cart.add(shop["콜라"])
    sid, no, total = cart.checkout("현금")
    assert total == 5500 and cart.is_empty() and draft_rows(conn) == []
    assert m.get_slip(conn, sid)["total"] == 5500


def test_cannot_add_hidden(conn, shop):
    m.hide_product(conn, shop["감자칩"])
    with pytest.raises(m.UserError):
        c.Cart(conn).add(shop["감자칩"])


def test_recovery_restores_exactly(conn, shop):
    cart = c.Cart(conn)
    cart.add(shop["콜라"])
    cart.add(shop["콜라"])
    cart.add(shop["버거세트"])
    cart.add(shop["감자칩"])
    rec = c.load_draft(conn)
    assert [(ln.product_id, ln.qty) for ln in rec.lines] == \
        [(shop["콜라"], 2), (shop["버거세트"], 1), (shop["감자칩"], 1)]
    assert rec.total == 8000 and rec.unit_count == 4
    assert "상품 4개, 합계 8,000원" in c.recovery_message(rec)
    new = c.Cart(conn)
    c.restore(new, rec)
    assert [(ln.product_id, ln.qty) for ln in new.lines] == \
        [(ln.product_id, ln.qty) for ln in cart.lines]


def test_recovery_skips_hidden_and_reports_price_change(conn, shop):
    cart = c.Cart(conn)
    cart.add(shop["콜라"])
    cart.add(shop["감자칩"])
    m.hide_product(conn, shop["감자칩"])
    m.update_product(conn, shop["콜라"], "콜라", 1800, "음료")
    rec = c.load_draft(conn)
    assert rec.skipped == ["감자칩"]
    assert rec.price_changes == [("콜라", 1500, 1800)]
    assert rec.total == 1800
    msg = c.recovery_message(rec)
    assert "감자칩" in msg and "1,500원 → 1,800원" in msg
    new = c.Cart(conn)
    c.restore(new, rec)
    assert draft_rows(conn) == [(1, shop["콜라"], 1)]


def test_discard(conn, shop):
    c.Cart(conn).add(shop["콜라"])
    assert c.has_draft(conn)
    c.discard_draft(conn)
    assert not c.has_draft(conn)


@pytest.mark.parametrize("total,received,expected", [
    (12500, "15000", 2500), (12500, "10,000", -2500), (100, "100", 0), (100, "abc", None),
    (100, "", None)])
def test_calc_change(total, received, expected):
    assert c.calc_change(total, received) == expected


def test_refresh_from_db_after_product_edit(conn, shop):
    cart = c.Cart(conn)
    cart.add(shop["콜라"])
    cart.add(shop["감자칩"])
    cart.add(shop["버거세트"])
    m.update_product(conn, shop["콜라"], "콜라", 2000, "음료")
    m.hide_product(conn, shop["감자칩"])
    removed = cart.refresh_from_db()
    assert removed == ["감자칩"]
    assert [(ln.name, ln.unit_price) for ln in cart.lines] == [("콜라", 2000), ("버거세트", 4000)]
    assert draft_rows(conn) == [(1, shop["콜라"], 1), (2, shop["버거세트"], 1)]
    sid, _, total = cart.checkout()
    assert total == 6000
