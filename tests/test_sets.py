import itertools
import random

import pytest

from app import models as m


def test_create_set_and_items(conn, shop):
    s = m.get_product(conn, shop["버거세트"])
    assert s["is_set"] == 1 and s["category"] == "세트" and s["price"] == 4000
    items = m.get_set_items(conn, shop["버거세트"])
    assert [(i["name"], i["qty"]) for i in items] == [("버거", 1), ("콜라", 1)]
    regular = m.regular_total(conn, [(i["product_id"], i["qty"]) for i in items])
    assert regular == 4500
    assert m.set_discount_text(regular, 4000) == "정가 합계 4,500원 → 세트 4,000원 (500원 할인)"
    assert "비싸요" in m.set_discount_text(4500, 5000)


def test_reject_set_in_set(conn, shop):
    with pytest.raises(m.UserError) as e:
        m.create_set(conn, "큰세트", 6000, [(shop["버거세트"], 1), (shop["콜라"], 1)])
    assert str(e.value) == "세트 안에 다른 세트는 넣을 수 없어요."


def test_reject_fewer_than_two_units(conn, shop):
    with pytest.raises(m.UserError) as e:
        m.create_set(conn, "혼자세트", 1000, [(shop["콜라"], 1)])
    assert str(e.value) == "세트에는 상품이 2개 이상 들어가야 해요."
    with pytest.raises(m.UserError):
        m.create_set(conn, "빈세트", 1000, [])
    # 2 of the same item is fine
    sid = m.create_set(conn, "콜라2개", 2800, [(shop["콜라"], 2)])
    assert m.get_set_items(conn, sid)[0]["qty"] == 2
    # duplicates in the list are merged
    sid2 = m.create_set(conn, "콜라1+1", 2800, [(shop["콜라"], 1), (shop["콜라"], 1)])
    assert [(i["qty"]) for i in m.get_set_items(conn, sid2)] == [2]


def test_reject_hidden_component(conn, shop):
    m.hide_product(conn, shop["감자칩"])
    with pytest.raises(m.UserError):
        m.create_set(conn, "과자세트", 2000, [(shop["감자칩"], 1), (shop["콜라"], 1)])


def test_edit_set(conn, shop):
    m.update_set(conn, shop["버거세트"], "버거세트", 4200,
                 [(shop["버거"], 1), (shop["사이다"], 1), (shop["감자칩"], 1)])
    items = m.get_set_items(conn, shop["버거세트"])
    assert [i["name"] for i in items] == ["버거", "사이다", "감자칩"]
    assert m.get_product(conn, shop["버거세트"])["price"] == 4200
    with pytest.raises(m.UserError):
        m.update_set(conn, shop["버거세트"], "버거세트", 4200, [(shop["버거"], 1)])
    # a failed update leaves the old contents
    assert len(m.get_set_items(conn, shop["버거세트"])) == 3


def test_hiding_component_hides_set(conn, shop):
    assert [s["name"] for s in m.sets_containing(conn, shop["콜라"])] == ["버거세트"]
    hidden = m.hide_product(conn, shop["콜라"])
    assert hidden == ["버거세트"]
    assert m.get_product(conn, shop["버거세트"])["active"] == 0
    with pytest.raises(m.UserError):
        m.show_product(conn, shop["버거세트"])  # component still hidden
    m.show_product(conn, shop["콜라"])
    m.show_product(conn, shop["버거세트"])
    assert m.get_product(conn, shop["버거세트"])["active"] == 1


def test_hide_set_itself(conn, shop):
    m.hide_product(conn, shop["버거세트"])
    assert m.get_product(conn, shop["버거세트"])["active"] == 0
    assert m.get_product(conn, shop["콜라"])["active"] == 1


@pytest.mark.parametrize("amount,weights,expected", [
    (4000, [3000, 1500], [2667, 1333]),
    (4001, [1000, 1000, 1000], [1334, 1334, 1333]),
    (4000, [0, 0], [2000, 2000]),
    (5, [0, 0, 0], [2, 2, 1]),
    (0, [100, 200], [0, 0]),
    (1, [1, 1, 1], [1, 0, 0]),
])
def test_allocate_examples(amount, weights, expected):
    got = m.allocate(amount, weights)
    assert got == expected
    assert sum(got) == amount


def test_allocate_zero_prices_split_by_qty():
    assert m.allocate(3000, [0, 0], [2, 1]) == [2000, 1000]


def test_allocate_always_sums_exactly():
    rnd = random.Random(42)
    for _ in range(3000):
        n = rnd.randint(1, 6)
        weights = [rnd.choice([0, rnd.randint(1, 9999)]) for _ in range(n)]
        qtys = [rnd.randint(1, 5) for _ in range(n)]
        amount = rnd.randint(0, 1_000_000)
        out = m.allocate(amount, weights, qtys)
        assert sum(out) == amount
        assert all(isinstance(x, int) and x >= 0 for x in out)


def test_selling_set_writes_parts_odd_amount(conn, shop):
    # 3 components, odd price 4,001원
    sid = m.create_set(conn, "삼총사", 4001,
                       [(shop["콜라"], 1), (shop["사이다"], 1), (shop["감자칩"], 1)])
    slip_id, _, total = m.save_slip(conn, [(sid, 3)])
    assert total == 12003
    items = m.get_slip_items(conn, slip_id)
    assert len(items) == 1 and items[0]["is_set"] == 1
    parts = items[0]["parts"]
    assert [(p["product_name"], p["qty"]) for p in parts] == [("콜라", 3), ("사이다", 3), ("감자칩", 3)]
    assert sum(p["alloc_amount"] for p in parts) == items[0]["amount"] == 12003
    # weights 1500:1500:1000 of 12003 -> 4501.125, 4501.125, 3000.75 -> leftover to biggest remainder
    assert [p["alloc_amount"] for p in parts] == [4501, 4501, 3001]


def test_parts_sum_exactly_for_many_amounts(conn, shop):
    for price, qty in itertools.product([1, 7, 999, 4001, 10001], [1, 2, 3, 7]):
        m.update_set(conn, shop["버거세트"], "버거세트", price,
                     [(shop["버거"], 1), (shop["콜라"], 2), (shop["감자칩"], 1)])
        slip_id, _, _ = m.save_slip(conn, [(shop["버거세트"], qty)])
        it = m.get_slip_items(conn, slip_id)[0]
        assert sum(p["alloc_amount"] for p in it["parts"]) == it["amount"] == price * qty


def test_editing_set_later_does_not_change_past_slips(conn, shop):
    slip_id, _, total = m.save_slip(conn, [(shop["버거세트"], 1)])
    before = m.get_slip_items(conn, slip_id)
    m.update_set(conn, shop["버거세트"], "새버거세트", 9000,
                 [(shop["버거"], 2), (shop["사이다"], 1)])
    m.update_product(conn, shop["콜라"], "콜라", 5000, "음료")
    after = m.get_slip_items(conn, slip_id)
    assert after == before
    assert after[0]["product_name"] == "버거세트" and after[0]["amount"] == 4000
    assert [p["product_name"] for p in after[0]["parts"]] == ["버거", "콜라"]
    assert m.get_slip(conn, slip_id)["total"] == total
