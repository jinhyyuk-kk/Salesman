"""카운팅 스타 밤하늘에 펄: the POS becomes a 입장권 POS — every ticket sold gets
a number and a name, and 재입장 is counted per ticket.
Demo data: '별빛 분식' (made-up names)."""
import datetime as dt
import os
import subprocess
import sys
import textwrap
import time

import pytest

from app import cart as cart_mod, counting, db, models as m, paths, plugins
from app.db import transaction

DAY = dt.date(2026, 12, 6)


def t(h, mi, d=DAY):
    return dt.datetime.combine(d, dt.time(h, mi, 7))


@pytest.fixture
def ticket_on(monkeypatch):
    from app.ui import counting_ui
    asked = []
    # the 입장권 price window: answered with 3,000원 (tests below check the real window)
    monkeypatch.setattr(counting_ui, "ask_ticket_price", lambda parent: asked.append(1) or 3000)
    plugins.unlock_all_for_demo(True, custom={"counting"})
    yield asked
    plugins.unlock_all_for_demo(True)


def _shop(conn):
    m.set_setting(conn, "shop_name", "별빛 분식")
    counting.ensure_ticket_product(conn)
    pid = conn.execute("SELECT id FROM products WHERE name = '입장권'").fetchone()[0]
    m.update_product(conn, pid, "입장권", 3000, counting.TICKET_CATEGORY, True)
    kid = m.add_product(conn, "어린이 입장권", 2000, counting.TICKET_CATEGORY)
    snack = m.add_product(conn, "떡볶이", 3500, "분식")
    return pid, kid, snack


def _sell(conn, items, names, now=None):
    """Like the sell screen: cart → names → slip + tickets in one transaction."""
    c = cart_mod.Cart(conn)
    for pid, qty in items:
        for _ in range(qty):
            c.add(pid)
    units = counting.ticket_units(conn, c.lines)
    with transaction(conn):
        slip_id, slip_no, total = c.checkout("현금", now=now)
        issued = counting.issue(conn, slip_id, units, names, now=now)
    return slip_id, total, issued


# ------------------------------------------------------------------ mode
def test_mode_follows_the_plugin_and_the_switch(conn, ticket_on):
    assert counting.mode_on(conn)                       # plugin unlocked = 입장권 POS at once
    counting.set_mode(conn, False)
    assert not counting.mode_on(conn)
    counting.set_mode(conn, True)
    assert counting.mode_on(conn)
    plugins.unlock_all_for_demo(True)                   # normal demo: custom plugin is not in it
    assert not counting.mode_on(conn)


def test_ticket_product_is_made_once(conn, ticket_on):
    assert counting.needs_price(conn) and not counting.ticket_ready(conn)
    assert counting.ensure_ticket_product(conn, "4,000")       # the price the user chose
    row = conn.execute("SELECT name, price, category, is_quick FROM products").fetchall()
    assert [tuple(r) for r in row] == [("입장권", 4000, "입장권", 1)]
    assert counting.TICKET_CATEGORY in m.categories(conn) and counting.ticket_price(conn) == 4000
    assert counting.ticket_ready(conn) and not counting.needs_price(conn)
    assert not counting.ensure_ticket_product(conn, 9000)  # never again (even if it is hidden later)
    assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 1


def test_bad_ticket_price_makes_nothing(conn, ticket_on):
    for bad in (-1, "삼천", "1500.5"):
        with pytest.raises(ValueError):
            counting.ensure_ticket_product(conn, bad)
    assert not counting.ticket_ready(conn) and counting.ticket_price(conn) is None


def test_price_window_checks_the_value(monkeypatch):
    from app.ui import counting_ui, dialogs
    typed = ["삼천", "0", "2,500원"]
    warned, asked0 = [], []
    monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: typed.pop(0))
    monkeypatch.setattr(dialogs, "warn", lambda msg, parent=None: warned.append(msg))
    monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: asked0.append(msg) and False)
    assert counting_ui.ask_ticket_price(None) == 2500
    assert warned == ["가격에는 숫자만 넣어 주세요. (예: 3000)"] and "0원(무료)" in asked0[0]
    typed[:] = ["0"]
    monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: True)
    assert counting_ui.ask_ticket_price(None) == 0          # free, on purpose
    typed[:] = [None]
    assert counting_ui.ask_ticket_price(None) is None       # 취소


def test_only_ticket_units_need_names(conn, ticket_on):
    pid, kid, snack = _shop(conn)
    c = cart_mod.Cart(conn)
    for p in (pid, pid, kid, snack):
        c.add(p)
    units = counting.ticket_units(conn, c.lines)
    assert [u["product_name"] for u in units] == ["입장권", "입장권", "어린이 입장권"]
    assert [u["price"] for u in units] == [3000, 3000, 2000]


# ------------------------------------------------------------------ selling
def test_sale_gives_numbers_and_names(conn, ticket_on):
    pid, kid, snack = _shop(conn)
    slip_id, total, issued = _sell(conn, [(pid, 2), (kid, 1), (snack, 1)], ["김하늘", "", "박별"], t(13, 5))
    assert total == 3000 * 2 + 2000 + 3500
    assert [(x["no"], x["name"], x["product"]) for x in issued] == [
        ("001번", "김하늘", "입장권"), ("002번", "", "입장권"), ("003번", "박별", "어린이 입장권")]
    _, _, issued2 = _sell(conn, [(pid, 1)], ["  이 은하  "], t(13, 30))
    assert issued2[0]["no"] == "004번" and issued2[0]["name"] == "이 은하"   # numbers go on
    rows = counting.tickets(conn, DAY.isoformat())
    assert [r["no"] for r in rows] == ["004번", "003번", "002번", "001번"]
    first = rows[-1]
    assert (first["entries"], first["reentries"], first["inside"]) == (1, 0, True)   # bought = 입장
    assert counting.hm(first["bought"]) == "13시 05분" and first["slip_no"].startswith("20261206-")
    assert counting.summary(conn, DAY.isoformat()) == {"tickets": 4, "entries": 4, "reentries": 0, "inside": 4}


def test_numbers_start_again_each_day(conn, ticket_on):
    pid, _, _ = _shop(conn)
    _sell(conn, [(pid, 2)], ["가", "나"], t(13, 0))
    _, _, issued = _sell(conn, [(pid, 1)], ["다"], t(9, 0, DAY + dt.timedelta(days=1)))
    assert issued[0]["no"] == "001번"


def test_sale_and_tickets_are_all_or_nothing(conn, ticket_on):
    pid, _, _ = _shop(conn)
    c = cart_mod.Cart(conn)
    c.add(pid)
    units = counting.ticket_units(conn, c.lines)
    with pytest.raises(counting.CountError):
        with transaction(conn):
            slip_id, _, _ = c.checkout("현금", now=t(13, 0))
            counting.issue(conn, slip_id, units, ["가" * 21])      # too long: nothing at all is saved
    assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM cart_draft").fetchone()[0] == 1   # the cart is kept


# ------------------------------------------------------------------ 재입장
def test_reenter_and_leave(conn, ticket_on):
    pid, _, _ = _shop(conn)
    _, _, issued = _sell(conn, [(pid, 2)], ["김하늘", "박별"], t(13, 0))
    tid = issued[0]["id"]
    r = counting.leave(conn, tid, t(13, 40))
    assert not r["inside"]
    r = counting.reenter(conn, tid, t(14, 2))
    assert (r["no"], r["name"], r["entries"], r["reentries"], r["inside"]) == ("001번", "김하늘", 2, 1, True)
    r = counting.reenter(conn, tid, t(15, 30))           # no 나감 in between: still a 재입장
    assert r["reentries"] == 2
    assert [(k, counting.hm(a)) for k, a in counting.history(conn, tid)] == [
        ("in", "13시 00분"), ("out", "13시 40분"), ("in", "14시 02분"), ("in", "15시 30분")]
    counting.leave(conn, issued[1]["id"], t(14, 0))
    assert counting.summary(conn, DAY.isoformat()) == {"tickets": 2, "entries": 4, "reentries": 2, "inside": 1}
    with pytest.raises(counting.CountError) as e:
        counting.leave(conn, issued[1]["id"], t(14, 1))
    assert str(e.value) == "002번 박별 님은 이미 나갔어요."


def test_find_by_number_or_name(conn, ticket_on):
    pid, _, _ = _shop(conn)
    _sell(conn, [(pid, 4)], ["김하늘", "김하나", "박별", ""], t(12, 0))
    day = DAY.isoformat()
    for q in ("3", "03", "003", "003번", " 3 번"):
        assert [r["name"] for r in counting.find(conn, day, q)] == ["박별"]
    assert counting.find(conn, day, "99") == []
    assert sorted(r["name"] for r in counting.find(conn, day, "김하")) == ["김하나", "김하늘"]
    assert [r["no"] for r in counting.find(conn, day, "김하늘")] == ["001번"]    # exact name wins
    assert counting.find(conn, day, "") == []


def test_canceled_slip_ticket_cannot_be_used(conn, ticket_on):
    pid, _, _ = _shop(conn)
    slip_id, _, issued = _sell(conn, [(pid, 1)], ["김하늘"], t(12, 0))
    m.cancel_slip(conn, slip_id)
    with pytest.raises(counting.CountError) as e:
        counting.reenter(conn, issued[0]["id"], t(12, 30))
    assert "취소된 전표" in str(e.value)
    row = counting.tickets(conn, DAY.isoformat())[0]
    assert row["canceled"] and not row["inside"]
    assert counting.summary(conn, DAY.isoformat())["tickets"] == 0


def test_rename_and_names_limit(conn, ticket_on):
    pid, _, _ = _shop(conn)
    _, _, issued = _sell(conn, [(pid, 1)], [""], t(12, 0))
    assert counting.rename(conn, issued[0]["id"], " 김 하늘 ") == "김 하늘"
    assert counting.tickets(conn, DAY.isoformat())[0]["name"] == "김 하늘"
    with pytest.raises(counting.CountError) as e:
        counting.rename(conn, issued[0]["id"], "가" * 21)
    assert "20글자" in str(e.value)
    with pytest.raises(counting.CountError):
        counting.reenter(conn, 999)


def test_saved_even_if_the_program_is_killed(data_dir):
    """Every tap is saved at once: kill the process right after, the record is there."""
    script = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {os.getcwd()!r})
        from app import cart, counting, db, models, paths
        from app.db import transaction
        paths.set_data_dir({str(data_dir)!r})
        conn = db.connect(paths.db_path())
        pid = models.add_product(conn, "입장권", 3000, "입장권")
        c = cart.Cart(conn)
        c.add(pid)
        units = counting.ticket_units(conn, c.lines)
        with transaction(conn):
            slip_id, _, _ = c.checkout("현금")
            t = counting.issue(conn, slip_id, units, ["김하늘"])
        counting.reenter(conn, t[0]["id"])
        os._exit(1)
    """)
    subprocess.run([sys.executable, "-c", script], timeout=60)
    conn = db.connect(paths.db_path())
    try:
        rows = counting.tickets(conn, dt.date.today().isoformat())
        assert [(r["no"], r["name"], r["entries"], r["reentries"]) for r in rows] == [("001번", "김하늘", 2, 1)]
    finally:
        conn.close()


# ------------------------------------------------------------------ screens
def _pump(root, secs=0.3):
    end = time.time() + secs
    while time.time() < end:
        root.update()
        time.sleep(0.02)


def _app(conn):
    from conftest import new_tk_root
    from app.ui import retro
    from app.ui.main_window import App
    m.set_setting(conn, "shop_name", "별빛 분식")
    m.set_password(conn, "demo1234")
    root = new_tk_root()
    retro.init(root)
    return root, App(root, conn)


def _top(root, cls):
    return [x for x in root.winfo_children() if isinstance(x, cls)][-1]


def test_sell_screen_becomes_ticket_pos(conn, ticket_on, monkeypatch):
    from app.ui import counting_ui
    root, app = _app(conn)
    try:
        sell = app.tabs["sell"]
        app.show_tab("sell")
        _pump(root)
        assert sell.filter == "입장권"                       # opens on the 입장권 buttons
        assert [c for _, c, _, _ in sell.buttons] == ["입장권"]
        assert app.fkeys["F10"].cget("text") == "F10\n입장관리"
        assert ticket_on == [1] and counting.ticket_price(conn) == 3000   # the price was asked first
        app.mark_changed("products")
        _pump(root)
        assert ticket_on == [1]                                   # only once
        pid = sell.buttons[0][0]
        sell.add(pid)
        sell.add(pid)
        shown, seen = [], {}
        monkeypatch.setattr(counting_ui, "show_tickets",
                            lambda parent, issued, total: shown.append((issued, total)))

        def names():
            w = _top(root, counting_ui.NamesDialog)
            seen["step1"] = w.step.cget("text")
            for k in "ㄱㅣㅁㅎㅏㄴㅡㄹ":                       # 김하늘 with the keys in the window
                w.keys.type(k)
            w.keys.enter()                                # 다음
            seen["step2"] = w.step.cget("text")
            seen["ok"] = (w.ok_btn.cget("text"), w.keys.enter_key.cget("text"))
            w.skip()                                      # 이름 없이 = 발급
        root.after(300, names)
        sell.pay.set("카드")
        sell.checkout()
        assert seen["step1"].startswith("입장권 1 / 2") and seen["step2"].startswith("입장권 2 / 2")
        assert seen["ok"] == ("발급하기", "발급")
        issued, total = shown[0]
        assert [(x["no"], x["name"]) for x in issued] == [("001번", "김하늘"), ("002번", "")]
        assert total == "합계 6,000원"
        assert sell.cart.is_empty()
        assert counting_ui.tickets_text(issued) == "001번  김하늘\n002번  (이름 없음)"

        # 판매 취소 in the names window: nothing saved, the cart stays
        sell.add(pid)
        root.after(300, lambda: _top(root, counting_ui.NamesDialog).cancel())
        sell.checkout()
        assert not sell.cart.is_empty()
        assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 2
        sell.cart.clear()
        app.teardown()
    finally:
        root.destroy()


def test_normal_pos_has_no_ticket_steps(conn):
    """Without the custom plugin nothing changes (no 입장권 product, no names window)."""
    root, app = _app(conn)
    try:
        pid = m.add_product(conn, "떡볶이", 3500, "분식")
        app.mark_changed("products")
        app.show_tab("sell")
        _pump(root)
        sell = app.tabs["sell"]
        assert sell.filter == "전체" and [b[0] for b in sell.buttons] == [pid]
        sell.add(pid)
        sell.pay.set("카드")
        sell.checkout()
        assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 1
        app.teardown()
    finally:
        root.destroy()


def test_entry_window_reenter_by_number(conn, ticket_on):
    from app.ui import counting_ui
    pid, _, _ = _shop(conn)
    now = dt.datetime.now().replace(microsecond=0)
    _sell(conn, [(pid, 3)], ["김하늘", "박별", ""], now)
    root, app = _app(conn)
    try:
        seen = {}

        def drive():
            w = _top(root, counting_ui.EntryWindow)
            seen["cards0"] = {k: v.cget("text") for k, v in w.cards.items()}
            w.keys.type("2")                              # 002번 with the number keys
            _pump(root, 0.1)
            seen["sel"] = w.selected()["name"]
            w.keys.enter()                                # the big key = 재입장
            seen["msg1"] = w.msg.cget("text")
            w.q.set("박별")
            w.do_leave()
            seen["msg2"] = w.msg.cget("text")
            w.q.set("3")
            w.do_reenter()
            seen["msg3"] = w.msg.cget("text")
            w.q.set("77")
            w.do_reenter()
            seen["missing"] = w.msg.cget("text")
            w.q.set("")
            w.tv.selection_remove(*w.tv.selection())
            w.do_reenter()
            seen["empty"] = w.msg.cget("text")
            seen["rows"] = [w.tv.item(i, "values") for i in w.tv.get_children()]
            seen["cards"] = {k: v.cget("text") for k, v in w.cards.items()}
            w.tv.selection_set(w.tv.get_children()[1])
            w.on_select()
            seen["hist"] = w.hist.cget("text")
            w.cancel()
        root.after(400, drive)
        app.key_counting()
        assert seen["cards0"] == {"tickets": "3장", "entries": "3번", "reentries": "0번", "inside": "3명"}
        assert seen["sel"] == "박별"
        assert seen["msg1"].startswith("002번 박별 님") and seen["msg1"].endswith("재입장 (1번째)")
        assert seen["msg2"].startswith("002번 박별 님") and seen["msg2"].endswith("나감")
        assert seen["msg3"].startswith("003번 손님") and "재입장 (1번째)" in seen["msg3"]
        assert seen["missing"] == "'77' 입장권을 찾을 수 없어요."
        assert seen["empty"] == "입장권 번호나 이름을 넣어 주세요."
        assert [(r[0], r[1], r[4], r[5]) for r in seen["rows"]] == [
            ("003번", "-", "1번", "안"), ("002번", "박별", "1번", "밖"), ("001번", "김하늘", "0번", "안")]
        assert seen["cards"] == {"tickets": "3장", "entries": "5번", "reentries": "2번", "inside": "2명"}
        assert seen["hist"].startswith("002번 박별 님: ") and seen["hist"].count("입장") == 2 \
            and seen["hist"].endswith("나감")
        app.teardown()
    finally:
        root.destroy()


def test_entry_window_needs_the_plugin(conn, monkeypatch):
    from conftest import new_tk_root
    from app.ui import counting_ui, dialogs, retro
    plugins.unlock_all_for_demo(False)
    plugins.forget_cache()
    root = new_tk_root()
    retro.init(root)
    try:
        shown = []
        monkeypatch.setattr(dialogs, "message", lambda kind, msg, parent=None, buttons=(), **kw:
                            shown.append(msg) or None)

        class FakeApp:
            pass
        fa = FakeApp()
        fa.root, fa.conn = root, conn
        assert counting_ui.open_window(fa) is None
        assert "카운팅 스타 밤하늘에 펄" in shown[0] and "[다운로드]" in shown[0]
        assert not counting.mode_on(conn)
    finally:
        plugins.unlock_all_for_demo(True)
        plugins.forget_cache()
        root.destroy()


def test_settings_switch_turns_ticket_pos_off_and_on(conn, ticket_on):
    root, app = _app(conn)
    try:
        st = app.tabs["settings"]
        app.show_tab("settings")
        _pump(root)
        assert st.ticket_on.get() == 1
        st.ticket_on.set(0)
        st.toggle_ticket()
        assert not counting.mode_on(conn)
        app.show_tab("sell")
        _pump(root)
        sell = app.tabs["sell"]
        sell.add(sell.buttons[0][0])
        sell.pay.set("카드")
        sell.checkout()                                   # normal POS: no names window, no ticket
        assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0
        st.ticket_on.set(1)
        st.toggle_ticket()
        assert counting.mode_on(conn)
        app.teardown()
    finally:
        root.destroy()
