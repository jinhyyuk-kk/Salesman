"""할인 (discount) and 환불 (refund): exact integer won, totals that agree everywhere."""
import datetime as dt
import sqlite3

import pytest

from app import cart as cart_mod, db, models as m, paths, report

D = dt.datetime(2026, 12, 4, 11, 0, 0)
DAY = D.date()


def all_totals(conn):
    """Grand total of every report view (they must all be the same)."""
    out = {"summary": report.summary(conn, DAY, DAY)["total"]}
    for view in ("set", "unpack"):
        out[f"product:{view}"] = sum(r["amount"] for r in report.by_product(conn, DAY, DAY, view))
        out[f"category:{view}"] = sum(r["amount"] for r in report.by_category(conn, DAY, DAY, view))
    out["date"] = sum(r["amount"] for r in report.by_date(conn, DAY, DAY))
    out["payment"] = sum(r["amount"] for r in report.by_payment(conn, DAY, DAY))
    out["hour"] = sum(r["amount"] for r in report.by_hour(conn, DAY, DAY))
    out["slips"] = sum(r["total"] for r in report.slips_in_range(conn, DAY, DAY))
    items = report.items_in_range(conn, DAY, DAY)
    out["items"] = sum(r["amount"] for r in items)
    out["parts"] = sum(r["amount"] for r in items if not r["is_set"]) + \
        sum(p["alloc_amount"] for r in items for p in r["parts"])
    return out


def assert_same(conn, expected):
    t = all_totals(conn)
    assert set(t.values()) == {expected}, t


# ------------------------------------------------------------- discount ---

def test_discount_amount_rules():
    assert m.discount_amount(10000, None) == 0
    assert m.discount_amount(10000, ("won", 500)) == 500
    assert m.discount_amount(3000, ("won", 5000)) == 3000          # never more than the total
    assert m.discount_amount(4001, ("pct", 10)) == 400             # 400.1 -> rounded down
    assert m.discount_amount(999, ("pct", 33)) == 329              # 329.67 -> 329
    assert m.discount_amount(5000, ("pct", 100)) == 5000
    for bad in (("pct", 101), ("pct", -1), ("won", -5), ("x", 1)):
        with pytest.raises(m.UserError):
            m.discount_amount(1000, bad)
    assert m.discount_text(("pct", 10)) == "10% 할인" and m.discount_text(("won", 1500)) == "1,500원 할인"


def test_discount_is_shared_out_exactly(conn, shop):
    # 콜라 1,500×1 + 버거세트 4,000×1 + 감자칩 1,000×3 = 8,500 ; 1,001원 off (odd on purpose)
    sid, _, total = m.save_slip(conn, [(shop["콜라"], 1), (shop["버거세트"], 1), (shop["감자칩"], 3)],
                                now=D, discount=1001)
    assert total == 8500 - 1001
    slip = m.get_slip(conn, sid)
    assert slip["discount"] == 1001 and slip["total"] == 7499
    items = m.get_slip_items(conn, sid)
    assert sum(it["amount"] for it in items) == 7499               # slip total = sum of lines
    assert [it["amount"] for it in items] == [1500 - 177, 4000 - 471, 3000 - 353]
    s = items[1]
    assert sum(p["alloc_amount"] for p in s["parts"]) == s["amount"]  # set parts still add up
    assert s["unit_price"] == 4000                                 # the price stays the real price
    assert_same(conn, 7499)


def test_discount_bigger_than_total_is_refused(conn, shop):
    with pytest.raises(m.UserError):
        m.save_slip(conn, [(shop["콜라"], 1)], now=D, discount=1501)
    with pytest.raises(m.UserError):
        m.save_slip(conn, [(shop["콜라"], 1)], now=D, discount=-1)
    sid, _, total = m.save_slip(conn, [(shop["콜라"], 1)], now=D, discount=1500)     # free is allowed
    assert total == 0 and m.get_slip_items(conn, sid)[0]["amount"] == 0


def test_cart_discount_and_crash_recovery(conn, shop):
    c = cart_mod.Cart(conn)
    c.add(shop["버거"], 2)                                         # 6,000
    assert c.set_discount(("pct", 10)) == 600 and c.total == 5400 and c.subtotal == 6000
    c.add(shop["콜라"])                                             # 7,500 -> 10% = 750
    assert c.discount == 750 and c.total == 6750
    # the discount survives a crash together with the cart
    rec = cart_mod.load_draft(conn)
    assert rec.discount_spec == ("pct", 10) and rec.total == 6750
    assert "10% 할인" in cart_mod.recovery_message(rec)
    c2 = cart_mod.Cart(conn)
    cart_mod.restore(c2, rec)
    assert c2.total == 6750
    with pytest.raises(m.UserError):
        c2.set_discount(("pct", 150))
    assert c2.discount_spec == ("pct", 10)                          # a bad value changes nothing
    sid, _, total = c2.checkout("카드", now=D)
    assert total == 6750 and m.get_slip(conn, sid)["discount"] == 750
    assert not cart_mod.has_draft(conn) and m.get_setting(conn, cart_mod.DRAFT_DISCOUNT) is None
    assert c2.discount_spec is None
    # removing the discount / emptying the cart drops it
    c2.add(shop["콜라"])
    c2.set_discount(("won", 300))
    c2.set_discount(None)
    assert c2.total == 1500
    c2.set_discount(("won", 300))
    c2.clear()
    assert c2.discount_spec is None and m.get_setting(conn, cart_mod.DRAFT_DISCOUNT) is None


# --------------------------------------------------------------- refund ---

def test_partial_refund_then_the_rest(conn, shop):
    sid, _, total = m.save_slip(conn, [(shop["콜라"], 3), (shop["감자칩"], 1)], now=D)   # 4,500 + 1,000
    items = {it["product_name"]: it for it in m.get_slip_items(conn, sid)}
    got = m.refund_slip(conn, sid, {items["콜라"]["id"]: 1}, now=D + dt.timedelta(minutes=5))
    assert got == 1500
    slip = m.get_slip(conn, sid)
    assert slip["refund_amount"] == 1500 and not slip["refunded"] and m.slip_status(slip) == "일부 환불"
    assert_same(conn, 4000)
    assert report.summary(conn, DAY, DAY)["count"] == 1             # still a sale
    cola = [r for r in report.by_product(conn, DAY, DAY) if r["name"] == "콜라"][0]
    assert cola["qty"] == 2 and cola["amount"] == 3000
    with pytest.raises(m.UserError):                                # only 2 left
        m.refund_slip(conn, sid, {items["콜라"]["id"]: 3})
    with pytest.raises(m.UserError):
        m.refund_slip(conn, sid, {})
    got = m.refund_slip(conn, sid, {items["콜라"]["id"]: 2, items["감자칩"]["id"]: 1})
    assert got == 4000
    slip = m.get_slip(conn, sid)
    assert slip["refunded"] == 1 and slip["refund_amount"] == total and m.slip_status(slip) == "환불"
    assert report.summary(conn, DAY, DAY) ["count"] == 0 and all_totals(conn)["summary"] == 0
    assert report.by_product(conn, DAY, DAY) == []
    with pytest.raises(m.UserError):
        m.refund_slip(conn, sid, {items["콜라"]["id"]: 1})
    refunds = m.list_refunds(conn, sid)
    assert [r["amount"] for r in refunds] == [1500, 4000]
    assert refunds[1]["items"] == [{"product_name": "콜라", "qty": 2, "amount": 3000},
                                   {"product_name": "감자칩", "qty": 1, "amount": 1000}]


def test_refunds_of_a_discounted_line_add_up_exactly(conn, shop):
    # 감자칩 1,000×7 with 1,001원 off -> line amount 5,999 (not divisible by 7)
    sid, _, total = m.save_slip(conn, [(shop["감자칩"], 7)], now=D, discount=1001)
    assert total == 5999
    it = m.get_slip_items(conn, sid)[0]
    paid = []
    for k in (2, 1, 3, 1):                                          # give back one by one
        paid.append(m.refund_slip(conn, sid, {it["id"]: k}))
    assert sum(paid) == 5999                                       # never a won more or less
    assert paid == [5999 * 2 // 7, (5999 - 1714) * 1 // 5, (5999 - 1714 - 857) * 3 // 4, 857]
    assert m.get_slip(conn, sid)["refunded"] == 1


def test_refund_a_set_keeps_both_views_equal(conn, shop):
    sid, _, total = m.save_slip(conn, [(shop["버거세트"], 3), (shop["사이다"], 1)], now=D, discount=7)
    sets = [it for it in m.get_slip_items(conn, sid) if it["is_set"]][0]
    m.refund_slip(conn, sid, {sets["id"]: 1})
    after = m.get_slip_items(conn, sid)
    s = [it for it in after if it["is_set"]][0]
    assert s["refund_qty"] == 1
    assert sum(p["refund_amount"] for p in s["parts"]) == s["refund_amount"]
    assert all(p["refund_qty"] == 1 for p in s["parts"])            # 버거 1 + 콜라 1 back
    left = total - s["refund_amount"]
    assert_same(conn, left)
    burger = [r for r in report.by_product(conn, DAY, DAY, "unpack") if r["name"] == "버거"][0]
    assert burger["qty"] == 2
    m.refund_slip(conn, sid, {sets["id"]: 2})
    s = [it for it in m.get_slip_items(conn, sid) if it["is_set"]][0]
    assert [p["alloc_amount"] - p["refund_amount"] for p in s["parts"]] == [0, 0]
    assert_same(conn, total - s["amount"])


def test_canceled_slip_cannot_be_refunded(conn, shop):
    sid, _, _ = m.save_slip(conn, [(shop["콜라"], 1)], now=D)
    m.cancel_slip(conn, sid)
    with pytest.raises(m.UserError, match="취소"):
        m.refund_slip(conn, sid, {m.get_slip_items(conn, sid)[0]["id"]: 1})
    with pytest.raises(m.UserError):
        m.refund_slip(conn, 9999, {1: 1})


def test_slip_notes_for_printing(conn, shop):
    sid, _, _ = m.save_slip(conn, [(shop["콜라"], 2)], now=D, discount=500)
    m.refund_slip(conn, sid, {m.get_slip_items(conn, sid)[0]["id"]: 1})
    notes = dict(m.slip_notes(m.get_slip(conn, sid)))
    assert notes["할인"].startswith("500원") and notes["환불"] == "1,250원 돌려줌 → 남은 금액 1,250원"


def test_exports_show_discount_and_refund(conn, shop, tmp_path):
    pytest.importorskip("openpyxl")
    from openpyxl import load_workbook
    from app import export_excel
    sid, _, _ = m.save_slip(conn, [(shop["콜라"], 2), (shop["버거"], 1)], now=D, discount=1000)  # 5,000
    m.refund_slip(conn, sid, {m.get_slip_items(conn, sid)[0]["id"]: 1})
    rep = report.build_report(conn, DAY, DAY, "테스트")
    assert rep.summary["total"] == all_totals(conn)["summary"]
    path = export_excel.export_report(rep, str(tmp_path / "r.xlsx"))
    wb = load_workbook(path, data_only=False)
    assert "전표목록" in wb.sheetnames
    p2 = export_excel.export_slip(conn, sid, str(tmp_path / "s.xlsx"))
    ws = load_workbook(p2).active
    text = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert "할인" in text and "환불" in text and "남은 금액" in text


# ------------------------------------------------------------ old files ---

def test_old_data_file_gets_the_new_columns(data_dir):
    path = paths.db_path()
    import os
    os.makedirs(os.path.dirname(path), exist_ok=True)
    raw = sqlite3.connect(path)
    raw.executescript("""
        CREATE TABLE slips (id INTEGER PRIMARY KEY AUTOINCREMENT, slip_no TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL, pay_method TEXT NOT NULL DEFAULT '현금', total INTEGER NOT NULL,
            memo TEXT DEFAULT '', canceled INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE slip_items (id INTEGER PRIMARY KEY AUTOINCREMENT, slip_id INTEGER NOT NULL,
            product_id INTEGER, product_name TEXT NOT NULL, unit_price INTEGER NOT NULL,
            qty INTEGER NOT NULL CHECK(qty > 0), amount INTEGER NOT NULL, is_set INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE slip_item_parts (id INTEGER PRIMARY KEY AUTOINCREMENT, slip_item_id INTEGER NOT NULL,
            product_id INTEGER, product_name TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty > 0),
            alloc_amount INTEGER NOT NULL);
        INSERT INTO slips(slip_no, created_at, total) VALUES ('20261204-0001', '2026-12-04 10:00:00', 3000);
        INSERT INTO slip_items(slip_id, product_name, unit_price, qty, amount) VALUES (1, '콜라', 1500, 2, 3000);
    """)
    raw.commit()
    raw.close()
    conn = db.connect(path)
    try:
        slip = m.get_slip(conn, 1)
        assert (slip["discount"], slip["refund_amount"], slip["refunded"]) == (0, 0, 0)
        assert report.summary(conn, DAY, DAY)["total"] == 3000
        assert m.refund_slip(conn, 1, {1: 1}) == 1500
        assert report.summary(conn, DAY, DAY)["total"] == 1500
    finally:
        conn.close()
