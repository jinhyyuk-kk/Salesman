"""Table numbers 1~8 (rotation) and the table-manager laptop link."""
import datetime as dt
import time

import pytest

from app import db, link, models as m, tables

NOW = dt.datetime(2026, 12, 20, 12, 0, 0)


def _sell(conn, shop, minutes=0):
    no = tables.next_free(conn)
    _, slip_no, _ = m.save_slip(conn, [(shop["콜라"], 1)], "현금",
                                now=NOW + dt.timedelta(minutes=minutes), table_no=no)
    return no, slip_no


def test_eight_tables_rotate_and_come_back(conn, shop):
    tables.set_on(conn, True)
    assert tables.is_on(conn) and tables.free_count(conn) == 8
    got = [_sell(conn, shop, i) for i in range(8)]
    assert [no for no, _ in got] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert tables.next_free(conn) is None and tables.free_count(conn) == 0
    st = tables.states(conn)
    assert st[2]["busy"] and st[2]["slip_no"] == got[2][1] and st[2]["order"] == 3
    assert st[2]["since"] == "2026-12-20 12:02:00"
    # the slip remembers its table
    row = conn.execute("SELECT table_no FROM slips WHERE slip_no = ?", (got[2][1],)).fetchone()
    assert row["table_no"] == 3
    # guests at 3 and 6 leave: 3 is freed, next goes round-robin after 8 -> 3, then 6
    assert tables.free(conn, 3) and tables.free(conn, 6)
    assert not tables.free(conn, 3)            # already free: nothing changes
    assert _sell(conn, shop, 10)[0] == 3
    assert _sell(conn, shop, 11)[0] == 6
    assert tables.next_free(conn) is None


def test_round_robin_skips_a_just_freed_table(conn, shop):
    a, _ = _sell(conn, shop)
    b, _ = _sell(conn, shop, 1)
    assert (a, b) == (1, 2)
    tables.free(conn, 1)
    assert tables.next_free(conn) == 3         # 1 rests until the others had a turn


def test_busy_table_cannot_be_given_twice(conn, shop):
    _sell(conn, shop)                           # table 1
    with pytest.raises(m.UserError):
        m.save_slip(conn, [(shop["콜라"], 1)], "현금", now=NOW, table_no=1)
    # nothing half-saved: one slip only, cart rules intact
    assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 1


def test_old_tap_never_frees_a_new_guest(conn, shop):
    no, old_slip = _sell(conn, shop)
    assert tables.free(conn, no, old_slip)
    tables.set_on(conn, True)
    m.set_setting(conn, "table_last", "0")
    no2, new_slip = _sell(conn, shop, 5)
    assert no2 == no
    # the manager's repeat of "free table 1 (old slip)" arrives late
    assert not tables.apply_request(conn, {"no": no, "want": "free", "slip": old_slip})
    assert tables.states(conn)[0]["busy"]
    assert tables.apply_request(conn, {"no": no, "want": "free", "slip": new_slip})
    assert not tables.states(conn)[0]["busy"]


def test_mark_busy_by_hand_and_bad_requests(conn):
    assert tables.mark_busy(conn, 4) and not tables.mark_busy(conn, 4)
    t4 = tables.states(conn)[3]
    assert t4["busy"] and t4["slip_no"] == "" and t4["order"] == 0
    assert tables.apply_request(conn, {"no": 4, "want": "free", "slip": ""})
    for bad in ({"no": 0, "want": "free"}, {"no": 9, "want": "busy"}, {"no": "x"}, {"no": 2, "want": "?"}):
        assert not tables.apply_request(conn, bad)


def test_canceling_a_slip_gives_the_table_back(conn, shop):
    _sell(conn, shop)
    sid = conn.execute("SELECT id FROM slips").fetchone()[0]
    m.cancel_slip(conn, sid)
    assert tables.free_count(conn) == 8


def test_old_file_gets_the_table_column(data_dir):
    from app import paths
    c = db.connect(paths.db_path())
    c.execute("ALTER TABLE slips DROP COLUMN table_no")
    c.close()
    c = db.connect(paths.db_path())
    try:
        assert "table_no" in {r[1] for r in c.execute("PRAGMA table_info(slips)")}
    finally:
        c.close()


def test_wire_format(conn, shop):
    _sell(conn, shop)
    w = tables.wire(conn)
    assert len(w) == 8 and w[0][:4] == [1, 1, 1, "12:00"] and w[1] == [2, 0, 0, "", ""]


# ---------------------------------------------------------------- link ---

def _until(cond, secs=6):
    end = time.time() + secs
    while not cond() and time.time() < end:
        time.sleep(0.02)
    return cond()


def test_manager_link_gets_tables_and_sends_taps(conn, shop):
    base = 47760
    c = link.CashierLink("1234", listen_port=base, send_port=base + 1, use_broadcast=False, table_port=base + 2)
    t = link.TableLink("1234", ["127.0.0.1"], listen_port=base + 2, send_port=base, use_broadcast=False,
                       name="테이블PC")
    other = link.TableLink("9999", ["127.0.0.1"], listen_port=base + 3, send_port=base, use_broadcast=False)
    assert c.start() and t.start() and other.start()
    try:
        no, slip = _sell(conn, shop)
        c.update_tables(tables.wire(conn))
        assert _until(t.connected)
        assert t.latest()[1][0][1] == 1
        assert _until(lambda: c.managers() == [("127.0.0.1", "테이블PC")])
        assert c.displays() == []               # a manager is not a customer screen
        # staff tap: free table 1. The cashier applies it on its main thread.
        t.request(no, "free", slip)
        assert t.pending() == {1: "free"}
        assert _until(lambda: bool(c._requests))
        for req in c.pop_requests():
            tables.apply_request(conn, req)
        c.update_tables(tables.wire(conn))
        assert _until(lambda: t.pending() == {} and t.latest()[1][0][1] == 0)
        assert not tables.states(conn)[0]["busy"]
        # a different link number never hears this cashier
        assert other.latest() is None
    finally:
        c.stop()
        t.stop()
        other.stop()


# ------------------------------------------------------------------ UI ---

tk = pytest.importorskip("tkinter")


def pump(root, secs=0.3):
    end = time.time() + secs
    while time.time() < end:
        root.update()
        time.sleep(0.01)


@pytest.fixture
def tapp(data_dir, monkeypatch):
    from conftest import new_tk_root
    from app import paths, presets
    from app.ui import dialogs, retro
    root = new_tk_root()
    said = {"toast": [], "info": [], "ask": []}
    answers = {"yesno": True}
    monkeypatch.setattr(dialogs, "toast", lambda msg, parent=None, ms=0: said["toast"].append(msg))
    monkeypatch.setattr(dialogs, "info", lambda msg, parent=None: said["info"].append(msg))
    monkeypatch.setattr(dialogs, "warn", lambda msg, parent=None: said["info"].append(msg))

    def yesno(msg, parent=None):
        said["ask"].append(msg)
        return answers["yesno"]
    monkeypatch.setattr(dialogs, "yesno", yesno)
    monkeypatch.setattr(link, "CASHIER_PORT", 47770)
    monkeypatch.setattr(link, "DISPLAY_PORT", 47771)
    monkeypatch.setattr(link, "TABLE_PORT", 47772)
    root.geometry("1024x768+0+0")
    retro.init(root)
    conn = db.connect(paths.db_path())
    presets.apply_festival_menu(conn)
    m.set_password(conn, "pass1234")
    from app.ui.main_window import App
    app = App(root, conn)
    pump(root)
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM products")}
    yield app, ids, said, answers
    if app.link is not None:
        app.link.stop()
    try:
        root.destroy()
    except tk.TclError:
        pass
    conn.close()


def _sell_one(app, pid):
    sell = app.tabs["sell"]
    sell.add(pid)
    sell.checkout()


def test_cashier_gives_tables_and_frees_them(tapp):
    app, ids, said, answers = tapp
    sell = app.tabs["sell"]
    # off: F7 explains how to turn it on, sales keep order numbers
    app.key_tables()
    assert "테이블 번호 쓰기" in said["info"][-1]
    _sell_one(app, ids["쿨피스"])
    assert said["toast"][-1].startswith("01번 주문서")
    # turn on in settings (checkbox) -> the link starts for the table laptop too
    st = app.tabs["settings"]
    app.show_tab("settings")
    st.table_on.set(1)
    st.toggle_tables()
    assert tables.is_on(app.conn) and app.link is not None
    app.show_tab("sell")
    sell._forget_done()                     # what the 2-second timer does after a sale
    assert sell.order_title.cget("text") == "테이블 (빈 곳 8)" and sell.order_lbl.cget("text") == "1번"
    _sell_one(app, ids["망고주스"])
    assert said["toast"][-1].startswith("1번 테이블로 안내해 주세요!")
    assert sell.order_title.cget("text") == "방금 판 테이블" and sell.order_lbl.cget("text") == "1번"
    _sell_one(app, ids["햄치즈"])
    assert said["toast"][-1].startswith("2번 테이블")
    row = app.conn.execute("SELECT table_no FROM slips ORDER BY id DESC LIMIT 1").fetchone()
    assert row["table_no"] == 2
    # the link carries the list for the manager laptop
    assert app.link._tables[0][:3] == [1, 1, 2] and app.link._tables[2][1] == 0
    # F7 window: tap table 1 (busy) -> asked, then free
    app.root.after(200, lambda: _tap_in_dialog(app, 1))
    app.key_tables()
    assert "1번 테이블 손님이 가셨나요?" in said["ask"][-1]
    assert not tables.states(app.conn)[0]["busy"] and app.tables_dialog is None
    # a tap that arrives from the manager laptop is applied on the main thread
    slip2 = tables.states(app.conn)[1]["slip_no"]
    app.link._requests.append({"no": 2, "want": "free", "slip": slip2})
    pump(app.root, 0.6)
    assert tables.free_count(app.conn) == 8
    assert app.link._tables[1][1] == 0


def _tap_in_dialog(app, no):
    d = app.tables_dialog
    d.board._tap(no)
    d.cancel()


def test_all_tables_busy_asks_for_take_away(tapp):
    app, ids, said, answers = tapp
    tables.set_on(app.conn, True)
    for n in range(1, 9):
        tables.mark_busy(app.conn, n)
    app.tables_changed()
    sell = app.tabs["sell"]
    assert sell.order_lbl.cget("text") == "빈 곳 없음"
    answers["yesno"] = False
    _sell_one(app, ids["쿨피스"])
    assert "빈 테이블이 없어요" in said["ask"][-1]
    assert len(sell.cart.lines) == 1 and app.conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 0
    answers["yesno"] = True
    sell.checkout()
    assert said["toast"][-1].startswith("포장 주문 (01번)")
    row = app.conn.execute("SELECT table_no FROM slips").fetchone()
    assert row["table_no"] is None


def test_manager_screen_shows_and_taps(tapp, monkeypatch):
    app, ids, said, answers = tapp
    from app.ui import table_ui

    class FakeLink:
        code = "1234"

        def __init__(self):
            self.rows = None
            self.sent = []
            self.ok = True

        def latest(self):
            return None if self.rows is None else (1, self.rows)

        def connected(self):
            return self.rows is not None and self.ok

        def pending(self):
            return {no: w for no, w, _ in self.sent}

        def request(self, no, want, slip=""):
            self.sent.append((no, want, slip))

        def stop(self):
            pass
    lk = FakeLink()
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    scr = table_ui.ManagerScreen(win, lk)
    pump(app.root)
    assert "찾는 중" in scr.status_lbl.cget("text")
    lk.rows = [[1, 1, 7, "12:05", "20261220-0007"]] + [[n, 0, 0, "", ""] for n in range(2, 9)]
    pump(app.root, 0.5)
    assert "연결됨" in scr.status_lbl.cget("text") and scr.count_lbl.cget("text") == "빈 테이블 7 / 8"
    _, _, s, i = scr.board.tiles[1]
    assert s.cget("text") == "사용 중" and i.cget("text") == "12:05부터 · 주문 07"
    assert scr.board.tiles[2][2].cget("text") == "비어 있음"
    scr.board._tap(1)
    assert lk.sent == [(1, "free", "20261220-0007")]
    assert scr.board.tiles[1][2].cget("text") == "비우는 중…"
    # declined: nothing sent
    answers["yesno"] = False
    scr.board._tap(3)
    assert len(lk.sent) == 1
    # mode off on the cashier
    lk.rows = []
    pump(app.root, 0.5)
    assert "꺼져 있어요" in scr.count_lbl.cget("text")
    scr.close()
    win.destroy()


def test_customer_done_page_shows_the_table(tapp):
    app, ids, said, answers = tapp
    from app.ui.customer import CustomerScreen
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    screen = CustomerScreen(win, link.DisplayLink("", (), listen_port=0, send_port=0, use_broadcast=False),
                            builtin=False, touch_lock=False)
    screen._show_done({"order": 7, "total": 2500, "table": 3})
    assert screen.done_title.cget("text") == "테이블 번호" and screen.done_order.cget("text") == "3번"
    assert "3번 테이블" in screen.done_msg.cget("text")
    screen._show_done({"order": 7, "total": 2500, "table": 0})
    assert screen.done_title.cget("text") == "포장 주문" and screen.done_order.cget("text") == "07번"
    screen._show_done({"order": 7, "total": 2500})
    assert screen.done_title.cget("text") == "주문 번호"
    screen.close()
    win.destroy()


def test_login_offers_table_manager(tapp):
    app, ids, said, answers = tapp
    from app.ui.login import LoginFrame
    win = tk.Toplevel(app.root)
    hit = []
    lf = LoginFrame(win, app.conn, lambda: None, lambda: None, lambda: hit.append("t"))
    found = []

    def walk(w):
        for ch in w.winfo_children():
            if isinstance(ch, tk.Button) and ch.cget("text") == "테이블 관리로 쓰기":
                found.append(ch)
            walk(ch)
    walk(lf)
    found[0].invoke()
    assert hit == ["t"]
    win.destroy()
