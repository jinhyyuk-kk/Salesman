"""Set menus with choices (고르는 메뉴), categories and old-file migration."""
import sqlite3

import pytest

from app import cart as c, db, models as m, report as r


@pytest.fixture
def choice_set(conn, shop):
    """버거 + (콜라 / 사이다 중 고르기) — 4,000원"""
    sid = m.create_set(conn, "골라세트", 4000, [(shop["버거"], 1), ([shop["콜라"], shop["사이다"]], 1)])
    return sid


def test_create_choice_set_slots(conn, shop, choice_set):
    slots = m.get_set_slots(conn, choice_set)
    assert [([o["name"] for o in s["options"]], s["qty"]) for s in slots] == [(["버거"], 1), (["콜라", "사이다"], 1)]
    assert m.set_has_choice(conn, choice_set) and not m.set_has_choice(conn, shop["버거세트"])
    assert m.set_components(conn, choice_set) == [(shop["버거"], 1), ([shop["콜라"], shop["사이다"]], 1)]
    assert m.default_choices(conn, choice_set) == (shop["버거"], shop["콜라"])


def test_choice_set_validation(conn, shop):
    with pytest.raises(m.UserError, match="같은 상품이 두 번"):
        m.create_set(conn, "x", 1000, [(shop["버거"], 1), ([shop["콜라"], shop["콜라"]], 1)])
    with pytest.raises(m.UserError, match="세트 안에 다른 세트"):
        m.create_set(conn, "x", 1000, [(shop["버거"], 1), ([shop["콜라"], shop["버거세트"]], 1)])
    with pytest.raises(m.UserError, match="2개 이상"):
        m.create_set(conn, "x", 1000, [([shop["콜라"], shop["사이다"]], 1)])
    # one choice slot with qty 2 is enough (2 drinks of the same pick)
    m.create_set(conn, "음료두개", 2500, [([shop["콜라"], shop["사이다"]], 2)])


def test_same_product_in_two_choice_slots(conn, shop):
    sid = m.create_set(conn, "음료둘", 2800, [([shop["콜라"], shop["사이다"]], 1), ([shop["콜라"], shop["사이다"]], 1)])
    slip, _, _ = m.save_slip(conn, [(sid, 1, (shop["콜라"], shop["사이다"]))])
    parts = m.get_slip_items(conn, slip)[0]["parts"]
    assert [(p["product_name"], p["alloc_amount"]) for p in parts] == [("콜라", 1400), ("사이다", 1400)]


def test_sell_with_choice_writes_chosen_parts(conn, shop, choice_set):
    slip, _, total = m.save_slip(conn, [(choice_set, 3, (shop["버거"], shop["사이다"]))])
    parts = m.get_slip_items(conn, slip)[0]["parts"]
    assert [(p["product_name"], p["qty"]) for p in parts] == [("버거", 3), ("사이다", 3)]
    assert sum(p["alloc_amount"] for p in parts) == total == 12000
    # default (no choices) = first option
    slip2, _, _ = m.save_slip(conn, [(choice_set, 1)])
    assert [p["product_name"] for p in m.get_slip_items(conn, slip2)[0]["parts"]] == ["버거", "콜라"]


def test_bad_choices_rejected(conn, shop, choice_set):
    with pytest.raises(m.UserError, match="다시 골라"):
        m.save_slip(conn, [(choice_set, 1, (shop["버거"], shop["감자칩"]))])   # not an option
    with pytest.raises(m.UserError, match="다시 골라"):
        m.save_slip(conn, [(choice_set, 1, (shop["버거"],))])                 # wrong length
    assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 0


def test_report_unpack_counts_chosen_drink(conn, shop, choice_set):
    m.save_slip(conn, [(choice_set, 1, (shop["버거"], shop["콜라"])),
                       (choice_set, 2, (shop["버거"], shop["사이다"]))])
    import datetime as dt
    d = dt.date.today()
    rows = {x["name"]: (x["qty"], x["amount"]) for x in r.by_product(conn, d, d, view="unpack")}
    assert rows["콜라"][0] == 1 and rows["사이다"][0] == 2 and rows["버거"][0] == 3
    total_set = sum(x["amount"] for x in r.by_product(conn, d, d, view="set"))
    assert sum(a for _, a in rows.values()) == total_set == 12000


def test_cart_choices_are_separate_rows_and_autosaved(conn, shop, choice_set):
    cart = c.Cart(conn)
    cart.add(choice_set, choices=(shop["버거"], shop["콜라"]))
    cart.add(choice_set, choices=(shop["버거"], shop["사이다"]))
    cart.add(choice_set, choices=(shop["버거"], shop["콜라"]))
    assert [(ln.qty, ln.parts) for ln in cart.lines] == [(2, [("버거", 1), ("콜라", 1)]),
                                                         (1, [("버거", 1), ("사이다", 1)])]
    rows = conn.execute("SELECT qty, choices FROM cart_draft ORDER BY pos").fetchall()
    assert [tuple(x) for x in rows] == [(2, f"{shop['버거']},{shop['콜라']}"), (1, f"{shop['버거']},{shop['사이다']}")]
    rec = c.load_draft(conn)
    assert [(ln.qty, ln.choices) for ln in rec.lines] == [(2, (shop["버거"], shop["콜라"])),
                                                          (1, (shop["버거"], shop["사이다"]))]
    slip, _, total = cart.checkout()
    assert total == 12000
    names = [p["product_name"] for it in m.get_slip_items(conn, slip) for p in it["parts"]]
    assert names == ["버거", "콜라", "버거", "사이다"]


def test_hiding_a_choice_keeps_set_but_drops_menu(conn, shop, choice_set):
    cart = c.Cart(conn)
    cart.add(choice_set, choices=(shop["버거"], shop["사이다"]))
    assert m.sets_broken_by_hiding(conn, shop["사이다"]) == []
    assert m.hide_product(conn, shop["사이다"]) == []           # set stays on sale
    assert m.get_product(conn, choice_set)["active"] == 1
    assert m.default_choices(conn, choice_set) == (shop["버거"], shop["콜라"])
    # the draft row with 사이다 cannot be restored
    rec = c.load_draft(conn)
    assert rec.lines == [] and rec.skipped == ["골라세트 (세트 메뉴가 바뀜)"]
    # hiding the only remaining drink hides the set too
    assert [s["name"] for s in m.sets_broken_by_hiding(conn, shop["콜라"])] == ["버거세트", "골라세트"]
    assert sorted(m.hide_product(conn, shop["콜라"])) == ["골라세트", "버거세트"]


def test_editing_choices_does_not_change_past_slips(conn, shop, choice_set):
    slip, _, _ = m.save_slip(conn, [(choice_set, 1, (shop["버거"], shop["사이다"]))])
    m.update_set(conn, choice_set, "골라세트", 4500, [(shop["버거"], 1), (shop["감자칩"], 1)])
    parts = m.get_slip_items(conn, slip)[0]["parts"]
    assert [p["product_name"] for p in parts] == ["버거", "사이다"]


def test_discount_text_range(conn, shop):
    comps = [(shop["버거"], 1), ([shop["콜라"], shop["감자칩"]], 1)]
    assert m.regular_range(conn, comps) == (4000, 4500)
    assert m.set_discount_text((4000, 4500), 3800) == "정가 합계 4,000~4,500원 → 세트 3,800원 (고르는 메뉴에 따라 200~700원 할인)"
    assert m.set_discount_text((4500, 4500), 4000) == "정가 합계 4,500원 → 세트 4,000원 (500원 할인)"


# ------------------------------------------------------------- categories

def test_categories_add_rename_delete_move(conn, shop):
    names = m.category_names(conn)
    assert names[:4] == ["음료", "과자", "음식", "세트"] and names[-1] == "기타"
    assert m.add_category(conn, " 아이스  크림 ") == "아이스 크림"
    assert m.category_names(conn)[-2:] == ["아이스 크림", "기타"]
    with pytest.raises(m.UserError, match="이미 있어요"):
        m.add_category(conn, "음료")
    with pytest.raises(m.UserError, match="넣어 주세요"):
        m.add_category(conn, "  ")
    m.rename_category(conn, "음료", "마실거리")
    assert m.get_product(conn, shop["콜라"])["category"] == "마실거리"
    with pytest.raises(m.UserError):
        m.rename_category(conn, "기타", "그외")
    with pytest.raises(m.UserError):
        m.delete_category(conn, "세트")
    assert m.delete_category(conn, "마실거리") == 2
    assert m.get_product(conn, shop["콜라"])["category"] == "기타"
    assert "마실거리" not in m.category_names(conn)
    assert m.move_category(conn, "아이스 크림", -1)
    assert m.category_names(conn).index("아이스 크림") < m.category_names(conn).index("세트")
    # Sell filter follows the category order
    m.add_product(conn, "바닐라콘", 1200, "아이스 크림")
    sell = m.categories(conn)
    assert sell.index("아이스 크림") < sell.index("세트")


def test_new_category_from_product_is_registered(conn):
    m.add_product(conn, "연필", 500, "문구")
    assert "문구" in m.category_names(conn) and m.category_names(conn)[-1] == "기타"


# -------------------------------------------------------------- migration

OLD_SCHEMA = """
CREATE TABLE products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
  price INTEGER NOT NULL, category TEXT NOT NULL DEFAULT '기타', is_set INTEGER NOT NULL DEFAULT 0,
  is_quick INTEGER NOT NULL DEFAULT 1, quick_order INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE set_items (set_id INTEGER NOT NULL REFERENCES products(id),
  product_id INTEGER NOT NULL REFERENCES products(id), qty INTEGER NOT NULL CHECK(qty > 0),
  PRIMARY KEY (set_id, product_id));
CREATE TABLE cart_draft (pos INTEGER PRIMARY KEY, product_id INTEGER NOT NULL,
  qty INTEGER NOT NULL CHECK(qty > 0), unit_price INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
INSERT INTO products(id, name, price, category) VALUES (1,'콜라',1500,'음료'),(2,'버거',3000,'분식');
INSERT INTO products(id, name, price, category, is_set) VALUES (3,'버거세트',4000,'세트',1);
INSERT INTO set_items VALUES (3,2,1),(3,1,2);
INSERT INTO cart_draft(pos, product_id, qty, unit_price) VALUES (1,3,1,4000);
"""


def test_old_file_is_migrated(tmp_path):
    path = str(tmp_path / "old.db")
    raw = sqlite3.connect(path)
    raw.executescript(OLD_SCHEMA)
    raw.commit()
    raw.close()
    conn = db.connect(path)
    slots = m.get_set_slots(conn, 3)
    assert [([o["name"] for o in s["options"]], s["qty"]) for s in slots] == [(["버거"], 1), (["콜라"], 2)]
    assert "분식" in m.category_names(conn)
    rec = c.load_draft(conn)            # old draft without choices still loads
    assert [(ln.name, ln.parts) for ln in rec.lines] == [("버거세트", [("버거", 1), ("콜라", 2)])]
    db.init_db(conn)                    # running again changes nothing
    assert len(m.get_set_items(conn, 3)) == 2
    conn.close()
