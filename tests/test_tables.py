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
    w = tables.wire(conn, {1: "abc"}, {1: "토끼"})
    assert len(w) == 8 and w[0][:4] == [1, 1, 1, "12:00"] and w[1] == [2, 0, 0, "", "", "", [], ""]
    assert w[0][5] == "abc" and w[0][6] == [["콜라", 1, ""]] and w[0][7] == "토끼"
    from app.ui import table_ui
    assert table_ui.from_wire(w)[0]["name"] == "토끼"
    # a packet from an older cashier (7 items per table) still works
    assert table_ui.from_wire([w[0][:7]])[0]["name"] == ""


def test_items_and_recent_orders(conn, shop):
    no, slip = _sell(conn, shop)
    _, slip2, _ = m.save_slip(conn, [(shop["버거세트"], 2), (shop["감자칩"], 1)], "현금",
                              now=NOW + dt.timedelta(minutes=3), table_no=tables.next_free(conn))
    assert tables.items_of(conn, slip2) == [["버거세트", 2, "버거, 콜라"], ["감자칩", 1, ""]]
    many = [(shop[n], 1) for n in ("콜라", "사이다", "버거", "감자칩")] + [(shop["버거세트"], 1)]
    _, slip3, _ = m.save_slip(conn, many + [(shop["콜라"], 2)], "카드", now=NOW + dt.timedelta(minutes=4))
    it = tables.items_of(conn, slip3, limit=3)
    assert len(it) == 4 and it[-1] == ["외 3개", 0, ""]
    orders = tables.recent_orders(conn, now=NOW)
    assert [o[0] for o in orders] == [slip, slip2, slip3]
    assert orders[1][1:4] == [2, 2, "12:03"] and orders[2][2] == 0      # no table
    sid = conn.execute("SELECT id FROM slips WHERE slip_no = ?", (slip3,)).fetchone()[0]
    m.cancel_slip(conn, sid)
    assert [o[0] for o in tables.recent_orders(conn, now=NOW)] == [slip, slip2]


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
    _sell_one(app, ids["사이다"])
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
    _sell_one(app, ids["콜라"])
    assert said["toast"][-1].startswith("1번 테이블로 안내해 주세요!")
    assert sell.order_title.cget("text") == "방금 판 테이블" and sell.order_lbl.cget("text") == "1번"
    _sell_one(app, ids["김밥"])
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
    _sell_one(app, ids["사이다"])
    assert "빈 테이블이 없어요" in said["ask"][-1]
    assert len(sell.cart.lines) == 1 and app.conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 0
    answers["yesno"] = True
    sell.checkout()
    assert said["toast"][-1].startswith("포장 주문 (01번)")
    row = app.conn.execute("SELECT table_no FROM slips").fetchone()
    assert row["table_no"] is None


class FakeLink:
    code = "1234"

    def __init__(self):
        self.rows = None
        self.sent = []
        self.ok = True
        self.order_list = []
        self.pics = {}

    def latest(self):
        return None if self.rows is None else (1, self.rows)

    def connected(self):
        return self.rows is not None and self.ok

    def pending(self):
        return {no: w for no, w, _ in self.sent}

    def request(self, no, want, slip=""):
        self.sent.append((no, want, slip))

    def orders(self):
        return list(self.order_list)

    def picture(self, pid):
        return self.pics.get(pid)

    def stop(self):
        pass


def _png(color=(90, 160, 230, 255), size=40):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (size, size), color).save(buf, "PNG")
    return buf.getvalue()


def test_manager_screen_shows_and_taps(tapp):
    app, ids, said, answers = tapp
    from app.ui import table_ui
    lk = FakeLink()
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    scr = table_ui.ManagerScreen(win, lk)
    pump(app.root)
    assert "찾는 중" in scr.status_lbl.cget("text")
    lk.pics["p1"] = _png()
    lk.rows = [[1, 1, 7, "12:05", "20261220-0007", "p1", [["김밥 세트", 1, "김밥, 사이다"], ["콜라", 2, ""]]]] + \
        [[n, 0, 0, "", "", "", []] for n in range(2, 9)]
    pump(app.root, 0.5)
    assert "연결됨" in scr.status_lbl.cget("text") and scr.count_lbl.cget("text") == "빈 테이블 7 / 8"
    t1 = scr.board.tiles[1]
    assert t1["state"].cget("text") == "사용 중"
    assert t1["items"].cget("text") == "12:05부터 · 주문 07\n김밥 세트 ×1\n · 김밥, 사이다\n콜라 ×2"
    assert t1["pic"].winfo_manager() == "pack" and t1["pic"].image.width() == 20     # the character, half size beside the order
    assert scr.board.tiles[2]["state"].cget("text") == "비어 있음" and not scr.board.tiles[2]["pic"].winfo_manager()
    # tiles sit like the floor drawing: 3 higher than 1, 5 level with 1, 4 under 3
    pump(app.root, 0.2)
    y = {n: scr.board.tiles[n]["tile"].winfo_y() for n in (1, 3, 4, 5, 7)}
    x = {n: scr.board.tiles[n]["tile"].winfo_x() for n in (1, 2, 3, 5, 7)}
    assert y[3] < y[1] and y[1] == y[5] and y[3] == y[7] and y[4] > y[3]
    assert x[1] == x[2] < x[3] < x[5] < x[7]
    scr.board._tap(1)
    assert lk.sent == [(1, "free", "20261220-0007")]
    assert scr.board.tiles[1]["state"].cget("text") == "비우는 중…"
    answers["yesno"] = False                # declined: nothing sent
    scr.board._tap(3)
    assert len(lk.sent) == 1
    lk.rows = []                            # mode off on the cashier
    pump(app.root, 0.5)
    assert "꺼져 있어요" in scr.count_lbl.cget("text")
    scr.close()
    win.destroy()


def test_kitchen_pops_up_new_orders_with_a_sound(tapp):
    app, ids, said, answers = tapp
    from app.ui import table_ui
    lk = FakeLink()
    rang = []
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    lk.rows = [[n, 0, 0, "", "", "", []] for n in range(1, 9)]
    lk.order_list = [["20261220-0001", 1, 1, "11:50", [["사이다", 1, ""]]]]     # before the screen opened
    scr = table_ui.ManagerScreen(win, lk, role="kitchen", sound=lambda w: rang.append(1))
    pump(app.root, 0.5)
    assert scr.alert_box is None and rang == []
    lk.order_list += [["20261220-0002", 2, 3, "12:01", [["떡볶이 세트", 1, "떡볶이, 콜라"]]],
                      ["20261220-0003", 3, 0, "12:02", [["김밥", 2, ""]]]]
    pump(app.root, 0.5)
    assert scr.alert_box is not None and rang == [1]
    texts = [w.cget("text") for w in scr.alert_box.winfo_children() if isinstance(w, tk.Label)]
    assert "새 주문이 들어왔어요!" in texts and "3번 테이블" in texts
    assert "떡볶이 세트 ×1\n · 떡볶이, 콜라" in texts and "다음 주문 1개가 더 있어요" in texts
    # a tap closes it; the next one (no table) pops up with its own sound
    assert scr.alert_box.bind("<Button-1>")         # a tap anywhere on it closes it
    scr.close_alert()
    pump(app.root, 0.2)
    texts = [w.cget("text") for w in scr.alert_box.winfo_children() if isinstance(w, tk.Label)]
    assert "주문 03번" in texts and rang == [1, 1]
    # closes by itself after 10 seconds (counted down once a second)
    scr._alert_left = 0
    scr._tick_alert()
    assert scr.alert_box is None
    pump(app.root, 0.4)
    assert scr.alert_box is None and rang == [1, 1]        # already seen orders never pop up again
    scr.close()
    win.destroy()


def test_order_sound_file_and_player():
    import wave
    from app import paths, sound
    with wave.open(sound.order_wav()) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 22050)
        assert 1.0 < w.getnframes() / w.getframerate() < 5.0
    assert paths.resource_path("assets", "sounds", "order.wav") == sound.order_wav()

    class W:
        rung = 0

        def bell(self):
            W.rung += 1
    how = sound.play_order(W())          # never raises, even without speakers
    assert how in ("winsound", "paplay", "aplay", "bell", "")


def test_table_characters_library(conn, tmp_path):
    from app import table_chars
    src = tmp_path / "토끼.png"
    src.write_bytes(_png((250, 120, 160, 255), 300))
    name = table_chars.add(str(src))
    assert name == "토끼.png" and table_chars.add(str(src)) == "토끼 (2).png"
    assert table_chars.library() == ["토끼 (2).png", "토끼.png"]
    table_chars.assign(conn, 3, name)
    table_chars.assign(conn, 5, "토끼 (2).png")
    assert table_chars.assigned(conn) == {3: "토끼.png", 5: "토끼 (2).png"}
    png = table_chars.thumb_png(name)
    from PIL import Image
    import io
    with Image.open(io.BytesIO(png)) as im:
        assert im.size == (table_chars.THUMB, table_chars.THUMB) and im.mode == "RGBA"
    ids, pics = table_chars.wire_pics(conn)
    assert set(ids) == {3, 5} and ids[3] in pics and len(pics[ids[3]]) < 20000
    table_chars.remove(conn, "토끼 (2).png")
    assert table_chars.assigned(conn) == {3: "토끼.png"}
    table_chars.assign(conn, 3, None)
    assert table_chars.assigned(conn) == {}
    with pytest.raises(m.UserError):
        bad = tmp_path / "a.txt"
        bad.write_text("x")
        table_chars.add(str(bad))
    # a broken picture never stops the screen
    (tmp_path / "깨짐.png").write_bytes(b"not a png")
    nm = table_chars.add(str(tmp_path / "깨짐.png"))
    assert table_chars.thumb_png(nm) is None


def test_pictures_and_orders_go_over_the_link(conn, shop):
    base = 47790
    c = link.CashierLink("", listen_port=base, send_port=base + 1, use_broadcast=False, table_port=base + 2)
    t = link.TableLink("", ["127.0.0.1"], listen_port=base + 2, send_port=base, use_broadcast=False,
                       name="주방PC", role="kitchen")
    assert c.start() and t.start()
    try:
        import random
        from PIL import Image
        import io
        rnd = random.Random(1)
        im = Image.new("RGBA", (88, 88))
        im.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256), 255) for _ in range(88 * 88)])
        buf = io.BytesIO()
        im.save(buf, "PNG")
        big = buf.getvalue()                  # noisy: several packets long
        assert len(big) > 2 * link.PIC_CHUNK
        from app import table_chars
        pid = table_chars.pic_id(big)
        _sell(conn, shop)
        c.update_tables(tables.wire(conn, {1: pid}), tables.recent_orders(conn, now=NOW), {pid: big})
        assert _until(lambda: t.picture(pid) == big, 10)
        assert _until(lambda: c.managers() == [("127.0.0.1", "주방PC (주방)")])
        assert t.orders()[0][2] == 1 and t.latest()[1][0][5] == pid
    finally:
        c.stop()
        t.stop()


def test_big_orders_still_fit_one_packet():
    rows = [[n, 1, n, "12:00", f"20261220-{n:04d}", "abcdef123456",
             [["아주아주긴상품이름입니다", 99, "구성품하나, 구성품둘, 구성품셋, 구성품넷"]] * 6] for n in range(1, 9)]
    orders = [[f"20261220-{n:04d}", n, n % 9, "12:00", rows[0][6]] for n in range(1, 30)]
    t2, o2 = link.fit_tables(rows, orders)
    assert len(link.encode("tables", "1234", seq=1, tables=t2, orders=o2)) <= link.MAX_PACKET
    assert o2 and o2[-1] == orders[-1]          # the newest order always stays


def test_character_picker_assigns_a_picture(tapp, tmp_path, monkeypatch):
    app, ids, said, answers = tapp
    from app import table_chars
    from app.ui import table_ui
    src = tmp_path / "곰.png"
    src.write_bytes(_png((120, 200, 120, 255), 120))
    tables.set_on(app.conn, True)
    app.restart_link()
    from app.ui import filepick
    monkeypatch.setattr(filepick, "ask_open", lambda *a, **k: [str(src)])

    def pick_in_dialog():
        d = app.tables_dialog
        assert d.char_mode
        def in_picker():
            pk = [w for w in d.winfo_children() if isinstance(w, table_ui.CharacterPicker)][0]
            pk.add()
            assert table_chars.library() == ["곰.png"]
            pk.choose("곰.png")
        d.after(150, in_picker)
        d.board._tap(4)
        assert d.board.tiles[4]["pic"].winfo_manager() == "pack"
        d.cancel()
    app.root.after(200, pick_in_dialog)
    app.key_tables(char_mode=True)
    assert table_chars.assigned(app.conn) == {4: "곰.png"}
    # the picture goes to the table laptops with the table list
    assert app.link._tables[3][5] and app.link._tables[3][5] in app.link._pics


def test_customer_done_page_shows_the_table(tapp):
    app, ids, said, answers = tapp
    from app.ui.customer import CustomerScreen
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    screen = CustomerScreen(win, link.DisplayLink("", (), listen_port=0, send_port=0, use_broadcast=False),
                            touch_lock=False)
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


def test_character_limit_and_names(conn, tmp_path):
    from app import table_chars
    srcs = []
    for i in range(table_chars.MAX + 1):
        p = tmp_path / f"c{i:02d}.png"
        p.write_bytes(_png((10 * i, 100, 200, 255), 40))
        srcs.append(p)
    for p in srcs[:table_chars.MAX]:
        table_chars.add(str(p))
    assert len(table_chars.library()) == table_chars.MAX == 15 and table_chars.room() == 0
    with pytest.raises(m.UserError, match="15개까지"):
        table_chars.add(str(srcs[-1]))
    assert len(table_chars.library()) == 15
    # names: default is the file name, can be changed, trimmed, reset
    assert table_chars.name_of(conn, "c03.png") == "c03"
    assert table_chars.rename(conn, "c03.png", "  하얀   토끼 ") == "하얀 토끼"
    assert table_chars.name_of(conn, "c03.png") == "하얀 토끼"
    with pytest.raises(m.UserError, match="10글자"):
        table_chars.rename(conn, "c03.png", "가" * 11)
    assert table_chars.rename(conn, "c03.png", "가" * 10) == "가" * 10
    with pytest.raises(m.UserError):
        table_chars.rename(conn, "없는.png", "곰")
    table_chars.assign(conn, 2, "c03.png")
    assert table_chars.wire_names(conn) == {2: "가" * 10}
    assert table_chars.rename(conn, "c03.png", "") == "c03"
    table_chars.rename(conn, "c04.png", "곰")
    table_chars.remove(conn, "c04.png")       # name goes with the picture
    assert "c04.png" not in table_chars._load(conn, "table_char_names")
    assert table_chars.room() == 1
    table_chars.add(str(srcs[-1]))
    assert table_chars.room() == 0


def test_picker_names_and_limit_in_the_window(tapp, tmp_path, monkeypatch):
    app, ids, said, answers = tapp
    from app import table_chars
    from app.ui import dialogs, filepick, table_ui
    srcs = []
    for i in range(17):
        p = tmp_path / f"p{i:02d}.png"
        p.write_bytes(_png((200, 10 * i, 120, 255), 60))
        srcs.append(str(p))
    monkeypatch.setattr(filepick, "ask_open", lambda *a, **k: srcs)
    warned = []
    monkeypatch.setattr(dialogs, "warn", lambda msg, parent=None: warned.append(msg))
    monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: "꼬마 곰")
    tables.set_on(app.conn, True)
    seen = {}

    def go():
        pk = table_ui.CharacterPicker(app.root, app.conn, 3)
        pk.add()                                   # 17 chosen: 15 go in, 2 are left out
        seen["count"] = len(table_chars.library())
        seen["warn"] = list(warned)
        seen["add_state"] = str(pk.add_btn.cget("state"))
        seen["cells"] = len(pk.grid_box.winfo_children())
        seen["page"] = pk.page_lbl.cget("text")
        pk.rename("p05.png")
        seen["name"] = table_chars.name_of(app.conn, "p05.png")
        labels = [w.cget("text") for c in pk.grid_box.winfo_children() for w in c.winfo_children()
                  if isinstance(w, tk.Label)]
        seen["label"] = "꼬마 곰" in labels
        pk.update_idletasks()
        seen["fits"] = pk.winfo_reqheight() <= 728
        pk.choose("p05.png")
    app.root.after(100, go)
    pump(app.root, 1.0)
    assert seen["count"] == 15 and seen["cells"] == 15
    assert seen["warn"] and "2장은 넣지 못했어요" in seen["warn"][0]
    assert seen["add_state"] == "disabled" and seen["page"] == "그림 15 / 15개"
    assert seen["name"] == "꼬마 곰" and seen["label"] and seen["fits"]
    # the name shows under the picture on a free table tile
    table_chars.assign(app.conn, 3, "p05.png")
    d = table_ui.TablesDialog(app)
    try:
        t = d.board.tiles[3]
        assert t["name"].cget("text") == "꼬마 곰" and t["name"].winfo_manager() == "pack"
        assert d.board.tiles[4]["name"].winfo_manager() == ""
    finally:
        d.destroy()


def test_congestion_levels(conn, shop):
    import datetime as _dt
    tables.set_on(conn, True)
    c = tables.congestion(conn)
    assert c["level"] == "여유" and c["free"] == 8 and c["oldest"] == 0
    now = _dt.datetime.now()
    for no in range(1, 9):
        tables.take(conn, no, f"x-{no}", now - _dt.timedelta(minutes=no * 5))
    c = tables.congestion(conn, now)
    assert c["level"] == "꽉 참" and c["free"] == 0
    assert c["oldest_no"] == 8 and 39 <= c["oldest"] <= 40


def test_second_screen_shows_tables(conn, shop):
    from conftest import new_tk_root
    root = new_tk_root()
    from app.ui import retro
    from app.ui.main_window import App
    try:
        retro.init(root)
        tables.set_on(conn, True)
        app = App(root, conn)
        assert app.toggle_second_screen() is True
        scr = app.second_screen
        pump(root)
        assert scr.panel.level.cget("text") == "여유"
        _sell(conn, shop)
        app.tables_changed()
        pump(root)
        assert "사용 중 1 / 8" in scr.panel.counts.cget("text")
        assert scr.panel.board.data[1]["busy"]
        app.toggle_second_screen()
        assert app.second_screen is None
        app.on_close()
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_order_popups_only_with_the_kitchen_plugin(conn, shop):
    """주방 주문 알림 is a plugin: without it the cashier sends no orders and the
    kitchen laptop knows it (its 재고 알림 still works: that is basic)."""
    base = 47800
    c = link.CashierLink("", listen_port=base, send_port=base + 1, use_broadcast=False, table_port=base + 2)
    t = link.TableLink("", ["127.0.0.1"], listen_port=base + 2, send_port=base, use_broadcast=False,
                       name="주방PC", role="kitchen")
    assert c.start() and t.start()
    try:
        _sell(conn, shop)
        c.update_tables(tables.wire(conn, {}), tables.recent_orders(conn, now=NOW), {}, order_alerts=False)
        assert _until(lambda: t.latest() is not None)
        assert _until(lambda: t.order_alerts() is False)
        assert t.orders() == []
        c.update_tables(tables.wire(conn, {}), tables.recent_orders(conn, now=NOW), {}, order_alerts=True)
        assert _until(lambda: t.order_alerts() is True and t.orders() != [])
    finally:
        c.stop()
        t.stop()


def test_kitchen_hint_follows_the_plugin(tapp):
    app, ids, said, answers = tapp
    from app.ui import table_ui
    lk = FakeLink()
    lk.alerts_on = False
    lk.order_alerts = lambda: lk.alerts_on
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    scr = table_ui.ManagerScreen(win, lk, role="kitchen", sound=lambda w: None)
    lk.rows = [[n, 0, 0, "", "", "", []] for n in range(1, 9)]
    scr._render()
    assert scr.hint_lbl.cget("text") == table_ui.KITCHEN_HINT_OFF
    lk.alerts_on = True
    scr._render()
    assert scr.hint_lbl.cget("text") == table_ui.KITCHEN_HINT_ON
    scr.quit()
    win.destroy()


def test_stale_tap_never_frees_a_new_guest(conn, shop, monkeypatch):
    """The cashier's F7 / second screen showed guest A at table 1. Meanwhile the
    문지기 freed it and guest B got table 1. A tap from the old picture must not
    free B (that let a third guest be seated on top of B)."""
    from app.ui import dialogs, table_ui
    said = []
    monkeypatch.setattr(dialogs, "info", lambda msg, parent=None: said.append(msg))
    tables.set_on(conn, True)
    no, slip_a = _sell(conn, shop)
    old_view = {t["no"]: t for t in table_ui.from_wire(tables.wire(conn))}[no]     # the screen: A at 1
    assert tables.free(conn, no, slip_a)                                          # 문지기: A left
    m.set_setting(conn, "table_last", "0")
    no_b, slip_b = _sell(conn, shop, 1)                                           # B gets table 1
    assert no_b == no
    assert not table_ui.apply_tap(None, conn, old_view, "free")                   # old picture: refused
    assert {t["no"]: t for t in tables.states(conn)}[no]["slip_no"] == slip_b     # B still sits there
    assert said and "그 사이에 바뀌었어요" in said[-1]
    fresh = {t["no"]: t for t in table_ui.from_wire(tables.wire(conn))}[no]
    assert table_ui.apply_tap(None, conn, fresh, "free")                          # the real B: freed
    assert tables.next_free(conn) is not None


def test_manager_stops_asking_once_another_guest_sits(conn, shop):
    base = 47810
    c = link.CashierLink("", listen_port=base, send_port=base + 1, use_broadcast=False, table_port=base + 2)
    t = link.TableLink("", ["127.0.0.1"], listen_port=base + 2, send_port=base, use_broadcast=False,
                       name="출구", role="table")
    assert c.start() and t.start()
    try:
        tables.set_on(conn, True)
        no, slip_a = _sell(conn, shop)
        tables.free(conn, no, slip_a)
        m.set_setting(conn, "table_last", "0")
        _sell(conn, shop, 1)                              # B now at the same table
        t.request(no, "free", slip_a)                     # an old tap for A
        c.update_tables(tables.wire(conn), [], {})
        assert _until(lambda: no not in t.pending())      # dropped: the screen shows B again
        for req in c.pop_requests():
            assert not tables.apply_request(conn, req)     # and the cashier refuses it anyway
        assert tables.states(conn)[no - 1]["busy"]
    finally:
        c.stop()
        t.stop()
