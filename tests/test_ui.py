"""Drive the real tkinter UI (needs a display: run under xvfb-run on Linux)."""
import datetime as dt
import os
import time

import pytest

from conftest import new_tk_root  # noqa: E402

tk = pytest.importorskip("tkinter")

from app import cart as cart_mod, db, demo, models as m, paths  # noqa: E402


@pytest.fixture
def ui(data_dir, monkeypatch):
    root = new_tk_root()
    from app.ui import dialogs, retro
    calls = {"info": [], "warn": [], "error": [], "yesno": [], "ask": [], "choose": []}
    answers = {"yesno": True, "ask": None, "choose": None}
    monkeypatch.setattr(dialogs, "info", lambda msg, parent=None: calls["info"].append(msg))
    monkeypatch.setattr(dialogs, "toast", lambda msg, parent=None, ms=0: calls["info"].append(msg))
    monkeypatch.setattr(dialogs, "warn", lambda msg, parent=None: calls["warn"].append(msg))
    monkeypatch.setattr(dialogs, "error", lambda msg, parent=None: calls["error"].append(msg))
    monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: calls["yesno"].append(msg) or answers["yesno"])
    monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: calls["ask"].append(prompt) or answers["ask"])
    monkeypatch.setattr(dialogs, "choose", lambda parent, prompt, opts, **kw: calls["choose"].append(prompt) or answers["choose"])
    calls["menu"] = []

    def fake_menu(parent, title, slots, below=None):
        calls["menu"].append((title, slots, below))
        if "menu" in answers:
            return answers["menu"]
        return tuple(opts[0][0] for _, opts in slots)     # first menu of every slot
    monkeypatch.setattr(dialogs, "choose_set_menu", fake_menu)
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
    sell.received.set("50")            # 00 is added: 50 -> 5,000원
    assert "모자람" in sell.change_lbl.cget("text") and sell.total_lbl.cget("fg") == __import__("app.ui.retro", fromlist=["RED"]).RED
    sell.checkout()
    assert calls["warn"] and "모자라요" in calls["warn"][-1]
    assert app.conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 0
    # quick cash buttons add up, exact amount works
    sell.received.set("")
    sell.add_received(5000)
    sell.add_received(5000)
    assert sell.received.get() == "100"           # = 10,000원
    assert sell.change_lbl.cget("text") == "3,700원"
    sell.checkout()
    assert "01번 주문서 번호가 맞는지 확인해주세요!" in calls["info"][-1]
    assert "받은 돈 10,000원" in calls["info"][-1] and "거스름돈 3,700원" in calls["info"][-1]
    assert sell.cart.is_empty() and not cart_mod.has_draft(app.conn)
    slip = app.conn.execute("SELECT * FROM slips").fetchone()
    assert slip["total"] == 6300 and slip["pay_method"] == "현금"
    # money is typed only in the pay window, never on the sell screen itself
    assert not hasattr(sell, "received_entry")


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
    from app.ui import filepick
    out = tmp_path / "보고서.pdf"
    monkeypatch.setattr(filepick, "ask_save", lambda *a, **kw: str(out))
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


def test_first_run_enter_goes_to_password_again(data_dir):
    """Typing the new password and pressing Enter (or the pad's [확인]) must move to
    '비밀번호 한 번 더', not complain that the two passwords differ."""
    from conftest import new_tk_root
    root = new_tk_root()
    from app.ui import retro
    from app.ui.login import LoginFrame
    retro.init(root)
    conn = db.connect(paths.db_path())
    ok = []
    lf = LoginFrame(root, conn, lambda: ok.append(1))
    root.update()
    shop, pw, again = lf.entries
    pw.focus_force()
    root.update()
    for k in "1234":
        lf.pad.keys[k].invoke()
    pw.event_generate("<Return>")                       # real Enter key
    root.update()
    assert root.focus_get() is again and lf.msg.cget("text") == "" and not ok
    for k in "1299":
        lf.pad.keys[k].invoke()
    lf.pad.on_enter()                                   # [확인] on the last box: try to make it
    root.update()
    assert "서로 달라요" in lf.msg.cget("text") and lf.pw2.get() == "" and root.focus_get() is again
    for k in "1234":
        lf.pad.keys[k].invoke()
    lf.pad.on_enter()
    assert ok == [1] and m.check_password(conn, "1234")
    root.destroy()
    conn.close()


def test_first_run_empty_boxes_say_what_to_do(data_dir):
    from conftest import new_tk_root
    root = new_tk_root()
    from app.ui import retro
    from app.ui.login import LoginFrame
    retro.init(root)
    conn = db.connect(paths.db_path())
    lf = LoginFrame(root, conn, lambda: None)
    root.update()
    shop, pw, again = lf.entries
    shop.focus_force()                                  # (a test window has no focus yet)
    root.update()
    shop.event_generate("<Return>")
    root.update()
    assert root.focus_get() is pw
    lf.submit()                                         # the button with nothing typed
    assert lf.msg.cget("text") == "새 비밀번호를 넣어 주세요."
    lf.pw.set("1234")
    lf.submit()
    assert lf.msg.cget("text") == "비밀번호를 한 번 더 넣어 주세요." and root.focus_get() is again
    assert not m.has_password(conn)
    root.destroy()
    conn.close()


def test_login_first_run_and_wrong_password(data_dir):
    root = new_tk_root()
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


def test_set_button_opens_menu_picker(ui):
    app, ids, calls, answers = ui
    sell = app.tabs["sell"]
    buttons = {pid: b for pid, _, b, _ in sell.buttons}
    answers["menu"] = (ids["버거"], ids["사이다"])
    buttons[ids["버거세트"]].invoke()
    title, slots, below = calls["menu"][-1]
    assert title == "[세트] 버거세트  4,000원" and below is buttons[ids["버거세트"]]
    assert [[o[1] for o in opts] for _, opts in slots] == [["버거"], ["콜라", "사이다", "오렌지주스"]]
    answers["menu"] = (ids["버거"], ids["오렌지주스"])
    buttons[ids["버거세트"]].invoke()
    rows = [sell.tv.item(i, "values")[0] for i in sell.tv.get_children()]
    assert rows == ["[세트] 버거세트", "   └ 버거 ×1", "   └ 사이다 ×1",
                    "[세트] 버거세트", "   └ 버거 ×1", "   └ 오렌지주스 ×1"]
    # canceling the picker adds nothing
    answers["menu"] = None
    buttons[ids["버거세트"]].invoke()
    assert len(sell.cart.lines) == 2
    # a set without choices (분식세트) never opens the picker
    n = len(calls["menu"])
    buttons[ids["분식세트"]].invoke()
    assert len(calls["menu"]) == n and len(sell.cart.lines) == 3
    sell.checkout()
    slip = app.conn.execute("SELECT id FROM slips").fetchone()[0]
    parts = [p["product_name"] for it in m.get_slip_items(app.conn, slip) for p in it["parts"]]
    assert parts == ["버거", "사이다", "버거", "오렌지주스", "떡볶이", "김밥", "생수"]


def test_real_menu_picker_window(ui):
    """The real picker window: first menu pre-selected, Enter = 담기."""
    app, ids, calls, answers = ui
    from app.ui import dialogs as real
    import importlib
    mod = importlib.reload(real)          # undo the fake for this test
    try:
        slots = [(1, [(ids["버거"], "버거", 3000)]),
                 (1, [(ids["콜라"], "콜라", 1500), (ids["사이다"], "사이다", 1500)])]
        result = {}

        def drive():
            top = [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            radios = []

            def walk(w):
                for ch in w.winfo_children():
                    if isinstance(ch, tk.Radiobutton):
                        radios.append(ch)
                    walk(ch)
            walk(top)
            try:
                result["texts"] = [r.cget("text") for r in radios]
                radios[1].invoke()                # 사이다
                top.ok()                          # = Enter (no keyboard focus needed)
            finally:
                if top.winfo_exists():            # never leave the test waiting
                    top.destroy()
        app.root.after(300, drive)
        got = mod.choose_set_menu(app.root, "[세트] 테스트", slots)
        assert result["texts"] == ["콜라\n1,500원", "사이다\n1,500원"]
        assert got == (ids["버거"], ids["사이다"])
    finally:
        importlib.reload(real)


def test_set_editor_choice_rows(ui):
    app, ids, calls, answers = ui
    app.show_tab("products")
    pt = app.tabs["products"]
    pt.show_page("set")
    pt.clear_set_form()
    pt.s_name.set("음료골라세트")
    pt.s_price.set("4000")
    pt.comp_box.current(pt._pick_ids.index(ids["버거"]))
    pt.add_component()
    pt.comp_box.current(pt._pick_ids.index(ids["콜라"]))
    pt.add_component()                         # selects the new 콜라 row
    pt.comp_box.current(pt._pick_ids.index(ids["사이다"]))
    pt.add_choice()                            # 콜라 row -> 콜라 / 사이다
    rows = [pt.ctv.item(i, "values")[0] for i in pt.ctv.get_children()]
    assert rows == ["버거", "[고르기] 콜라 / 사이다"]
    assert [pt.ctv.item(i, "values")[0] for i in pt.ctv.get_children("s1")] == ["    └ 콜라", "    └ 사이다"]
    assert "500원 할인" in pt.discount_lbl.cget("text")
    pt.add_set()
    sid = m.get_product_by_name(app.conn, "음료골라세트")["id"]
    assert m.set_components(app.conn, sid) == [(ids["버거"], 1), ([ids["콜라"], ids["사이다"]], 1)]
    # remove one menu of the choice row -> becomes a fixed row
    pt.ctv.selection_set("s1o0")
    pt.remove_component()
    assert [pt.ctv.item(i, "values")[0] for i in pt.ctv.get_children()] == ["버거", "사이다"]
    # adding a choice without a selected row explains what to do
    pt.ctv.selection_remove(*pt.ctv.selection())
    pt.add_choice()
    assert "줄을 골라" in calls["info"][-1]


def test_category_page(ui):
    app, ids, calls, answers = ui
    app.show_tab("products")
    pt = app.tabs["products"]
    pt.show_page("cat")
    pt.cat_name.set("아이스크림")
    pt.add_category()
    assert "아이스크림" in pt.p_cat_box.cget("values")
    assert pt.cattv.item(str(pt._cat_names.index("아이스크림")), "values")[0] == "아이스크림"
    # '+ 새 분류' next to the product form makes it and selects it
    answers["ask"] = "문구"
    pt.new_category(pt.p_cat)
    assert pt.p_cat.get() == "문구"
    pt.p_name.set("연필")
    pt.p_price.set("500")
    pt.add_product()
    assert m.get_product_by_name(app.conn, "연필")["category"] == "문구"
    app.show_tab("sell")
    assert "문구" in app.tabs["sell"].cat_buttons
    # delete asks, then moves products to 기타
    app.show_tab("products")
    pt.cattv.selection_set(str(pt._cat_names.index("문구")))
    pt._on_cat_select()
    pt.delete_category()
    assert "'기타'로 옮겨져요" in calls["yesno"][-1]
    assert m.get_product_by_name(app.conn, "연필")["category"] == "기타"
    pt.cattv.selection_set(str(pt._cat_names.index("기타")))
    pt._on_cat_select()
    pt.delete_category()
    assert calls["warn"][-1] == "'기타' 분류는 지울 수 없어요."


def test_status_text_is_shortened_not_clipped(ui):
    """On a crowded top bar a long tip is cut at the end with "…" and still fits."""
    app, ids, calls, answers = ui
    app.root.geometry("800x600")
    pump(app.root, 0.6)
    long = "받은 돈: 15 → 1,500원 " + "아주 긴 안내 문장 " * 20
    app.set_status(long)
    pump(app.root, 0.3)
    shown = app.status_label.cget("text")
    assert shown.endswith("…") and shown.startswith("받은 돈: 15")
    from app.ui import retro
    assert retro.F["status"].measure(shown) <= app.status_label.winfo_width()
    app.set_status("짧은 글")
    pump(app.root, 0.1)
    assert app.status_label.cget("text") == "짧은 글"
    app.clear_status()
    assert app.status_label.cget("text") == ""


# ---------------------------------------------------------------- own dialogs
def _find(w, cls, text=None):
    out = []
    for ch in w.winfo_children():
        if isinstance(ch, cls) and (text is None or ch.cget("text") == text):
            out.append(ch)
        out.extend(_find(ch, cls, text))
    return out


def _new_toplevels(root, before):
    return [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w not in before]


def test_own_message_boxes(data_dir):
    """info / yesno are the app's own windows (no Windows message box), with keys."""

    from app.ui import dialogs, retro
    root = new_tk_root()
    retro.init(root)
    try:
        got = {}

        def press_yes_later():
            d = _new_toplevels(root, [])[0]
            got["title"] = d.title()
            got["texts"] = [b.cget("text") for b in _find(d, tk.Button)]
            got["msg"] = d.msg_lbl.cget("text")
            got["no_system_bar"] = bool(d.overrideredirect())     # our own title bar only
            got["bar"] = d.title_lbl.cget("text")
            d.buttons["예"].invoke()
        root.after(300, press_yes_later)
        assert dialogs.yesno("정말 지울까요?", root) is True
        assert got == {"title": "매출 전표기", "texts": ["✕", "예", "아니요"], "msg": "정말 지울까요?",
                       "no_system_bar": True, "bar": "매출 전표기"}

        root.after(300, lambda: _new_toplevels(root, [])[0].close_btn.invoke())   # the big ✕
        assert dialogs.yesno("정말 지울까요?", root) is False

        def esc_later():
            d = _new_toplevels(root, [])[0]
            d.focus_force()                  # keys go to the focused window (no window manager here)
            d.update()
            d.event_generate("<Escape>")
        root.after(300, esc_later)
        assert dialogs.yesno("정말 지울까요?", root) is False          # Esc = 아니요

        def no_later():
            _new_toplevels(root, [])[0].buttons["아니요"].invoke()
        root.after(300, no_later)
        assert dialogs.yesno("정말?", root) is False

        def ok_later():
            d = _new_toplevels(root, [])[0]
            got["info"] = [b.cget("text") for b in _find(d, tk.Button)]
            d.buttons["확인"].invoke()
        root.after(300, ok_later)
        assert dialogs.info("저장했어요!", root) is None
        assert got["info"] == ["✕", "확인"]
        # works while the main window is hidden (login time): shown in the middle of the screen
        root.withdraw()

        def hidden_later():
            d = _new_toplevels(root, [])[0]
            got["viewable"] = bool(d.winfo_viewable())
            d.buttons["확인"].invoke()
        root.after(400, hidden_later)
        dialogs.error("저장 파일을 열 수 없어요.", root)
        assert got["viewable"] is True
    finally:
        root.destroy()


def test_own_file_picker(data_dir, tmp_path):

    from app.ui import filepick, retro
    root = new_tk_root()
    retro.init(root)
    try:
        (tmp_path / "하위폴더").mkdir()
        (tmp_path / "하위폴더" / "속.xlsx").write_bytes(b"x")
        (tmp_path / "상품.xlsx").write_bytes(b"x" * 3000)
        (tmp_path / "메모.txt").write_text("x")
        dirs, files, note = filepick.list_folder(str(tmp_path), (".xlsx",))
        assert [d[0] for d in dirs] == ["하위폴더"] and [f[0] for f in files] == ["상품.xlsx"]
        assert filepick.list_folder(str(tmp_path / "없음"), ())[2] == "이 폴더는 열 수 없어요."
        got = {}

        def pick_later():
            d = _new_toplevels(root, [])[0]
            rows = [d.tv.item(i, "values")[0] for i in d.tv.get_children()]
            got["rows"] = rows
            d.tv.selection_set("d:하위폴더")
            d._double()                                      # into the folder
            got["inner"] = [d.tv.item(i, "values")[0] for i in d.tv.get_children()]
            d.go_up()
            d.tv.selection_set("f:상품.xlsx")
            d.update()
            got["name"] = d.name.get()
            d.ok()
        root.after(300, pick_later)
        path = filepick.ask_open(root, "상품 엑셀 파일 고르기", (".xlsx",), "엑셀 파일", initialdir=str(tmp_path))
        assert got["rows"] == ["[폴더] 하위폴더", "상품.xlsx"]       # 메모.txt is not shown
        assert got["inner"] == ["속.xlsx"] and got["name"] == "상품.xlsx"
        assert path == str(tmp_path / "상품.xlsx")

        def cancel_later():
            d = _new_toplevels(root, [])[0]
            d.focus_force()
            d.update()
            d.event_generate("<Escape>")
        root.after(300, cancel_later)
        assert filepick.ask_open(root, "고르기", (".xlsx",), initialdir=str(tmp_path)) == ""

        # save: extension added; an existing file asks first (our own yes/no)
        def save_later():
            d = _new_toplevels(root, [])[0]
            d.name.set("보고서")
            d.ok()
        root.after(300, save_later)
        out = filepick.ask_save(root, "저장", "매출.pdf", ".pdf", "PDF 파일", initialdir=str(tmp_path))
        assert out == str(tmp_path / "보고서.pdf")

        def overwrite_later():
            d = _new_toplevels(root, [])[0]
            d.name.set("상품.xlsx")
            root.after(300, lambda: _new_toplevels(d, [])[0].buttons["아니요"].invoke())  # asked over the picker
            d.ok()                                           # asked, said no → stays open
            got["still_open"] = bool(d.winfo_exists())
            d.cancel()
        root.after(300, overwrite_later)
        assert filepick.ask_save(root, "저장", "a.xlsx", ".xlsx", initialdir=str(tmp_path)) == ""
        assert got["still_open"] is True

        # several photos at once
        (tmp_path / "a.png").write_bytes(b"x")
        (tmp_path / "b.jpg").write_bytes(b"x")

        def multi_later():
            d = _new_toplevels(root, [])[0]
            d.tv.selection_set(("f:a.png", "f:b.jpg"))
            d.ok()
        root.after(300, multi_later)
        many = filepick.ask_open(root, "사진", (".png", ".jpg"), "사진", initialdir=str(tmp_path), multiple=True)
        assert many == (str(tmp_path / "a.png"), str(tmp_path / "b.jpg"))
    finally:
        root.destroy()


def test_cute_font_and_mascot_load(data_dir):
    """The bundled Jua font is used without installing it (Windows: AddFontResourceExW,
    Linux: fontconfig), and Tk reads the mascot PNG by itself (no Pillow)."""
    from app.ui import retro
    root = new_tk_root()
    try:
        retro.init(root, skin="cute")
        assert retro.CUTE == "Jua", retro.CUTE
        assert retro.F["button"].actual("family") == "Jua"
        img = retro.image("mascot.png")
        assert img is not None and img.width() == 256
        assert retro.image("mascot.png", 2).width() == 128
    finally:
        root.destroy()


def test_popup_that_grows_stays_above_the_taskbar(data_dir):
    """A set window opened under a button grows when a set is picked (the
    choices appear). It must move up so its bottom never goes under the
    taskbar (the work area's bottom)."""
    root = new_tk_root()
    from app.ui import dialogs, retro
    try:
        retro.init(root)
        sh = root.winfo_screenheight()
        root.geometry(f"400x{int(sh * 0.42)}+0+0")
        btn = tk.Button(root, text="세트 메뉴")
        btn.pack(side="bottom")
        pump(root)
        opts = [(i, f"음료{i}", 1500) for i in range(10, 18)]
        sets = [{"id": n, "name": f"세트{n}", "price": 3000, "main": None, "labels": {},
                 "slots": [(1, [(9, "버거", 2000)]), (1, opts)]} for n in (1, 2)]
        seen = {}

        def check():
            d = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            before = d.winfo_reqheight()
            seen["start"] = d.winfo_rooty()
            d.pick_set(1)                      # choices appear: taller window
            pump(root, 0.4)
            seen["grew"] = d.winfo_reqheight() > before
            seen["bottom"] = d.winfo_rooty() + d.winfo_height()
            seen["top"] = d.winfo_rooty()
            seen["area"] = retro.work_area(d, d.winfo_rootx(), d.winfo_rooty())
            d.cancel()
        root.after(400, check)
        dialogs.choose_set_group(root, sets, {}, below=btn)
        assert seen["grew"]
        left, top, right, bottom = seen["area"]
        # the test only means something if the grown window did not fit where it opened
        assert seen["start"] + (seen["bottom"] - seen["top"]) > bottom
        assert seen["top"] >= top
        assert seen["bottom"] <= bottom
    finally:
        root.destroy()


def test_fit_inside_moves_windows_up_and_left(data_dir):
    root = new_tk_root()
    from app.ui import retro
    try:
        left, top, right, bottom = retro.work_area(root)
        x, y = retro.fit_inside(root, right + 50, bottom + 50, 300, 200)
        assert x + 300 <= right and y + 200 <= bottom
        assert (x, y) >= (left, top)
        assert retro.fit_inside(root, left + 10, top + 10, 300, 200) == (left + 10, top + 10)
    finally:
        root.destroy()


def test_skins(data_dir):
    """편의점 is the default; the saved skin is used at the next start; 귀여운 has the
    mascot and Jua; 레트로 has raised 3D buttons; the user's own picture shows in every skin."""
    from app.ui import retro
    assert retro.saved_skin() == "store"
    assert list(retro.SKIN_NAMES) == ["store", "cute", "retro", "ocean", "cafe"]
    for name in retro.SKIN_NAMES:
        assert set(retro._COLOR_KEYS) <= set(retro.SKINS[name])
        root = new_tk_root()
        try:
            retro.init(root, skin=name)
            assert retro.SKIN == name and retro.BG == retro.SKINS[name]["BG"]
            b = retro.button(root, "가")
            assert b.cget("relief") == ("raised" if name == "retro" else "flat")
            assert b.cget("bg") == retro.SKINS[name]["BTN"]
            has = retro.image("mascot.png") is not None
            assert has == (name == "cute")
            if name != "cute":
                assert retro.F["button"].actual("family") != "Jua"
        finally:
            root.destroy()
    retro.save_skin("retro")
    assert retro.saved_skin() == "retro"
    root = new_tk_root()
    try:
        retro.init(root)
        assert retro.SKIN == "retro" and retro.NAVY == "#000080"
    finally:
        root.destroy()
    import pytest
    with pytest.raises(ValueError):
        retro.save_skin("nope")
    retro.save_skin("store")


def test_skin_button_opens_picker(data_dir, monkeypatch):
    """설정: [편의점 스킨 ▾] → a window with a picture of each skin; a tap picks it."""
    from app.ui import dialogs, retro, tab_settings
    root = new_tk_root()
    try:
        retro.init(root, skin="store")
        seen = {}

        def tap():
            d = [w for w in root.winfo_children() if hasattr(w, "cards")][-1]
            seen["cards"] = sorted(d.cards)
            d.cards["ocean"].event_generate("<Button-1>")
        root.after(300, tap)
        assert tab_settings.pick_skin(root, "store") == "ocean"
        assert seen["cards"] == sorted(retro.SKIN_NAMES)
        root.after(300, lambda: [w for w in root.winfo_children() if hasattr(w, "cards")][-1].cancel())
        assert tab_settings.pick_skin(root, "store") is None
    finally:
        root.destroy()



def test_splash_runs_and_closes(data_dir):
    """The start-up picture (780x540) shows, the bar follows the steps, then it closes
    and calls on_done."""
    from app.ui import retro, splash
    img_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "splash.png")
    from PIL import Image
    with Image.open(img_path) as im:
        assert im.size == (780, 540)
    root = new_tk_root()
    try:
        retro.init(root)
        s = splash.Splash(root)
        assert s.win is not None
        s.to(0.5)
        x1 = root.tk.call(s.canvas, "coords", s.bar)
        assert 380 < float(x1[2]) < 400
        done = []
        s.finish(lambda: done.append(1))
        for _ in range(100):
            if done:
                break
            root.update()
            time.sleep(0.03)
        assert done == [1] and s.win is None
    finally:
        root.destroy()
