import time

import pytest
from openpyxl import Workbook, load_workbook

from app import importer as im, models as m


def write_xlsx(path, products=None, sets=None, product_headers=None, set_headers=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "상품"
    ws.append(product_headers or ["상품명", "가격", "분류", "빠른버튼(O/X)"])
    for r in products or []:
        ws.append(list(r))
    if sets is not None:
        ws2 = wb.create_sheet("세트")
        ws2.append(set_headers or ["세트이름", "세트가격", "구성상품", "수량"])
        for r in sets:
            ws2.append(list(r))
    wb.save(path)
    return str(path)


def test_template_round_trip(conn, tmp_path):
    path = tmp_path / "상품_양식.xlsx"
    im.make_template(str(path))
    wb = load_workbook(path)
    assert wb.sheetnames == ["상품", "세트", "사용법"]
    ws = wb["상품"]
    assert [c.value for c in ws[1]] == ["상품명", "가격", "분류", "빠른버튼(O/X)"]
    assert ws.freeze_panes == "A2"
    assert ws["A2"].font.italic and ws["A1"].font.bold
    # unchanged template -> nothing to import
    plan = im.read_file(str(path), conn)
    assert plan.products == [] and plan.sets == []
    # fill with test data
    ws.append(["바나나우유", 1300, "음료", "O"])
    ws.append(["새우깡", "1,200원", "과자", "X"])
    ws.append(["김밥", 2500.0, None, None])
    wsets = wb["세트"]
    assert [c.value for c in wsets[1]] == ["세트이름", "세트가격", "구성상품"]
    wsets.append(["간식세트", 3000, "바나나우유, 새우깡*2"])
    wb.save(path)
    plan = im.read_file(str(path), conn)
    assert plan.problem_count == 0, plan.messages()
    assert plan.summary_text() == "새 상품 3개, 바뀔 상품 0개, 새 세트 1개, 문제 0개"
    res = im.apply_plan(conn, plan)
    assert im.result_text(res) == "상품 4개를 넣었어요!"
    got = {p["name"]: (p["price"], p["category"], p["is_quick"], p["is_set"])
           for p in m.list_products(conn)}
    assert got == {
        "바나나우유": (1300, "음료", 1, 0),
        "새우깡": (1200, "과자", 0, 0),
        "김밥": (2500, "기타", 1, 0),
        "간식세트": (3000, "세트", 1, 1),
    }
    sid = m.get_product_by_name(conn, "간식세트")["id"]
    assert [(c["name"], c["qty"]) for c in m.get_set_items(conn, sid)] == [("바나나우유", 1), ("새우깡", 2)]
    assert res["backup"] and "before_import_" in res["backup"]


@pytest.mark.parametrize("row,msg", [
    ([None, 1000, "과자", "O"], "3번째 줄: 상품 이름이 비어 있어요."),
    (["과자A", "1500.5", "과자", "O"], "3번째 줄: 가격은 0 이상 숫자만 넣어 주세요."),
    (["과자A", 1500.5, "과자", "O"], "3번째 줄: 가격은 0 이상 숫자만 넣어 주세요."),
    (["과자A", -100, "과자", "O"], "3번째 줄: 가격은 0 이상 숫자만 넣어 주세요."),
    (["과자A", "비쌈", "과자", "O"], "3번째 줄: 가격은 0 이상 숫자만 넣어 주세요."),
    (["과자A", None, "과자", "O"], "3번째 줄: 가격은 0 이상 숫자만 넣어 주세요."),
])
def test_bad_values_with_row_numbers(conn, tmp_path, row, msg):
    path = write_xlsx(tmp_path / "a.xlsx", [["좋은상품", 1000, "음료", "O"], row])
    plan = im.read_file(path, conn)
    assert plan.messages() == [msg]
    assert plan.count("new") == 1 and plan.count("error") == 1
    im.apply_plan(conn, plan, backup=False)
    assert [p["name"] for p in m.list_products(conn)] == ["좋은상품"]


def test_accepted_price_forms(conn, tmp_path):
    path = write_xlsx(tmp_path / "a.xlsx", [["가", 1500], ["나", "1,500"], ["다", "1500원"], ["라", 1500.0]],
                      product_headers=["상품명", "가격"])
    plan = im.read_file(path, conn)
    assert plan.problem_count == 0
    assert [p.price for p in plan.products] == [1500] * 4


def test_duplicate_in_file(conn, tmp_path):
    path = write_xlsx(tmp_path / "a.xlsx", [["콜라", 1000], ["사이다", 1000], ["콜라", 1200]])
    plan = im.read_file(path, conn)
    assert plan.messages() == ["4번째 줄: '콜라' 이(가) 파일에 두 번 있어요."]


def test_reordered_columns_and_header_variations(conn, tmp_path):
    path = write_xlsx(tmp_path / "a.xlsx",
                      [["음료", 2000, "O", "식혜"], ["과자", "900", "x", "쫀드기"]],
                      product_headers=["카테고리", " 금액 ", "빠른 버튼", "상품 이름"])
    plan = im.read_file(path, conn)
    assert plan.problem_count == 0, plan.messages()
    im.apply_plan(conn, plan, backup=False)
    got = {p["name"]: (p["price"], p["category"], p["is_quick"]) for p in m.list_products(conn)}
    assert got == {"식혜": (2000, "음료", 1), "쫀드기": (900, "과자", 0)}


def test_header_alias_name(conn, tmp_path):
    path = write_xlsx(tmp_path / "a.xlsx", [["떡볶이", 3000]], product_headers=["이름", "가격"])
    plan = im.read_file(path, conn)
    assert [p.name for p in plan.products] == ["떡볶이"]


def test_duplicate_options(conn, tmp_path):
    m.add_product(conn, "콜라", 1500, "음료")
    m.add_product(conn, "사이다", 1500, "음료")
    path = write_xlsx(tmp_path / "a.xlsx", [["콜라", 1800], ["사이다", 1500], ["환타", 1500]])
    plan = im.read_file(path, conn)
    assert [p.status for p in plan.products] == ["changed", "same", "new"]
    assert plan.products[0].old_price == 1500
    # default: skip existing
    res = im.apply_plan(conn, plan, update_existing=False, backup=False)
    assert res["added"] == 1 and res["updated"] == 0
    assert m.get_product_by_name(conn, "콜라")["price"] == 1500
    # second run with replace option
    plan = im.read_file(path, conn)
    assert [p.status for p in plan.products] == ["changed", "same", "same"]
    res = im.apply_plan(conn, plan, update_existing=True, backup=False)
    assert res["updated"] == 1
    assert m.get_product_by_name(conn, "콜라")["price"] == 1800


def test_set_sheet_validation(conn, shop, tmp_path):
    sets = [
        ["좋은세트", 2500, "콜라", 1], ["좋은세트", None, "새상품", 1],     # uses DB + file product
        ["세트속세트", 5000, "버거세트", 1], ["세트속세트", None, "콜라", 1],  # set inside a set
        ["외톨이", 1000, "콜라", 1],                                      # fewer than 2 units
        ["없는거", 1000, "유령상품", 2],                                   # unknown component
        ["수량이상", 1000, "콜라", "두개"],                                 # bad qty
        ["가격없음", None, "콜라", 2],                                     # no price
    ]
    path = write_xlsx(tmp_path / "a.xlsx", [["새상품", 700, "과자"]], sets)
    plan = im.read_file(path, conn)
    status = {s.name: (s.status, s.message) for s in plan.sets}
    assert status["좋은세트"][0] == "new"
    assert status["세트속세트"] == ("error", "4번째 줄: 세트 안에 다른 세트는 넣을 수 없어요. ('버거세트')")
    assert status["외톨이"] == ("error", "6번째 줄: '외톨이' 세트에는 상품이 2개 이상 들어가야 해요.")
    assert status["없는거"] == ("error", "7번째 줄: 상품 목록에 없는 이름이에요. '유령상품' "
                                         "먼저 '상품' 시트나 [상품 관리]에 그 상품을 넣어 주세요.")
    assert status["수량이상"] == ("error", "8번째 줄: 수량은 1 이상 숫자만 넣어 주세요.")
    assert status["가격없음"] == ("error", "9번째 줄: '가격없음' 세트 가격이 비어 있어요.")
    res = im.apply_plan(conn, plan, backup=False)
    assert res["added"] == 1 and res["sets_added"] == 1
    sid = m.get_product_by_name(conn, "좋은세트")["id"]
    assert [(c["name"], c["qty"]) for c in m.get_set_items(conn, sid)] == [("콜라", 1), ("새상품", 1)]
    assert m.get_product_by_name(conn, "세트속세트") is None


def test_failure_mid_import_leaves_db_unchanged(conn, tmp_path, monkeypatch):
    m.add_product(conn, "기존", 100)
    path = write_xlsx(tmp_path / "a.xlsx", [["가", 1], ["나", 2]],
                      sets=[["세트가", 3, "가", 1], ["세트가", None, "나", 1]])
    plan = im.read_file(path, conn)
    before = [tuple(r) for r in conn.execute("SELECT * FROM products")]
    # break the plan after the products were inserted: a set component vanishes
    plan.sets[0].components.append(("없어진상품", 1))
    with pytest.raises(m.UserError):
        im.apply_plan(conn, plan, backup=False)
    assert [tuple(r) for r in conn.execute("SELECT * FROM products")] == before
    assert conn.execute("SELECT COUNT(*) FROM set_items").fetchone()[0] == 0


def test_not_an_excel_file(conn, tmp_path):
    p = tmp_path / "x.xlsx"
    p.write_text("hello")
    plan = im.read_file(str(p), conn)
    assert plan.problem_count == 1 and "열 수 없어요" in plan.errors[0]


def test_1000_rows(conn, tmp_path):
    rows = [[f"상품{i:04d}", 100 + i, ["음료", "과자", "음식"][i % 3], "O"] for i in range(1000)]
    path = write_xlsx(tmp_path / "big.xlsx", rows)
    t0 = time.perf_counter()
    plan = im.read_file(path, conn)
    t1 = time.perf_counter()
    res = im.apply_plan(conn, plan)
    t2 = time.perf_counter()
    assert plan.problem_count == 0 and res["added"] == 1000
    assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 1000
    print(f"\n1000 rows: read {t1 - t0:.2f}s, save {t2 - t1:.2f}s")
    assert t2 - t0 < 10


# ---------------------------------------------------- comma / choice format

def test_comma_format_with_choices(conn, shop, tmp_path):
    """구성상품 in one cell: ',' between parts, '/' = customer picks one, '*2' = two."""
    path = write_xlsx(tmp_path / "a.xlsx", [["환타", 1500, "음료"]],
                      sets=[["점심세트", 6000, "버거, 콜라/사이다/환타, 감자칩*2"],
                            ["간단세트", 2000, "콜라，감자칩"]],          # full-width comma too
                      set_headers=["세트이름", "세트가격", "구성상품"])
    plan = im.read_file(path, conn)
    assert plan.problem_count == 0, plan.messages()
    lunch = next(s for s in plan.sets if s.name == "점심세트")
    assert lunch.components == [(("버거",), 1), (("콜라", "사이다", "환타"), 1), (("감자칩",), 2)]
    assert im.components_text(lunch.components) == "버거, 콜라/사이다/환타, 감자칩*2"
    im.apply_plan(conn, plan, backup=False)
    sid = m.get_product_by_name(conn, "점심세트")["id"]
    slots = m.get_set_slots(conn, sid)
    assert [([o["name"] for o in s["options"]], s["qty"]) for s in slots] == [
        (["버거"], 1), (["콜라", "사이다", "환타"], 1), (["감자칩"], 2)]
    assert m.set_has_choice(conn, sid)
    # selling it with 환타 picked
    hwan = m.get_product_by_name(conn, "환타")["id"]
    slip_id, _, total = m.save_slip(conn, [(sid, 1, (shop["버거"], hwan, shop["감자칩"]))])
    parts = m.get_slip_items(conn, slip_id)[0]["parts"]
    assert [(p["product_name"], p["qty"]) for p in parts] == [("버거", 1), ("환타", 1), ("감자칩", 2)]
    assert sum(p["alloc_amount"] for p in parts) == total == 6000


@pytest.mark.parametrize("cell,msg", [
    ("버거, 콜나", "3번째 줄: 상품 목록에 없는 이름이에요. '콜나' → 혹시 '콜라' 인가요? 상품 이름과 똑같이 적어 주세요."),
    ("버거, 감자 칩", "3번째 줄: 상품 목록에 없는 이름이에요. '감자 칩' → 혹시 '감자칩' 인가요? 상품 이름과 똑같이 적어 주세요."),
    ("버거, 콜라/사이다다", "3번째 줄: 상품 목록에 없는 이름이에요. '사이다다' → 혹시 '사이다' 인가요? "
                       "상품 이름과 똑같이 적어 주세요."),
    ("버거, 김치볶음밥", "3번째 줄: 상품 목록에 없는 이름이에요. '김치볶음밥' 먼저 '상품' 시트나 [상품 관리]에 "
                    "그 상품을 넣어 주세요."),
    ("버거, 콜라*0", "3번째 줄: 수량은 1 이상 숫자만 넣어 주세요. (예: 감자칩*2)"),
    ("버거, 콜라/콜라", "3번째 줄: 고르는 메뉴( / )에 같은 상품이 두 번 있어요."),
    ("버거", "3번째 줄: '세트' 세트에는 상품이 2개 이상 들어가야 해요."),
])
def test_set_name_mismatch_and_guidance(conn, shop, tmp_path, cell, msg):
    path = write_xlsx(tmp_path / "a.xlsx", [["좋은상품", 100]],
                      sets=[["다른세트", 1000, "콜라, 감자칩"], ["세트", 3000, cell]],
                      set_headers=["세트이름", "세트가격", "구성상품"])
    plan = im.read_file(path, conn)
    assert plan.messages() == [msg]
    assert [s.status for s in plan.sets] == ["new", "error"]


def test_old_row_per_component_format_still_works(conn, shop, tmp_path):
    path = write_xlsx(tmp_path / "a.xlsx", [],
                      sets=[["옛세트", 3000, "콜라", 1], ["옛세트", None, "감자칩", 2]])
    plan = im.read_file(path, conn)
    assert plan.problem_count == 0, plan.messages()
    assert plan.sets[0].components == [(("콜라",), 1), (("감자칩",), 2)]


def test_product_name_with_separator_rejected(conn, tmp_path):
    path = write_xlsx(tmp_path / "a.xlsx", [["콜라,사이다", 1000], ["우유/두유", 900]])
    plan = im.read_file(path, conn)
    assert plan.messages() == ["2번째 줄: 상품 이름에는 쉼표( , )와 빗금( / )을 쓸 수 없어요.",
                               "3번째 줄: 상품 이름에는 쉼표( , )와 빗금( / )을 쓸 수 없어요."]
    with pytest.raises(m.UserError):
        m.add_product(conn, "콜라/제로", 1500)


def test_import_creates_new_category(conn, tmp_path):
    path = write_xlsx(tmp_path / "a.xlsx", [["바닐라콘", 1200, "아이스크림"]])
    im.apply_plan(conn, im.read_file(path, conn), backup=False)
    names = m.category_names(conn)
    assert "아이스크림" in names and names[-1] == "기타"
