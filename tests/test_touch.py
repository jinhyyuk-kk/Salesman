"""Touch keys for passwords, and the "화면 비율을 조정하고 있습니다..." step of the 2nd screen."""
import time

import pytest

from app import db, devices, models as m, paths, tables

pytest.importorskip("tkinter")


def _pump(root, cond=lambda: False, secs=6):
    end = time.time() + secs
    while time.time() < end:
        root.update()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture
def root(data_dir):
    from conftest import new_tk_root
    from app.ui import retro
    r = new_tk_root()
    retro.init(r)
    yield r
    try:
        r.destroy()
    except Exception:
        pass


def test_pad_types_deletes_and_switches_pages(root):
    import tkinter as tk
    from app.ui.touchpad import TouchPad
    var = tk.StringVar()
    e = tk.Entry(root, textvariable=var, show="*")
    e.pack()
    entered = []
    pad = TouchPad(root, on_enter=lambda: entered.append(var.get()))
    pad.pack()
    pad.attach(e)
    for ch in "1204":
        pad.keys[ch].invoke()
    assert var.get() == "1204"
    pad.backspace()
    assert var.get() == "120"
    e.icursor(1)                       # typing goes where the cursor is
    pad.keys["9"].invoke()
    assert var.get() == "1920"
    pad.toggle_page()
    assert "a" in pad.keys and "1" not in pad.keys
    pad.keys["a"].invoke()
    pad.toggle_upper()
    pad.keys["B"].invoke()
    assert var.get() == "19aB20"
    pad.clear()
    assert var.get() == ""
    pad.toggle_page()
    pad.keys["7"].invoke()
    pad.enter()
    assert entered == ["7"]
    assert str(pad.keys["7"].cget("takefocus")) == "0"


def test_pad_follows_the_focused_entry(root):
    import tkinter as tk
    from app.ui.touchpad import TouchPad
    a, b = tk.StringVar(), tk.StringVar()
    ea, eb = tk.Entry(root, textvariable=a), tk.Entry(root, textvariable=b)
    ea.pack()
    eb.pack()
    pad = TouchPad(root)
    pad.pack()
    pad.attach(ea)
    pad.attach(eb)
    pad.type("1")
    eb.focus_force()
    _pump(root, lambda: pad.target is eb, secs=2)
    pad.type("2")
    assert (a.get(), b.get()) == ("1", "2")


def test_login_with_touch_keys(root):
    from app.ui.login import LoginFrame
    conn = db.connect(paths.db_path())
    m.set_password(conn, "4321")
    ok = []
    lf = LoginFrame(root, conn, lambda: ok.append(1))
    for ch in "4320":
        lf.pad.keys[ch].invoke()
    lf.pad.enter()
    assert lf.msg.cget("text") == "비밀번호가 맞지 않아요." and not ok and lf.pw.get() == ""
    for ch in "4321":
        lf.pad.keys[ch].invoke()
    lf.pad.enter()
    assert ok == [1]
    conn.close()


def test_first_run_touch_keys_type_into_the_password(root):
    from app.ui.login import LoginFrame
    conn = db.connect(paths.db_path())
    lf = LoginFrame(root, conn, lambda: None)
    _pump(root, secs=0.3)
    lf.pad.type("5")
    assert lf.pw.get() == "5" and lf.shop.get() != "5"     # the focus starts in the password
    conn.close()


def test_password_prompt_has_touch_keys(root):
    from app.ui import dialogs
    from app.ui.touchpad import TouchPad
    seen = {}

    def press():
        tops = [w for w in root.winfo_children() if w.winfo_class() == "Toplevel"]
        pads = [c for c in tops[0].winfo_children() if isinstance(c, TouchPad)]
        seen["pads"] = len(pads)
        for ch in "1234":
            pads[0].keys[ch].invoke()
        pads[0].enter()
    root.after(300, press)
    assert dialogs.ask_text(root, "비밀번호를 넣어 주세요.", show="*") == "1234"
    assert seen["pads"] == 1

    def no_pad():
        tops = [w for w in root.winfo_children() if w.winfo_class() == "Toplevel"]
        seen["plain"] = len([c for c in tops[0].winfo_children() if isinstance(c, TouchPad)])
        tops[0].cancel()
    root.after(300, no_pad)
    assert dialogs.ask_text(root, "이름") is None
    assert seen["plain"] == 0                         # normal text boxes: no number keys


def test_ratio_adjust_shows_message_then_done(root):
    import tkinter as tk
    from app.ui import second_screen as ss
    root.geometry("640x480")
    f = tk.Frame(root)
    f.pack(fill="both", expand=True)
    got = []
    adj = ss.RatioAdjust(f, on_done=lambda w, h: got.append((w, h)))
    _pump(root, secs=0.2)
    assert adj.label.cget("text") == ss.ADJUST_TEXT and not adj.done
    texts = set()
    assert _pump(root, lambda: adj.done or texts.add(adj.label.cget("text")),
                 secs=(ss.ADJUST_MAX_MS + ss.DONE_MS) / 1000 + 2)
    assert ss.DONE_TEXT in texts
    assert got and got[0][0] > 100 and got[0][1] > 100
    assert not adj.cover.winfo_exists()


def test_board_data_has_busy_level_for_the_second_screen(conn, shop):
    assert devices.board_data(conn)["cong"] is None          # tables off
    tables.set_on(conn, True)
    m.save_slip(conn, [(shop["콜라"], 1)], "현금", table_no=tables.next_free(conn))
    c = devices.board_data(conn)["cong"]
    assert c["busy"] == 1 and c["count"] == 8 and c["level"] in ("여유", "보통", "혼잡", "꽉 참")
    assert "second" in devices.ROLES and devices.role_name("second") == "두 번째 화면"
    devices.save_devices(conn, [{"id": "a" * 12, "name": "모니터 노트북", "role": "second"}])
    assert devices.assignments(conn) == {"a" * 12: "second"}
