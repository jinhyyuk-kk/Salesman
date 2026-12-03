"""Drive the real tkinter UI (needs a display: run under xvfb-run on Linux)."""
import datetime as dt
import os
import time

import pytest

tk = pytest.importorskip("tkinter")

from app import cart as cart_mod, db, demo, models as m, paths, report  # noqa: E402


@pytest.fixture
def ui(data_dir, monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    from app.ui import dialogs, retro
    calls = {"info": [], "warn": [], "error": [], "yesno": [], "ask": [], "choose": []}
    answers = {"yesno": True, "ask": None, "choose": None}
    monkeypatch.setattr(dialogs, "info", lambda msg, parent=None: calls["info"].append(msg))
    monkeypatch.setattr(dialogs, "warn", lambda msg, parent=None: calls["warn"].append(msg))
    monkeypatch.setattr(dialogs, "error", lambda msg, parent=None: calls["error"].append(msg))
    monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: calls["yesno"].append(msg) or answers["yesno"])
    monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: calls["ask"].append(prompt) or answers["ask"])
    monkeypatch.setattr(dialogs, "choose", lambda parent, prompt, opts, **kw: calls["choose"].append(prompt) or answers["choose"])
    root.geometry("1024x768+0+0")
    retro.init(root)
    conn = db.connect(paths.db_path())
    ids = demo.seed_products(conn)
    m.set_password(conn, "pass1234")
    from app.ui.main_window import App
    app = App(root, conn)
    pump(root)
    yield app, ids, calls, answers
    try:
        root.destroy()
    except tk.TclError:
        pass
    conn.close()


def pump(root, secs=0.3):
    end = time.time() + secs
    while time.time() < end:
        root.update()
        time.sleep(0.01)


def wait(root, cond, timeout=10):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        root.update()
        time.sleep(0.02)
    assert cond()


def test_sell_flow(ui):
    app, ids, calls, answers = ui
    sell = app.tabs["sell"]
    buttons = {pid: b for pid, _, b, _ in sell.buttons}
    buttons[ids["콜라"]].invoke()
    buttons[ids["콜라"]].invoke()
    buttons[ids["버거세트"]].invoke()
    assert [(ln.name, ln.qty) for ln in sell.cart.lines] == [("콜라", 2), ("버거세트", 1)]
    assert sell.total_lbl.cget("text") == "7,000원"
    # the set row shows its components as grey sub-lines
    rows = [sell.tv.item(i, "values")[0] for i in sell.tv.get_children()]
    assert rows == ["콜라", "[세트] 버거세트", "   └ 버거 ×1", "   └ 콜라 ×1"]
    # cart draft is saved on every click
    assert cart_mod.load_draft(app.conn).total == 7000
    # digit shortcut adds the 4th shown button (생수)
    class E:
        widget = app.root
    sell._digit(E(), 4)
    assert sell.cart.lines[-1].name == "생수"
    # +/− on the selected line
    sell.tv.selection_set("L0")
    sell.inc()
    assert sell.cart.lines[0].qty == 3
    sell.dec()
    sell.dec()
    assert sell.cart.lines[0].qty == 1
    total = sell.cart.total  # 1500 + 4000 + 800
    assert total == 6300
    # not enough cash -> red warning, nothing saved
    sell.received.set("5,000")
    assert "모자람" in sell.change_lbl.cget("text") and sell.total_lbl.cget("fg") == "#FF3030"
    sell.checkout()
    assert calls["warn"] and "모자라요" in calls["warn"][-1]
    assert app.conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 0
    # quick cash buttons add up, exact amount works
    sell.received.set("")
    sell.add_received(5000)
    sell.add_received(5000)
    assert sell.received.get() == "10,000"
    assert sell.change_lbl.cget("text") == "3,700원"
    sell.checkout()
    assert "판매 완료! 전표번호" in calls["info"][-1] and "거스름돈 3,700원" in calls["info"][-1]
    assert sell.cart.is_empty() and not cart_mod.has_draft(app.conn)
    slip = app.conn.execute("SELECT * FROM slips").fetchone()
    assert slip["total"] == 6300 and slip["pay_method"] == "현금"
    # card payment disables the cash box
    sell.pay.set("카드")
    sell.update_totals()
    assert str(sell.received_entry.cget("state")) == "disabled"


def test_clear_needs_confirmation(ui):
    app, ids, calls, answers = ui
    sell = app.tabs["sell"]
    sell.add(ids["콜라"])
    answers["yesno"] = False
    sell.clear()
    assert not sell.cart.is_empty() and calls["yesno"][-1] == "정말 지울까요?"
    answers["yesno"] = True
    sell.clear()
    assert sell.cart.is_empty()


def test_category_filter_and_resize(ui):
    app, ids, calls, answers = ui
    sell = app.tabs["sell"]
    first = [b for _, _, b, _ in sell.buttons]
    sell.set_filter("세트")
    shown, _ = sell.visible_buttons()
    assert [x[1] for x in shown] == ["세트", "세트"]
    sell.set_filter("전체")
    assert [b for _, _, b, _ in sell.buttons] == first   # same widgets, not recreated
    app.root.geometry("800x600")
    pump(app.root, 0.6)
    assert sell._cols >= 2
    assert app.fkeys["F12"].winfo_ismapped() and sell.total_lbl.winfo_ismapped()
    assert app.root.winfo_height() <= 600 + 5


def test_products_and_sets_forms(ui):
    app, ids, calls, answers = ui
    app.show_tab("products")
    pt = app.tabs["products"]
    pt.p_name.set("떡꼬치")
    pt.p_price.set("1,800")
    pt.p_cat.set("음식")
    pt.add_product()
    p = m.get_product_by_name(app.conn, "떡꼬치")
    assert p["price"] == 1800
    pt.p_price.set("abc")
    pt.p_name.set("새거")
    pt.add_product()
    assert calls["warn"][-1] == "가격에는 0 이상 숫자만 넣어 주세요. (예: 1500)"
    pt.p_name.set("콜라")
    pt.p_price.set("1000")
    pt.add_product()
    assert "이미 있는 이름" in calls["warn"][-1]
    # the sell tab picks up the new product
    app.show_tab("sell")
    assert any(pid == p["id"] for pid, _, _, _ in app.tabs["sell"].buttons)
    # hide a product that is inside a set -> warning names the set
    app.show_tab("products")
    pt.load_normal()
    pt.ptv.selection_set(str(pt._prow_ids.index(ids["버거"])))
    pt._on_product_select()
    pt.hide_product()
    assert "버거세트" in calls["yesno"][-1]
    assert m.get_product(app.conn, ids["버거세트"])["active"] == 0
    # set form
    pt.show_page("set")
    pt.clear_set_form()
    pt.s_name.set("음료2개")
    pt.s_price.set("2800")
    pt.comp_box.current(pt._pick_ids.index(ids["콜라"]))
    pt.add_component()
    assert "2개 이상" in pt.discount_lbl.cget("text")
    pt.add_component()
    assert "200원 할인" in pt.discount_lbl.cget("text")
    pt.add_set()
    s = m.get_product_by_name(app.conn, "음료2개")
    assert s["is_set"] and [(c["name"], c["qty"]) for c in m.get_set_items(app.conn, s["id"])] == [("콜라", 2)]


def test_slip_cancel_needs_password(ui):
    app, ids, calls, answers = ui
    m.save_slip(app.conn, [(ids["콜라"], 1)])
    app.mark_changed("slips")
    app.show_tab("slips")
    st = app.tabs["slips"]
    assert len(st.slip_ids) == 1
    st.tv.selection_set("0")
    answers["ask"] = "wrong"
    st.cancel_slip()
    assert calls["warn"][-1] == "비밀번호가 맞지 않아요."
    assert m.get_slip(app.conn, st.slip_ids[0])["canceled"] == 0
    answers["ask"] = "pass1234"
    st.cancel_slip()
    assert m.get_slip(app.conn, st.slip_ids[0])["canceled"] == 1
    st.tv.selection_set("0")
    assert "취소됨" in st.tv.item("0", "values")[4]


def test_report_tab_background_and_export(ui, tmp_path, monkeypatch):
    app, ids, calls, answers = ui
    now = dt.datetime.now().replace(microsecond=0)
    m.save_slip(app.conn, [(ids["버거세트"], 2), (ids["콜라"], 1)], now=now)
    app.mark_changed("slips")
    app.show_tab("report")
    rt = app.tabs["report"]
    wait(app.root, lambda: rt.data is not None)
    assert rt.cards["total"].cget("text") == "9,500원"
    rt.setmode.set("unpack")
    rt.render()
    last = rt.tv.get_children()[-1]
    assert rt.tv.item(last, "values")[3] == "9,500"   # grand total same in unpacked view
    # export runs in the background; the button is disabled only meanwhile
    from tkinter import filedialog
    out = tmp_path / "보고서.pdf"
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **kw: str(out))
    rt.export("pdf")
    assert str(rt.exp_btns["pdf"].cget("state")) == "disabled"
    assert str(rt.exp_btns["xlsx"].cget("state")) == "normal"
    wait(app.root, lambda: calls["info"] and "저장했어요" in calls["info"][-1], timeout=30)
    assert out.read_bytes()[:5] == b"%PDF-"
    assert str(rt.exp_btns["pdf"].cget("state")) == "normal"


def test_settings_and_close(ui):
    app, ids, calls, answers = ui
    app.show_tab("settings")
    stt = app.tabs["settings"]
    stt.shop.set("새 장터 이름")
    assert stt.has_unsaved()
    stt.save_shop()
    assert app.shop_label.cget("text") == "새 장터 이름"
    stt.pw_old.set("pass1234")
    stt.pw_new.set("abcd5678")
    stt.pw_new2.set("abcd5678")
    stt.change_password()
    assert m.check_password(app.conn, "abcd5678")
    stt.shop.set("저장 안 한 이름")
    answers["yesno"] = False
    app.on_close()
    assert "저장하지 않은 내용" in calls["yesno"][-1]
    assert app.root.winfo_exists()
    answers["yesno"] = True
    app.on_close()
    assert [os.path.basename(f) for f in db.list_backups("exit")]


def test_recovery_prompt(ui):
    app, ids, calls, answers = ui
    sell = app.tabs["sell"]
    k = cart_mod.Cart(app.conn)
    k.add(ids["콜라"])
    k.add(ids["콜라"])
    sell.cart.lines = []
    answers["choose"] = "load"
    sell.offer_recovery()
    assert "상품 2개, 합계 3,000원" in calls["choose"][-1]
    assert [(ln.name, ln.qty) for ln in sell.cart.lines] == [("콜라", 2)]


def test_login_first_run_and_wrong_password(data_dir):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    from app.ui import retro
    from app.ui.login import LoginFrame
    retro.init(root)
    conn = db.connect(paths.db_path())
    ok = []
    lf = LoginFrame(root, conn, lambda: ok.append(1))
    assert lf.first_run
    lf.shop.set("우리 반")
    lf.pw.set("1234")
    lf.pw2.set("9999")
    lf.submit()
    assert "서로 달라요" in lf.msg.cget("text") and not ok
    lf.pw2.set("1234")
    lf.submit()
    assert ok == [1] and m.check_password(conn, "1234") and m.shop_name(conn) == "우리 반"
    lf2 = LoginFrame(root, conn, lambda: ok.append(2))
    assert not lf2.first_run
    lf2.pw.set("0000")
    lf2.submit()
    assert lf2.msg.cget("text") == "비밀번호가 맞지 않아요." and ok == [1]
    lf2.pw.set("1234")
    lf2.submit()
    assert ok == [1, 2]
    root.destroy()
    conn.close()
