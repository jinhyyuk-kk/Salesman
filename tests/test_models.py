import datetime as dt
import os
import sqlite3

import pytest

from app import db, models as m, paths


def test_pragmas(conn):
    assert db.check_pragmas(conn) == db.EXPECTED_PRAGMAS


def test_add_edit_hide_product(conn):
    pid = m.add_product(conn, "  콜라 ", "1,500원", "음료")
    p = m.get_product(conn, pid)
    assert (p["name"], p["price"], p["category"], p["active"]) == ("콜라", 1500, "음료", 1)
    m.update_product(conn, pid, "콜라 큰것", 2000, "음료", is_quick=False)
    p = m.get_product(conn, pid)
    assert (p["name"], p["price"], p["is_quick"]) == ("콜라 큰것", 2000, 0)
    m.hide_product(conn, pid)
    assert m.get_product(conn, pid)["active"] == 0
    assert m.list_products(conn) == []
    assert len(m.list_products(conn, include_hidden=True)) == 1
    m.show_product(conn, pid)
    assert m.get_product(conn, pid)["active"] == 1


def test_empty_category_becomes_default(conn):
    pid = m.add_product(conn, "사탕", 500, "  ")
    assert m.get_product(conn, pid)["category"] == "기타"


@pytest.mark.parametrize("bad", ["-100", "abc", "", "1500.5", -1, 1.5, None])
def test_reject_bad_price(conn, bad):
    with pytest.raises(m.UserError) as e:
        m.add_product(conn, "과자", bad)
    assert "숫자" in str(e.value)


def test_reject_duplicate_and_empty_name(conn):
    m.add_product(conn, "콜라", 1500)
    with pytest.raises(m.UserError) as e:
        m.add_product(conn, "콜라", 1000)
    assert "이미 있는" in str(e.value)
    with pytest.raises(m.UserError):
        m.add_product(conn, "   ", 1000)
    other = m.add_product(conn, "사이다", 1500)
    with pytest.raises(m.UserError):
        m.update_product(conn, other, "콜라", 1500)


@pytest.mark.parametrize("value,expected", [
    (1500, 1500), ("1500", 1500), ("1,500", 1500), ("1500원", 1500),
    (" 1,500 원 ", 1500), (1500.0, 1500), ("1500.0", 1500), (0, 0)])
def test_parse_price_ok(value, expected):
    assert m.parse_price(value) == expected


@pytest.mark.parametrize("value", [1500.5, "1500.5", -1, "-5", "abc", "", None, True, "1e3"])
def test_parse_price_bad(value):
    with pytest.raises(ValueError):
        m.parse_price(value)


def test_saved_slip_total_equals_items(conn, shop):
    sid, no, total = m.save_slip(conn, [(shop["콜라"], 3), (shop["감자칩"], 2)], "카드")
    items = m.get_slip_items(conn, sid)
    assert total == 1500 * 3 + 1000 * 2
    assert sum(i["amount"] for i in items) == total
    assert m.get_slip(conn, sid)["total"] == total
    assert m.get_slip(conn, sid)["pay_method"] == "카드"


def test_slip_numbers_restart_each_day(conn, shop):
    d1 = dt.datetime(2026, 11, 28, 10, 0, 0)
    d2 = dt.datetime(2026, 11, 29, 9, 0, 0)
    nos = [m.save_slip(conn, [(shop["콜라"], 1)], now=d1)[1] for _ in range(3)]
    assert nos == ["20261128-0001", "20261128-0002", "20261128-0003"]
    assert m.save_slip(conn, [(shop["콜라"], 1)], now=d2)[1] == "20261129-0001"
    assert m.save_slip(conn, [(shop["콜라"], 1)], now=d1)[1] == "20261128-0004"


def test_price_change_does_not_change_past_slip(conn, shop):
    sid, _, total = m.save_slip(conn, [(shop["콜라"], 2)])
    m.update_product(conn, shop["콜라"], "펩시", 9999, "음료")
    items = m.get_slip_items(conn, sid)
    assert items[0]["product_name"] == "콜라"
    assert items[0]["unit_price"] == 1500
    assert m.get_slip(conn, sid)["total"] == total == 3000


def test_cancel_slip(conn, shop):
    sid, _, _ = m.save_slip(conn, [(shop["콜라"], 1)])
    m.cancel_slip(conn, sid)
    assert m.get_slip(conn, sid)["canceled"] == 1
    with pytest.raises(m.UserError):
        m.cancel_slip(conn, 9999)


def test_save_slip_rejects_empty_and_bad_pay(conn, shop):
    with pytest.raises(m.UserError):
        m.save_slip(conn, [])
    with pytest.raises(m.UserError):
        m.save_slip(conn, [(shop["콜라"], 1)], "외상")


def test_save_slip_is_atomic(conn, shop):
    """A failure in the middle leaves no slip and keeps the cart draft."""
    conn.execute("INSERT INTO cart_draft(pos, product_id, qty) VALUES (1, ?, 1)", (shop["콜라"],))
    with pytest.raises(m.UserError):
        m.save_slip(conn, [(shop["콜라"], 1), (99999, 1)])
    assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM slip_items").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM cart_draft").fetchone()[0] == 1
    m.save_slip(conn, [(shop["콜라"], 1)])
    assert conn.execute("SELECT COUNT(*) FROM cart_draft").fetchone()[0] == 0


def test_list_slips_by_day_and_paging(conn, shop):
    day = dt.datetime(2026, 12, 1, 8, 0, 0)
    for i in range(5):
        m.save_slip(conn, [(shop["콜라"], 1)], now=day + dt.timedelta(minutes=i))
    m.save_slip(conn, [(shop["콜라"], 1)], now=dt.datetime(2026, 12, 2, 0, 0, 0))
    assert m.count_slips(conn, day.date()) == 5
    page1 = m.list_slips(conn, day.date(), limit=3)
    page2 = m.list_slips(conn, day.date(), limit=3, offset=3)
    assert len(page1) == 3 and len(page2) == 2
    plan = " ".join(r[3] for r in conn.execute(
        "EXPLAIN QUERY PLAN SELECT * FROM slips WHERE created_at >= ? AND created_at < ?",
        ("2026-12-01 00:00:00", "2026-12-02 00:00:00")))
    assert "idx_slips_created" in plan


def test_move_quick(conn):
    a = m.add_product(conn, "가", 100)
    b = m.add_product(conn, "나", 100)
    c = m.add_product(conn, "다", 100)
    assert [p["id"] for p in m.quick_products(conn)] == [a, b, c]
    assert m.move_quick(conn, c, -1)
    assert [p["id"] for p in m.quick_products(conn)] == [a, c, b]
    assert not m.move_quick(conn, a, -1)
    assert m.move_quick(conn, a, +1)
    assert [p["id"] for p in m.quick_products(conn)] == [c, a, b]


def test_password_never_plaintext(conn):
    m.set_password(conn, "1234abcd")
    stored = m.get_setting(conn, "admin_password")
    assert "1234abcd" not in stored
    assert stored.startswith("pbkdf2_sha256$")
    raw = open(paths.db_path(), "rb").read()
    conn.execute("PRAGMA wal_checkpoint(FULL)")
    raw += open(paths.db_path(), "rb").read()
    assert b"1234abcd" not in raw
    assert m.check_password(conn, "1234abcd")
    assert not m.check_password(conn, "wrong")
    with pytest.raises(m.UserError):
        m.set_password(conn, "12")


def _dump(conn):
    out = {}
    for t in ("products", "set_items", "slips", "slip_items", "slip_item_parts", "settings"):
        out[t] = [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")]
    return out


def test_backup_restore_identical(conn, shop):
    m.save_slip(conn, [(shop["버거세트"], 2), (shop["콜라"], 1)])
    m.set_setting(conn, "shop_name", "우리 반 장터")
    before = _dump(conn)
    path = db.make_backup(conn, "sales")
    assert os.path.basename(path).startswith("sales_")
    # change things after the backup
    m.save_slip(conn, [(shop["콜라"], 5)])
    m.add_product(conn, "새상품", 10)
    assert _dump(conn) != before
    db.restore_from(path, conn)
    assert _dump(conn) == before
    assert db.check_pragmas(conn) == db.EXPECTED_PRAGMAS


def test_restore_rejects_non_app_file(conn, tmp_path):
    bad = tmp_path / "x.db"
    c = sqlite3.connect(bad)
    c.execute("CREATE TABLE foo(a)")
    c.close()
    with pytest.raises(ValueError):
        db.restore_from(str(bad), conn)


def test_backup_prune_keeps_latest(conn):
    base = dt.datetime(2026, 1, 1, 0, 0, 0)
    for i in range(13):
        db.make_backup(conn, "auto", keep=10, now=base + dt.timedelta(seconds=i))
    files = db.list_backups("auto")
    assert len(files) == 10
    assert os.path.basename(files[0]) == "auto_20260101_000012.db"
