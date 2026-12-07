"""체험판: pretend tables, the coach link, the 지혜's 22 gate and the lesson screens."""
import json
import time

import pytest

from app import db, models as m, owner, paths, practice

# a menu shaped like a shop's owner data (made-up names: no real shop data in the tests)
MENU = {"version": 1, "shop_name": "지혜's 22",
        "products": [{"name": "토스트", "price": 2500, "category": "음식", "quick": True},
                     {"name": "핫도그", "price": 2000, "category": "음식", "quick": True},
                     {"name": "우유", "price": 1500, "category": "음료", "quick": True},
                     {"name": "식혜", "price": 1500, "category": "음료", "quick": True}],
        "sets": [{"name": "토스트 세트", "price": 3500, "category": "세트", "quick": True,
                  "parts": [[["토스트"], 1], [["우유", "식혜"], 1]]}],
        "settings": {"group_sets": "1"}}


# ------------------------------------------------------------- door logic
def test_doorkeeper_frees_only_tables_whose_guest_left():
    d = practice.DoorPractice()
    assert d.seat(3) == "" and d.seat(5) == ""
    assert "벌써 손님" in d.seat(3)
    slip3 = d.tables[3]["slip"]
    # tapping a table whose guest is still eating: wrong, and the guest keeps the table
    right, msg = d.tap(5, "free", d.tables[5]["slip"])
    assert not right and "아직 앉아" in msg
    assert d.tables[5]["busy"] and d.bad == 1
    assert d.leave(3) == "" and d.hand == [3]
    assert "벌써 나갔" in d.leave(3)
    right, msg = d.tap(3, "free", slip3)
    assert right and "맞았어요" in msg
    assert not d.tables[3]["busy"] and d.hand == [] and d.ok == 1
    assert "비어 있어요" in d.tap(3, "free")[1]
    assert "손님이 없어요" in d.leave(1)


def test_old_screen_never_frees_a_new_guest():
    d = practice.DoorPractice()
    d.seat(2)
    old = d.tables[2]["slip"]
    d.leave(2)
    d.tap(2, "free", old)
    d.seat(2)                          # a new guest sat down meanwhile
    d.leave(2)
    right, msg = d.tap(2, "free", old)
    assert not right and "바뀌었어요" in msg and d.tables[2]["busy"]


def test_random_guests_and_reset():
    import random
    d = practice.DoorPractice(rng=random.Random(1))
    for _ in range(8):
        assert d.seat_random() == ""
    assert d.seat_random() == "빈 테이블이 없어요."
    for _ in range(8):
        assert d.leave_random() == ""
    assert d.leave_random() == "앉아 있는 손님이 없어요."
    assert sorted(d.hand) == list(range(1, 9))
    d.apply("reset")
    assert d.summary() == {"busy": [], "left": [], "hand": [], "ok": 0, "bad": 0}


def test_wire_rows_fit_the_real_table_screen():
    from app.ui.table_ui import from_wire
    d = practice.DoorPractice()
    d.seat(4)
    rows = from_wire(d.wire())
    assert [t["no"] for t in rows] == list(range(1, 9))
    assert rows[3]["busy"] and rows[3]["slip"] == d.tables[4]["slip"] and not rows[0]["busy"]


def test_screen_link_stands_in_for_the_table_link():
    seen = []
    d = practice.DoorPractice()
    d.seat(1)
    d.leave(1)
    lk = practice.PracticeScreenLink(d, on_tap=lambda *a: seen.append(a))
    assert lk.connected() and lk.pending() == {} and lk.orders() == []
    assert not hasattr(lk, "send_stock")          # no [재고 알림] on the 문지기 screen
    lk.request(1, "free", d.tables[1]["slip"])
    assert seen == [(1, "free", True, "맞았어요! 1번 테이블이 '비어 있음'이 됐어요.")]
    k = practice.KitchenPractice([(7, "토스트", "음식")])
    got = []
    lk2 = practice.PracticeScreenLink(d, k, on_stock=lambda *a: got.append(a))
    assert hasattr(lk2, "send_stock")
    lk2.send_stock(7, "out")
    assert got == [("토스트", "out")] and lk2.stock_menu() == [[7, "토스트", "음식", "out"]]


# ---------------------------------------------------------------- network
def _wait(cond, secs=6):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_coach_commands_reach_the_trainee_once_and_in_order():
    coach = practice.PracticeCoach(listen_port=47900, send_port=47901, use_broadcast=False)
    trainee = practice.PracticeTrainee("연습1", peer_ips=["127.0.0.1"], listen_port=47901,
                                       send_port=47900, use_broadcast=False)
    assert coach.start() and trainee.start()
    try:
        assert _wait(lambda: coach.trainees())
        t = coach.trainees()[0]
        assert t["name"] == "연습1" and t["state"]["screen"] == "menu"
        coach.send(t["key"], "door")
        coach.send(t["key"], "seat", 3)
        coach.send(t["key"], "leave", 3)
        got = []
        assert _wait(lambda: got.extend(trainee.pop_commands()) or len(got) >= 3)
        time.sleep(1.0)                                     # repeats must not be done twice
        got.extend(trainee.pop_commands())
        assert [(c["op"], c["no"]) for c in got] == [("door", None), ("seat", 3), ("leave", 3)]
        assert _wait(lambda: coach.waiting() == 0)
        trainee.set_state({"screen": "door", "busy": [3]})
        assert _wait(lambda: coach.trainees()[0]["state"].get("screen") == "door")
        with pytest.raises(ValueError):
            coach.send(t["key"], "format_disk")
    finally:
        coach.stop()
        trainee.stop()


def test_one_window_heard_on_two_addresses_is_listed_once():
    c = practice.PracticeCoach(use_broadcast=False)
    hi = {"t": "pr-hi", "name": "교실PC", "iid": "abc", "state": {"screen": "menu"}, "done": []}
    c._handle(hi, "192.168.0.7")
    c._handle(hi, "127.0.0.1")
    assert [(t["key"], t["ip"]) for t in c.trainees()] == [("abc", "192.168.0.7")]


def test_trainee_ignores_unknown_and_other_trainees_commands():
    tr = practice.PracticeTrainee("A", use_broadcast=False)
    tr._handle({"t": "pr-cmd", "id": "x-1", "op": "rm -rf"}, "1.2.3.4")
    tr._handle({"t": "pr-cmd", "id": "x-2", "op": "seat", "no": 1, "to": "B"}, "1.2.3.4")
    tr._handle({"t": "pr-cmd", "op": "seat", "no": 1}, "1.2.3.4")
    assert tr.pop_commands() == []
    tr._handle({"t": "pr-cmd", "id": "x-3", "op": "seat", "no": 1, "to": tr.iid}, "1.2.3.4")
    tr._handle({"t": "pr-cmd", "id": "x-3", "op": "seat", "no": 1, "to": tr.iid}, "1.2.3.4")
    assert tr.pop_commands() == [{"id": "x-3", "op": "seat", "no": 1}]


# ------------------------------------------------------- gate and lesson
def test_tutorial_only_with_jihye_data(conn):
    from app.ui import tutorial
    assert not tutorial.allowed(conn)
    m.set_setting(conn, "shop_name", "지혜's 22")
    assert not tutorial.allowed(conn)                 # the name alone is not the data
    owner.apply(conn, MENU)
    assert tutorial.allowed(conn)
    m.set_setting(conn, "shop_name", "지혜’s  22")      # typed with a curly quote / spaces
    assert tutorial.allowed(conn)
    m.set_setting(conn, "shop_name", "다른 가게")
    assert not tutorial.allowed(conn)


def test_lesson_follows_the_shop_menu(conn):
    from app.ui import tutorial
    owner.apply(conn, MENU)
    ls = tutorial.Lesson(conn)
    assert (ls.item1, ls.item2, ls.set_name, ls.pick) == ("토스트", "우유", "토스트 세트", "식혜")
    assert ls.total == 2500 + 1500 + 3500 and ls.paid == 10000
    steps = ls.cashier_steps()
    assert "[토스트]" in steps[0] and "[우유]" in steps[1]
    assert "[세트 메뉴] 버튼 → 토스트 세트 → 식혜를 골라요." in steps[2]
    assert "거스름돈 2,500원" in steps[5]
    assert ls.kitchen_steps()[0][1] == ("토스트", "low")
    assert [r[1] for r in ls.kitchen_menu] == ["토스트", "핫도그", "우유", "식혜"]


def test_josa():
    from app.ui.tutorial import josa
    assert josa("토스트", "이/가") == "토스트가"
    assert josa("김밥", "을/를") == "김밥을"
    assert josa("식혜", "으로/로") == "식혜로"
    assert josa("김밥", "으로/로") == "김밥으로"
    assert josa("콜", "으로/로") == "콜로"


def test_menu_copy_goes_to_the_practice_file_and_is_removed(conn, tmp_path):
    from app.ui import tutorial
    owner.apply(conn, MENU)
    path = tutorial.save_menu(conn)
    try:
        with open(path, encoding="utf-8") as f:
            assert json.load(f)["shop_name"] == "지혜's 22"
        practice_conn = db.connect(str(tmp_path / "practice.db"))
        assert tutorial.load_menu(practice_conn, path)
        assert [p["name"] for p in m.list_products(practice_conn)][:2] == ["토스트", "핫도그"]
        practice_conn.close()
    finally:
        import os
        os.remove(path)
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    c2 = db.connect(str(tmp_path / "p2.db"))
    assert not tutorial.load_menu(c2, str(bad))          # no 지혜's 22 menu: no 체험판
    c2.close()


def test_command_line_has_the_menu_and_role():
    from app.ui import tutorial
    cmd = tutorial.command("door", "/tmp/x.json")
    assert cmd[-5:] == ["--tutorial", "--tutorial-role", "door", "--tutorial-menu", "/tmp/x.json"]
    import main
    a = main.parse_args(["--tutorial", "--tutorial-role", "kitchen", "--tutorial-menu", "m.json"])
    assert a.tutorial and a.tutorial_role == "kitchen" and a.tutorial_menu == "m.json"


def test_tutorial_without_menu_says_why_and_stops(data_dir, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from app.ui import dialogs, tutorial
    shown = []
    monkeypatch.setattr(dialogs, "info", lambda msg, parent=None: shown.append(msg))
    try:
        rc = tutorial.run("", "")
    except tk.TclError:
        pytest.skip("no display")
    assert rc == 1 and shown == [tutorial.NOT_HERE]
    paths.set_data_dir(str(data_dir))


# ------------------------------------------------------------ the screens
@pytest.fixture
def tut(data_dir, monkeypatch):
    from conftest import new_tk_root
    tk = pytest.importorskip("tkinter")
    from app.ui import dialogs, retro, tutorial
    root = new_tk_root()
    calls = {"info": [], "warn": [], "yesno": []}
    answers = {"yesno": True}
    monkeypatch.setattr(dialogs, "info", lambda msg, parent=None: calls["info"].append(msg))
    monkeypatch.setattr(dialogs, "toast", lambda msg, parent=None, ms=0: calls["info"].append(msg))
    monkeypatch.setattr(dialogs, "warn", lambda msg, parent=None: calls["warn"].append(msg))
    monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: calls["yesno"].append(msg) or answers["yesno"])
    monkeypatch.setattr(tutorial, "launch", lambda *a, **k: calls.setdefault("launch", []).append(a) or True)
    root.geometry("1024x768+0+0")
    retro.init(root)
    conn = db.connect(paths.db_path())
    owner.apply(conn, MENU)
    t = tutorial.Tutorial(root, conn, "menu.json")
    t.trainee = practice.PracticeTrainee("test", listen_port=0, send_port=47998, use_broadcast=False)
    t.watch = practice.AdminWatch(listen_port=0)
    t.start("")
    root.update()
    yield t, calls, answers
    t.stop()
    try:
        root.destroy()
    except tk.TclError:
        pass
    conn.close()


def _texts(w):
    out = []
    for c in w.winfo_children():
        try:
            out.append(str(c.cget("text")))
        except Exception:
            pass
        out += _texts(c)
    return out


def test_role_menu_and_serving(tut):
    from app.ui import tutorial
    t, calls, answers = tut
    assert tutorial.HELLO in _texts(t.root)
    assert set(t.role_buttons) == {"cashier", "kitchen", "door", "serving"}
    t.role_buttons["serving"].invoke()
    assert tutorial.SERVING in _texts(t.root) and t.screen == "serving"
    t.show_menu()
    assert t.screen == "menu"


def test_doorkeeper_practice_on_the_real_table_screen(tut):
    t, calls, answers = tut
    t.role_buttons["door"].invoke()
    t.root.update()
    assert t.screen == "door" and len(t.door.summary()["busy"]) == 4    # a few guests already eat
    sitting = t.door.summary()["busy"]
    t.door_cmd("leave", sitting[0])
    assert t.door.hand == [sitting[0]]
    assert any(f"{sitting[0]}번" in x and "주문서" in x for x in _texts(t.hand_f))
    # wrong: a table whose guest is still sitting
    tile = dict(t.manager.board.data[sitting[1]])
    t.manager.tap(tile)
    assert calls["warn"] and "아직 앉아" in calls["warn"][-1]
    assert t.door.tables[sitting[1]]["busy"] and t.door.bad == 1
    # right: the table on the slip
    t.root.update()
    t.manager.tap(dict(t.manager.board.data[sitting[0]]))
    assert not t.door.tables[sitting[0]]["busy"] and t.door.ok == 1 and t.door.hand == []
    assert "맞음 1 · 틀림 1" in _texts(t.root)
    t.door_cmd("seat_random")
    assert len(t.door.summary()["busy"]) == 4


def test_kitchen_practice_steps(tut):
    t, calls, answers = tut
    t.role_buttons["kitchen"].invoke()
    t.root.update()
    lk = t.manager.link
    assert not t.manager.board.winfo_ismapped()        # the kitchen does not look at tables
    pid = next(r[0] for r in lk.stock_menu() if r[1] == "토스트")
    lk.send_stock(pid, "out")                          # wrong first: should be 재고 부족
    assert t.k_step == 0 and "다시 해 봐요" in t.k_bubble.lbl.cget("text")
    for lv in ("low", "out", ""):
        lk.send_stock(pid, lv)
    assert t.k_step == 3 and "잘했어요" in t.k_bubble.lbl.cget("text")


def test_coach_commands_switch_screens(tut):
    t, calls, answers = tut
    t.do("seat", 6)                                    # from the menu: goes to the 문지기 practice
    assert t.screen == "door" and t.door.summary()["busy"] == [6]     # the coach decides every guest
    t.do("seat", 6)
    assert "벌써 손님" in t.trainee._state["note"]          # the coach sees why
    t.do("leave", 6)
    assert 6 in t.door.hand
    t.do("kitchen")
    assert t.screen == "kitchen"
    t.do("menu")
    assert t.screen == "menu"
    t.do("cashier")                                    # the sell screen needs a fresh window
    assert calls["launch"][-1][0] == "cashier" and t.handed_on
    t.screen = "cashier"                               # (as in that fresh window)
    t.do("seat", 4)                                    # comes along to the 문지기 window, not lost
    assert calls["launch"][-1] == ("door", t.root, "menu.json", "seat:4")


def test_parse_then():
    from app.ui.tutorial import parse_then
    assert parse_then("seat:4") == ("seat", 4)
    assert parse_then("leave_random:") == ("leave_random", None)
    assert parse_then("door:1") is None and parse_then("seat:x") is None and parse_then("") is None


def test_cashier_guide_follows_a_real_sale(data_dir, monkeypatch):
    from conftest import new_tk_root
    tk = pytest.importorskip("tkinter")
    from app.ui import dialogs, retro, tutorial
    root = new_tk_root()
    monkeypatch.setattr(dialogs, "toast", lambda msg, parent=None, ms=0: None)
    root.geometry("1024x768+0+0")
    retro.init(root)
    conn = db.connect(paths.db_path())
    owner.apply(conn, MENU)
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM products")}
    monkeypatch.setattr(dialogs, "choose_set_group", lambda *a, **k: ids["토스트 세트"])
    monkeypatch.setattr(dialogs, "choose_set_menu",
                        lambda parent, title, slots, below=None: tuple(
                            ids["식혜"] if len(opts) > 1 else opts[0][0] for _, opts in slots))
    t = tutorial.Tutorial(root, conn, "menu.json")
    t.trainee = practice.PracticeTrainee("test", listen_port=0, send_port=47998, use_broadcast=False)
    t.watch = practice.AdminWatch(listen_port=0)
    try:
        t.start("cashier")
        g = t.guide
        sell = t.app.tabs["sell"]

        def settle():
            end = time.time() + 1.5
            while time.time() < end:
                root.update()
                time.sleep(0.02)
        buttons = {b.cget("text").split("\n")[0]: b for _, _, b, _ in sell._shown}
        settle()
        assert g.step == 0 and "토스트" in g.bubble.lbl.cget("text")
        next(b for k, b in buttons.items() if "토스트" in k).invoke()
        settle()
        assert g.step == 1
        next(b for k, b in buttons.items() if "우유" in k).invoke()
        settle()
        assert g.step == 2
        next(b for k, b in buttons.items() if "세트" in k).invoke()
        settle()
        assert g.step == 3 and [ln.name for ln in sell.cart.lines][-1] == "토스트 세트"
        sell.next_step() if hasattr(sell, "next_step") else sell.enter_pay()
        settle()
        assert g.step == 4
        sell.add_received(10000)
        settle()
        assert g.step == 5 and "2,500원" in g.bubble.lbl.cget("text")
        sell.checkout()
        settle()
        assert g.step == 6 and "잘했어요" in g.bubble.lbl.cget("text")
        g.again()
        assert g.step == 0
    finally:
        t.stop()
        try:
            root.destroy()
        except tk.TclError:
            pass
        conn.close()


def test_closed_window_timer_never_calls_a_new_callback(data_dir):
    """A widget destroyed while its after() job waits: tkinter deletes the callback
    but Tcl kept the timer, and a new callback could get the same name (reused ids)
    and be called by it. retro cancels such timers on destroy."""
    from conftest import new_tk_root
    tk = pytest.importorskip("tkinter")
    from app.ui import retro
    retro.guard_timers()                       # (installed on import; calling again changes nothing)
    root = new_tk_root()
    errors, hits = [], []
    root.report_callback_exception = lambda *a: errors.append(a[1])
    try:
        for _ in range(60):
            t = tk.Toplevel(root)
            job = t.after(30, lambda: hits.append("old timer"))
            t.destroy()
            assert job not in root.tk.splitlist(root.tk.call("after", "info"))
            keep = []
            for _ in range(20):
                f = tk.Frame(root)
                f.bind("<Enter>", lambda e: hits.append("wrong"))
                keep.append(f)
            root.update()
            root.after(50)
            root.update()
            for f in keep:
                f.destroy()
        assert errors == [] and hits == []
    finally:
        root.destroy()


class FakeCoach:
    def __init__(self):
        self.sent = []
        self.stopped = False
        self.list = [{"key": "w1", "ip": "10.0.0.5", "name": "교실PC",
                      "state": {"screen": "door", "busy": [2, 3], "left": [3], "hand": [3], "ok": 1, "bad": 0}}]

    def trainees(self):
        return self.list

    def send(self, ip, op, no=None):
        self.sent.append((ip, op, no))

    def waiting(self, ip=None):
        return 0

    def stop(self):
        self.stopped = True


def test_coach_window_sends_what_the_buttons_say(data_dir):
    from conftest import new_tk_root
    pytest.importorskip("tkinter")
    from app.ui import retro
    from app.ui.coach_ui import CoachWindow
    root = new_tk_root()
    retro.init(root)
    try:
        fake = FakeCoach()
        w = CoachWindow(root, fake)
        root.update()
        text = w.state_lbl.cget("text")
        assert "문지기 연습" in text and "나간 손님(아직 안 비움): 3" in text and "손에 든 주문서: 3번" in text
        w.seat_btns[5].invoke()
        w.leave_btns[2].invoke()
        assert fake.sent == [("w1", "seat", 5), ("w1", "leave", 2)]
        assert "2번 손님이 주문서를 주고 나감" in w.msg.cget("text")
        assert w.seat_btns[2].cget("bg") == retro.BUSY_BG
        fake.list = []
        w.render()
        w.seat_btns[1].invoke()
        assert len(fake.sent) == 2 and "골라 주세요" in w.msg.cget("text")
        w.close()
        assert fake.stopped and CoachWindow.current is None
    finally:
        root.destroy()


def test_settings_buttons_only_open_with_jihye_data(data_dir, monkeypatch):
    from conftest import new_tk_root
    pytest.importorskip("tkinter")
    from app.ui import coach_ui, dialogs, retro, tutorial
    root = new_tk_root()
    shown, launched, coached = [], [], []
    monkeypatch.setattr(dialogs, "info", lambda msg, parent=None: shown.append(msg))
    monkeypatch.setattr(tutorial, "launch", lambda role="", parent=None, menu_path="": launched.append(menu_path) or True)
    monkeypatch.setattr(coach_ui.CoachWindow, "open", classmethod(lambda cls, parent: coached.append(1)))
    root.geometry("1024x768+0+0")
    retro.init(root)
    conn = db.connect(paths.db_path())
    m.set_password(conn, "pass1234")
    from app.ui.main_window import App
    app = App(root, conn)
    try:
        st = app.tabs["settings"]
        st.open_tutorial()
        st.open_coach()
        assert shown == [tutorial.NOT_HERE, tutorial.NOT_HERE] and not launched and not coached
        owner.apply(conn, MENU)
        st.open_tutorial()
        st.open_coach()
        assert len(launched) == 1 and coached == [1]
        import os
        with open(launched[0], encoding="utf-8") as f:
            assert json.load(f)["products"][0]["name"] == "토스트"
        os.remove(launched[0])
    finally:
        app.stop_timers()
        root.destroy()
        conn.close()


def test_message_over_a_closed_window_opens_over_the_main_window(data_dir):
    from conftest import new_tk_root
    tk = pytest.importorskip("tkinter")
    from app.ui import dialogs, retro
    root = new_tk_root()
    retro.init(root)
    try:
        gone = tk.Toplevel(root)
        gone.destroy()
        assert dialogs._parent(gone) is root
        root.after(300, lambda: [w.destroy() for w in root.winfo_children() if isinstance(w, tk.Toplevel)])
        dialogs.warn("받은 돈이 1,000원 모자라요.", gone)          # used to raise "bad window path name"
    finally:
        root.destroy()


def test_coach_switch_while_stock_window_is_open(tut, monkeypatch):
    """The trainee has [재고 알림] open and the coach switches to 문지기: no error after it closes."""
    t, calls, answers = tut
    from app.ui import stock_ui
    t.role_buttons["kitchen"].invoke()
    t.root.update()
    errors = []
    t.root.report_callback_exception = lambda *a: errors.append(a[1])

    def run(self, below=None):
        t.do("door")                     # the coach's command comes while the window is open
        self.destroy()
    monkeypatch.setattr(stock_ui.StockPicker, "run", run)
    kitchen = t.manager
    kitchen.open_stock()                 # used to fail: "invalid command name ...label"
    assert t.screen == "door" and kitchen.closed
    t.root.update()
    assert errors == []


# ------------------------------------------------- 수험용 lock (관리자 PC)
def _assign(admin="선생님 PC"):
    return {"m": practice.link.MAGIC, "t": "assign", "code": "1234", "devs": {}, "kiosk": False,
            "admin": admin}


def test_admin_watch_hears_only_another_admin_pc(monkeypatch):
    w = practice.AdminWatch(listen_port=0)
    monkeypatch.setattr(practice.link, "local_ipv4", lambda: ["192.168.0.10"])
    w._handle({"m": practice.link.MAGIC, "t": "state", "code": "", "s": {}}, "192.168.0.50")
    w._handle(_assign(), "127.0.0.1")              # this PC itself
    w._handle(_assign(), "192.168.0.10")
    w._handle(dict(_assign(), devs="x"), "192.168.0.50")
    assert w.seen() is None
    w._handle(_assign(), "192.168.0.50")
    assert w.seen() == "선생님 PC"
    w._handle(_assign("다른 PC"), "192.168.0.51")   # the first one is kept
    assert w.seen() == "선생님 PC"


def test_admin_watch_over_the_network():
    import socket
    w = practice.AdminWatch(listen_port=0, ignore_own=False)
    assert w.start()
    try:
        port = w._sock.getsockname()[1]
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.sendto(practice.link.encode("assign", "1234", devs={"a" * 12: "pos"}, kiosk=False, admin="관리자"),
                 ("127.0.0.1", port))
        s.close()
        for _ in range(40):
            if w.seen() is not None:
                break
            time.sleep(0.05)
        assert w.seen() == "관리자"
    finally:
        w.stop()


def test_admin_hash_is_read_from_the_real_file(tmp_path):
    from app.ui import tutorial
    assert tutorial.admin_hash(str(tmp_path)) == ""
    c = db.connect(str(tmp_path / "sales.db"))
    m.set_password(c, "4321")
    c.close()
    h = tutorial.admin_hash(str(tmp_path))
    assert h.startswith("pbkdf2_sha256$") and m.verify_password_hash("4321", h)


def test_exam_lock_opens_only_with_the_admin_password(data_dir, monkeypatch):
    from conftest import new_tk_root
    pytest.importorskip("tkinter")
    from app.ui import exam_lock, retro
    root = new_tk_root()
    retro.init(root)
    opened = []
    try:
        lock = exam_lock.ExamLock(root, m.hash_password("4321"), on_open=lambda: opened.append(1))
        root.update()
        texts = _texts(lock.win)
        for line in exam_lock.LINES:
            assert "* " + line in texts
        assert lock.win.cget("bg") == "#FFFFFF"
        assert "all" not in lock.entry.bindtags()          # no 체험판 shortcut fires while typing
        lock.win.protocol("WM_DELETE_WINDOW")                # the X does nothing
        lock.show_form()
        lock.pw.set("1111")
        assert not lock.check() and lock.msg.cget("text") == exam_lock.WRONG
        for _ in range(exam_lock.MAX_TRIES - 1):
            lock.pw.set("1111")
            lock.check()
        assert "30초" in lock.msg.cget("text")
        lock.pw.set("4321")
        assert not lock.check()                             # still waiting
        lock.wait_until = 0
        lock.pw.set("4321")
        assert lock.check() and opened == [1] and not lock.win.winfo_exists()
        # no password on this PC: [확인] opens it
        lock2 = exam_lock.ExamLock(root, "", on_open=lambda: opened.append(2))
        lock2.show_form()
        assert lock2.msg.cget("text") == exam_lock.NO_PW
        assert lock2.check() and opened == [1, 2]
    finally:
        root.destroy()


def test_tutorial_locks_when_the_admin_pc_is_heard(tut):
    from app.ui import tutorial
    t, calls, answers = tut
    t.pw_hash = m.hash_password("4321")
    try:
        t._poll()
        assert t.lock is None
        t.watch._admin = "선생님 PC"
        t._poll()
        assert t.lock is not None and t.lock.win.winfo_exists()
        lock = t.lock
        t._poll()
        assert t.lock is lock                              # only one lock screen
        lock.show_form()
        lock.pw.set("4321")
        assert lock.check()
        assert t.lock is None and tutorial.UNLOCKED
        assert "--tutorial-unlocked" in tutorial.command("cashier", "/tmp/x.json")
        t._poll()
        assert t.lock is None                              # stays open in this 체험판
    finally:
        tutorial.UNLOCKED = False
    assert "--tutorial-unlocked" not in tutorial.command("cashier", "/tmp/x.json")


def test_command_line_keeps_the_real_data_folder(data_dir):
    from app.ui import tutorial
    import main
    cmd = tutorial.command("", "/tmp/x.json")
    i = cmd.index("--data-dir")
    assert cmd[i + 1] == str(data_dir) and cmd.index("--tutorial") > i
    a = main.parse_args(cmd[cmd.index("--data-dir"):] + ["--tutorial-unlocked"])
    assert a.tutorial and a.tutorial_unlocked and a.data_dir == str(data_dir)
