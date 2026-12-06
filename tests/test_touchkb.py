"""On-screen keyboard: 두벌식 Hangul composing and typing into a text box."""
import tkinter as tk

import pytest

from app import paths
from app.ui import touchkb
from app.ui.touchkb import Hangul, compose


@pytest.mark.parametrize("keys, text", [
    ("ㅎㅏㄴㄱㅡㄹ", "한글"),
    ("ㄷㅏㄹㄱ", "닭"),                    # compound final
    ("ㄷㅏㄹㄱㅇㅣ", "닭이"),
    ("ㄷㅏㄹㄱㅣ", "달기"),                # ㄺ splits: ㄹ stays, ㄱ moves on
    ("ㄱㅗㅏㅇ", "광"),                    # compound vowel
    ("ㅇㅜㅣ", "위"),
    ("ㄲㅗㅊ", "꽃"),
    ("ㅃㅏㅇ", "빵"),
    ("ㅇㅔㄱㅡㅁㅏㅇㅛ", "에그마요"),
    ("ㅋㅜㄹㅍㅣㅅㅡ", "쿨피스"),
    ("ㅏ", "ㅏ"),
    ("ㄱㄴ", "ㄱㄴ"),
    ("ㅂㅏㄸ", "바ㄸ"),                    # ㄸ can never be a final
    ("ㅁㅏㅇ ㄱㅗ", "망 고"),
    ("ㅈㅣㅎㅖ's 22", "지혜's 22"),
])
def test_compose(keys, text):
    assert compose(keys) == text


def test_back_takes_back_one_jamo():
    h = Hangul()
    for k in "ㄷㅏㄹㄱ":
        h.feed(k)
    assert h.now() == "닭"
    assert h.back() == "달"
    assert h.back() == "다"
    assert h.back() == "ㄷ"
    assert h.back() == ""
    assert not h.active()


@pytest.fixture
def root(tmp_path):
    paths.set_data_dir(str(tmp_path))
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    from app.ui import retro
    retro.init(r)
    yield r
    r.destroy()


def press(kb, keys):
    for k in keys:
        if k == "<":
            kb.backspace()
        else:
            kb.type(k)


def test_types_hangul_into_entry(root):
    e = tk.Entry(root)
    e.pack()
    root.update()
    kb = touchkb.show(e)
    assert kb is not None and kb.target is e
    press(kb, "ㅇㅔㄱㅡㅁㅏㅇㅛ ㅅㅔㅌㅡ")
    assert e.get() == "에그마요 세트"
    press(kb, "<<")                       # 트 -> ㅌ -> (gone)
    assert e.get() == "에그마요 세"
    press(kb, "<")                        # ordinary backspace now
    assert e.get() == "에그마요 "
    press(kb, "123")
    assert e.get() == "에그마요 123"


def test_cursor_moved_starts_new_syllable(root):
    e = tk.Entry(root)
    e.pack()
    kb = touchkb.show(e)
    press(kb, "ㄱㅏ")
    e.icursor(0)                          # finger moved the cursor
    press(kb, "ㄴ")
    assert e.get() == "ㄴ가"


def test_enter_presses_return_and_hides(root):
    e = tk.Entry(root)
    e.pack()
    got = []
    e.bind("<Return>", lambda ev: got.append(e.get()))
    kb = touchkb.show(e)
    press(kb, "ㅇㅏ")
    kb.enter()
    root.update()
    assert got == ["아"]
    assert not kb.winfo_viewable()


def test_enter_without_focus_runs_bindings(root):
    """Windows drops key events when the program has no focus; Enter must still work."""
    top = tk.Toplevel(root)
    e = tk.Entry(top)
    e.pack()
    e.insert(0, "아")
    got = []
    e.bind("<Return>", lambda ev: got.append(("box", e.get(), ev.keysym, ev.widget is e)))
    top.bind("<Return>", lambda ev: got.append(("window", ev.keysym)))
    touchkb._run_return_bindings(e)
    assert got == [("box", "아", "Return", True), ("window", "Return")]
    assert e.get() == "아"                # the Entry class binding inserts nothing
    top.destroy()


def test_enter_without_focus_break_stops(root):
    e = tk.Entry(root)
    e.pack()
    got = []
    e.bind("<Return>", lambda ev: (got.append("box"), "break")[1])
    root.bind("<Return>", lambda ev: got.append("window"))
    try:
        touchkb._run_return_bindings(e)
    finally:
        root.unbind("<Return>")
    assert got == ["box"]


def test_number_box_and_skip(root):
    from app.ui import retro
    price = retro.entry(root, justify="right", font="num")
    price.pack()
    kb = touchkb.show(price)
    assert kb.page == "123" and "5" in kb.keys
    own = retro.entry(root)
    touchkb.skip(own)
    assert touchkb.show(own) is None


def test_tap_opens_keyboard_and_setting_off(root):
    e = tk.Entry(root)
    e.pack()
    root.update()
    e.event_generate("<ButtonRelease-1>", x=2, y=2)
    root.update()
    kb = getattr(root, "_touch_keyboard", None)
    assert kb is not None and kb.target is e and kb.winfo_viewable()
    touchkb.set_enabled(False)
    assert not touchkb.enabled() and not kb.winfo_viewable()
    assert touchkb.show(e) is None
    touchkb.set_enabled(True)
    assert touchkb.enabled()


def test_keyboard_works_inside_modal(root):
    """A modal window grabs the pointer; the keyboard is its child, so taps still reach it."""
    from app.ui import dialogs
    seen = {}

    def later():
        d = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
        kb = d._touch_keyboard
        seen["shown"] = kb.winfo_viewable()
        press(kb, "ㄱㅣㅁㅂㅏㅂ")
        kb.enter()
    root.after(600, later)
    got = dialogs.ask_text(root, "새 분류 이름")
    assert seen["shown"] and got == "김밥"


def _click(root, e, moves=()):
    """Point at ``e`` (after the pointer moved through ``moves``) and click it."""
    for x, y in moves:
        e.event_generate("<Motion>", x=x, y=y)
    e.event_generate("<ButtonPress-1>", x=4, y=4)
    e.event_generate("<ButtonRelease-1>", x=4, y=4)
    root.update()


def test_mouse_click_keeps_the_real_keyboard(root):
    """A mouse moves the pointer to the box before it clicks: no keyboard pops up.
    A finger tap (no moves first) still opens it."""
    e = tk.Entry(root)
    e.pack(padx=40, pady=40)
    root.update()
    _click(root, e, moves=[(30, 2), (20, 3), (10, 4)])
    assert touchkb.using_mouse()
    kb = getattr(root, "_touch_keyboard", None)
    assert kb is None or not kb.winfo_viewable()
    _click(root, e)                                     # tap
    assert not touchkb.using_mouse()
    kb = root._touch_keyboard
    assert kb.target is e and kb.winfo_viewable()


def test_real_keyboard_typing_hides_the_screen_keyboard(root):
    e = tk.Entry(root)
    e.pack()
    root.update()
    _click(root, e)
    kb = root._touch_keyboard
    assert kb.winfo_viewable()
    e.focus_force()
    root.update()
    e.event_generate("<KeyPress>", keysym="a")
    root.update()
    assert e.get() == "a" and not kb.winfo_viewable()
    e.event_generate("<KeyPress>", keysym="Shift_L")    # a key that types nothing: nothing changes
    root.update()
    assert e.get() == "a"


class _FakeUser32:
    def __init__(self, digitizer, touches):
        self.values = {touchkb.SM_DIGITIZER: digitizer, touchkb.SM_MAXIMUMTOUCHES: touches}

    def GetSystemMetrics(self, n):
        return self.values.get(n, 0)


@pytest.mark.parametrize("digitizer, touches, found", [
    (0x01 | 0x80, 10, True),          # built-in touch screen, ready
    (0x02 | 0x80, 0, True),           # touch monitor plugged in
    (0x04 | 0x80, 0, False),          # only a pen
    (0x01, 0, False),                 # touch screen not ready
    (0, 0, False),                    # no touch at all
    (0, 5, True),                     # Windows says it takes 5 touches
])
def test_touch_screen_check(monkeypatch, digitizer, touches, found):
    import ctypes
    import types
    monkeypatch.setattr(touchkb.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(user32=_FakeUser32(digitizer, touches)),
                        raising=False)
    touchkb._detected = "unknown"
    assert touchkb.has_touch_screen() is found


def test_not_windows_cannot_tell(monkeypatch):
    monkeypatch.setattr(touchkb.sys, "platform", "linux")
    touchkb._detected = "unknown"
    assert touchkb.has_touch_screen() is None


def test_keyboard_follows_the_screen_until_picked(root):
    """Automatic: on with a touch screen, off without one. A pick in 설정 wins;
    set_enabled(None) goes back to automatic."""
    touchkb.set_enabled(None)
    touchkb._detected = False
    assert touchkb.choice() is None and not touchkb.enabled()
    e = tk.Entry(root)
    e.pack()
    root.update()
    assert touchkb.show(e) is None                      # no touch screen: no pop-up
    touchkb._detected = True
    assert touchkb.enabled() and touchkb.show(e) is not None
    touchkb.set_enabled(False)                          # picked by hand
    assert touchkb.choice() is False and not touchkb.enabled()
    touchkb._detected = None                            # cannot tell: on
    touchkb.set_enabled(None)
    assert touchkb.enabled()
