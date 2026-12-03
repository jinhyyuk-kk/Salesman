import datetime as dt

import pytest

from app import models as m, report as r

D1 = dt.datetime(2026, 11, 30, 10, 15, 0)   # Monday
D2 = dt.datetime(2026, 12, 1, 14, 40, 0)    # Tuesday
D3 = dt.datetime(2026, 12, 3, 9, 5, 0)      # Thursday


@pytest.fixture
def sales(conn, shop):
    """Hand-checkable data set.
    D1: 콜라×2 (3,000) 현금                                   = 3,000
    D2: 버거세트×2 (8,000) + 감자칩×1 (1,000) 카드           = 9,000
    D2: 사이다×1 (1,500) 계좌이체 — CANCELED (ignored)
    D3: 버거×1 (3,000) + 콜라×1 (1,500) 현금                 = 4,500
    D3: 버거세트×1 (4,000) 현금                               = 4,000
    """
    m.save_slip(conn, [(shop["콜라"], 2)], "현금", now=D1)
    m.save_slip(conn, [(shop["버거세트"], 2), (shop["감자칩"], 1)], "카드", now=D2)
    sid, _, _ = m.save_slip(conn, [(shop["사이다"], 1)], "계좌이체", now=D2 + dt.timedelta(minutes=5))
    m.cancel_slip(conn, sid)
    m.save_slip(conn, [(shop["버거"], 1), (shop["콜라"], 1)], "현금", now=D3)
    m.save_slip(conn, [(shop["버거세트"], 1)], "현금", now=D3 + dt.timedelta(hours=3))
    return shop


ALL = (dt.date(2026, 11, 1), dt.date(2026, 12, 31))


def test_summary(conn, sales):
    s = r.summary(conn, *ALL)
    assert s == {"total": 20500, "count": 4, "avg": 5125, "best": "버거세트", "best_qty": 3}


def test_summary_empty(conn, shop):
    s = r.summary(conn, *ALL)
    assert s["total"] == 0 and s["count"] == 0 and s["avg"] == 0 and s["best"] == "-"


def test_period_filter(conn, sales):
    assert r.summary(conn, D2.date(), D2.date())["total"] == 9000
    assert r.summary(conn, D1.date(), D2.date())["total"] == 12000
    assert r.summary(conn, D3.date(), D3.date())["total"] == 8500
    # reversed range is accepted
    assert r.summary(conn, D3.date(), D1.date())["total"] == 20500


def test_by_date(conn, sales):
    rows = r.by_date(conn, *ALL)
    assert [(x["day"], x["count"], x["amount"]) for x in rows] == [
        ("2026-11-30", 1, 3000), ("2026-12-01", 1, 9000), ("2026-12-03", 2, 8500)]


def test_by_payment(conn, sales):
    rows = {x["name"]: (x["count"], x["amount"]) for x in r.by_payment(conn, *ALL)}
    assert rows == {"현금": (3, 11500), "카드": (1, 9000)}


def test_by_hour(conn, sales):
    rows = [(x["hour"], x["amount"]) for x in r.by_hour(conn, *ALL)]
    assert rows == [(9, 4500), (10, 3000), (12, 4000), (14, 9000)]


def test_by_product_set_view(conn, sales):
    rows = {x["name"]: (x["category"], x["qty"], x["amount"]) for x in r.by_product(conn, *ALL)}
    assert rows == {
        "버거세트": ("세트", 3, 12000),
        "콜라": ("음료", 3, 4500),
        "버거": ("음식", 1, 3000),
        "감자칩": ("과자", 1, 1000),
    }
    assert sum(x["amount"] for x in r.by_product(conn, *ALL)) == 20500


def test_by_product_unpacked(conn, sales):
    # set 4,000 = 버거 3,000 : 콜라 1,500 -> 2,667 / 1,333 per set amount
    # D2: 8,000 -> 5,333 / 2,667 ; D3: 4,000 -> 2,667 / 1,333
    rows = {x["name"]: (x["qty"], x["amount"]) for x in r.by_product(conn, *ALL, view="unpack")}
    assert rows == {
        "버거": (1 + 2 + 1, 3000 + 5333 + 2667),
        "콜라": (3 + 2 + 1, 4500 + 2667 + 1333),
        "감자칩": (1, 1000),
    }


def test_grand_total_same_in_both_views(conn, sales):
    a = sum(x["amount"] for x in r.by_product(conn, *ALL, view="set"))
    b = sum(x["amount"] for x in r.by_product(conn, *ALL, view="unpack"))
    c = sum(x["amount"] for x in r.by_category(conn, *ALL, view="set"))
    d = sum(x["amount"] for x in r.by_category(conn, *ALL, view="unpack"))
    assert a == b == c == d == r.summary(conn, *ALL)["total"] == 20500


def test_by_category(conn, sales):
    rows = {x["name"]: x["amount"] for x in r.by_category(conn, *ALL)}
    assert rows == {"세트": 12000, "음료": 4500, "음식": 3000, "과자": 1000}
    rows = {x["name"]: x["amount"] for x in r.by_category(conn, *ALL, view="unpack")}
    assert rows == {"음식": 11000, "음료": 8500, "과자": 1000}


def test_by_set(conn, sales):
    assert [(x["name"], x["qty"], x["amount"]) for x in r.by_set(conn, *ALL)] == [("버거세트", 3, 12000)]


def test_share_is_display_only(conn, sales):
    rows = r.by_product(conn, *ALL)
    assert abs(sum(x["share"] for x in rows) - 100.0) < 1e-9


def test_detail_rows(conn, sales):
    slips = r.slips_in_range(conn, *ALL)
    assert len(slips) == 4 and sum(s["total"] for s in slips) == 20500
    items = r.items_in_range(conn, *ALL)
    sets = [i for i in items if i["is_set"]]
    assert len(sets) == 2
    for it in sets:
        assert sum(p["alloc_amount"] for p in it["parts"]) == it["amount"]


def test_periods():
    d = dt.date(2026, 12, 3)
    assert r.today(d) == (d, d)
    assert r.this_week(d) == (dt.date(2026, 11, 30), dt.date(2026, 12, 6))
    assert r.this_month(d) == (dt.date(2026, 12, 1), dt.date(2026, 12, 31))
    assert r.this_month(dt.date(2027, 2, 10)) == (dt.date(2027, 2, 1), dt.date(2027, 2, 28))
    assert r.period_text(d, d) == "2026-12-03(목)"


def test_range_query_uses_index(conn):
    plan = " ".join(row[3] for row in conn.execute(
        "EXPLAIN QUERY PLAN SELECT SUM(total) FROM slips s WHERE " + r._WHERE,
        r.range_args(dt.date(2026, 12, 1), dt.date(2026, 12, 31))))
    assert "idx_slips_created" in plan


def test_build_report(conn, sales):
    rep = r.build_report(conn, *ALL, shop="장터")
    assert rep.summary["total"] == 20500
    assert len(rep.slips) == 4 and rep.by_set[0]["name"] == "버거세트"
