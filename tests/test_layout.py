"""Screens must not cut words off: every label, button and check box in the
settings tab gets all the room it asks for, at 1024x768 and at 800x600.
The screen keyboard never covers the F-key bar."""
import time
import tkinter as tk

import pytest

from app import models as m


def _pump(root, secs=0.4):
    end = time.time() + secs
    while time.time() < end:
        root.update()
        time.sleep(0.02)


def _app(conn, size):
    from conftest import new_tk_root
    from app.ui import retro
    from app.ui.main_window import App
    m.set_setting(conn, "shop_name", "2026 겨울 학교 장터")
    m.set_password(conn, "demo1234")
    root = new_tk_root()
    retro.init(root)
    app = App(root, conn)
    root.state("normal")
    root.minsize(1, 1)
    root.geometry(size)
    return root, app


def _leaves(w):
    for c in w.winfo_children():
        if isinstance(c, (tk.Label, tk.Button, tk.Checkbutton, tk.Entry)):
            yield c
        yield from _leaves(c)


@pytest.mark.parametrize("size,two", [("1024x768", True), ("800x600", False)])
def test_settings_nothing_cut_off(conn, size, two):
    root, app = _app(conn, size)
    try:
        app.show_tab("settings")
        _pump(root)
        st = app.tabs["settings"]
        assert st.two_cols is two                           # narrow screen: one column
        canvas_right = st.canvas.winfo_rootx() + st.canvas.winfo_width()
        cut = []
        for w in _leaves(st.body):
            if not w.winfo_ismapped():
                continue
            right = w.winfo_rootx() + w.winfo_width()
            if w.winfo_width() + 2 < w.winfo_reqwidth() or right > canvas_right + 1:
                cut.append((w.winfo_class(), str(w.cget("text"))[:20], w.winfo_reqwidth(), w.winfo_width()))
        assert cut == []
        app.teardown()
    finally:
        root.destroy()


def test_settings_fits_1024x768_without_scrolling(conn):
    root, app = _app(conn, "1024x768")
    try:
        app.show_tab("settings")
        _pump(root)
        st = app.tabs["settings"]
        assert st.body.winfo_reqheight() <= st.canvas.winfo_height()
        assert not st.vbar.winfo_ismapped()
        app.teardown()
    finally:
        root.destroy()


def _tall(st, compact):
    """How tall the page is with (or without) the help lines, from the boxes' measured sizes."""
    now = [b.winfo_reqheight() for b in st._boxes]
    back = st._hint_room()
    extra = [back.get(b, 0) for b in st._boxes]
    if compact and not st.compact:
        now = [h - e for h, e in zip(now, extra)]
    elif st.compact and not compact:
        now = [h + e for h, e in zip(now, extra)]
    gap = st.BOX_GAP_COMPACT if compact else st.BOX_GAP
    return st._split([h + 2 * gap for h in now])[1] + 12


def test_settings_short_screen_hides_help_lines(conn):
    """Fonts differ between computers (Windows CI: 682px where Linux had 578px).
    The page measures itself: on a screen too short for everything it hides the
    help lines and uses smaller gaps instead of needing a scroll bar.
    The window is made just short enough for that, on any computer."""
    root, app = _app(conn, "1024x768")
    try:
        app.show_tab("settings")
        _pump(root, 0.6)
        st = app.tabs["settings"]
        full, small = _tall(st, False), _tall(st, True)
        assert small < full
        cut = st.canvas.winfo_height() - (small + 4)    # canvas: room for the short page only
        root.geometry(f"1024x{root.winfo_height() - cut}")
        _pump(root, 0.6)
        assert st.canvas.winfo_height() < full
        assert st.compact
        assert st.body.winfo_reqheight() <= st.canvas.winfo_height()
        assert not st.vbar.winfo_ismapped()
        root.geometry("1024x1000")                      # tall again: help lines come back
        _pump(root, 0.6)
        if st.canvas.winfo_height() >= full:
            assert not st.compact
        app.teardown()
    finally:
        root.destroy()


def test_settings_help_lines_come_back_in_place(conn):
    root, app = _app(conn, "1024x768")
    try:
        app.show_tab("settings")
        _pump(root)
        st = app.tabs["settings"]
        start = st.compact                              # (on Windows the fonts already need it)
        st._set_compact(False)
        before = {str(b): [str(w) for w in b.pack_slaves()] for b in st._boxes}
        st._set_compact(True)
        assert all(not h[0].winfo_manager() for h in st._hints)
        st._set_compact(False)
        assert {str(b): [str(w) for w in b.pack_slaves()] for b in st._boxes} == before
        st._set_compact(start)
        app.teardown()
    finally:
        root.destroy()


def test_keyboard_stays_above_the_fkeys(conn):
    from app.ui import touchkb
    root, app = _app(conn, "1024x768")
    try:
        app.show_tab("products")
        _pump(root)
        e = next(w for w in _leaves(app.tabs["products"].frame)
                 if isinstance(w, tk.Entry) and w.winfo_ismapped())
        kb = touchkb.show(e)
        _pump(root)
        assert kb is not None and kb.winfo_viewable()
        bottom = kb.winfo_rooty() + kb.winfo_height()
        assert bottom <= app.fbar.winfo_rooty()             # the F-keys can still be pressed
        e_bottom = e.winfo_rooty() + e.winfo_height()
        assert not (kb.winfo_rooty() < e_bottom and e.winfo_rooty() < bottom)   # nor over the box
        kb.hide()
        app.teardown()
    finally:
        root.destroy()


def test_zero_price_ticket_asks_before_selling(conn, monkeypatch):
    from app import counting, plugins
    from app.ui import counting_ui, dialogs
    plugins.unlock_all_for_demo(True, custom={"counting"})
    try:
        counting.ensure_ticket_product(conn, 0)
        root, app = _app(conn, "1024x768")
        try:
            asked = []
            monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: asked.append(msg) and False)
            monkeypatch.setattr(counting_ui, "ask_names", lambda parent, units: ["가"] * len(units))
            app.show_tab("sell")
            _pump(root)
            sell = app.tabs["sell"]
            sell.add(sell.buttons[0][0])
            sell.pay.set("카드")
            sell.checkout()
            assert "0원" in asked[0]
            assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 0   # not sold
            assert not sell.cart.is_empty()
            sell.cart.clear()
            app.teardown()
        finally:
            root.destroy()
    finally:
        plugins.unlock_all_for_demo(True)


def test_settings_touch_keyboard_auto_and_back(conn):
    from app.ui import touchkb
    root, app = _app(conn, "1024x768")
    try:
        touchkb.set_enabled(None)
        app.show_tab("settings")
        _pump(root)
        st = app.tabs["settings"]
        st.show_touch()
        assert st.touch_chk.cget("text") == "터치 자판 (자동)" and not st.touch_auto_btn.winfo_ismapped()
        st.touch_on.set(0)
        st.toggle_touch()                                # picked by hand: off
        _pump(root)
        assert touchkb.choice() is False and st.touch_chk.cget("text") == "터치 자판"
        assert st.touch_auto_btn.winfo_ismapped()
        canvas_right = st.canvas.winfo_rootx() + st.canvas.winfo_width()
        assert st.touch_auto_btn.winfo_rootx() + st.touch_auto_btn.winfo_width() <= canvas_right
        st.toggle_touch(auto=True)                       # [자동]
        _pump(root)
        assert touchkb.choice() is None and st.touch_on.get() == 1 and not st.touch_auto_btn.winfo_ismapped()
        app.teardown()
    finally:
        touchkb.set_enabled(None)
        root.destroy()
