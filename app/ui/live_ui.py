"""[설정] → [실시간 화면 보내기]: ask the 6-digit code from the site, then send the window.

The sender lives on app.live (one at a time). A 1-second main-thread tick hands it the
window box and shows "● 화면 보내는 중" in the status bar until it ends.
"""
from __future__ import annotations

import sys
import tkinter as tk

from .. import live, models
from . import dialogs

SITE_KEY = "live_site"


def _scale() -> float:
    """Windows display zoom (125% → 1.25) when Tk gets zoomed (logical) coordinates,
    because the screen grab works in real pixels."""
    if sys.platform != "win32":
        return 1.0
    try:
        import ctypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hdc = user32.GetDC(0)
        try:
            real = gdi32.GetDeviceCaps(hdc, 118)     # DESKTOPHORZRES
            seen = gdi32.GetDeviceCaps(hdc, 8)       # HORZRES
        finally:
            user32.ReleaseDC(0, hdc)
        return real / seen if real > 0 and seen > 0 else 1.0
    except Exception:
        return 1.0


def window_box(root, scale: float = 1.0):
    x, y = root.winfo_rootx(), root.winfo_rooty()
    w, h = root.winfo_width(), root.winfo_height()
    return tuple(round(v * scale) for v in (x, y, x + w, y + h))


def site(conn) -> str:
    """The saved site address ("" when none was put in yet)."""
    raw = models.get_setting(conn, SITE_KEY, "") or ""
    return live.clean_site(raw) if raw.strip() else ""


def ask_site(parent, conn) -> str:
    """Ask for the site address and save it. "" when canceled."""
    text = dialogs.ask_text(parent, "사이트 주소를 넣어 주세요.\n(예: get-to-salesman.내이름.workers.dev)",
                            title="사이트 주소", initial=site(conn), width=34)
    if not text or not text.strip():
        return ""
    addr = live.clean_site(text)
    models.set_setting(conn, SITE_KEY, addr)
    return addr


def start(app) -> bool:
    """Ask for the code and start sending. False when canceled or already sending."""
    cur = getattr(app, "live", None)
    if cur is not None and cur.running:
        if dialogs.yesno("지금 화면을 보내고 있어요. 그만 보낼까요?", app.root):
            stop(app)
        return False
    addr = site(app.conn) or ask_site(app.root, app.conn)
    if not addr:
        return False
    text = dialogs.ask_text(app.root, "사이트 [실시간 화면]에 나온 숫자 6개를 넣어 주세요.",
                            title="실시간 화면 보내기", width=10, touch=True)
    if text is None:
        return False
    code = live.clean_code(text)
    if not live.CODE_RE.match(code):
        dialogs.info("숫자 6개를 넣어 주세요. (예: 123456)", app.root)
        return False
    app.live = live.LiveSender(addr, code).start()
    app.live_scale = _scale()
    _tick(app)
    return True


def stop(app) -> None:
    s = getattr(app, "live", None)
    if s is not None:
        s.stop()


def _tick(app) -> None:
    s = getattr(app, "live", None)
    if s is None:
        return
    try:
        if not app.root.winfo_exists():
            s.stop()
            return
        if s.running:
            s.set_box(window_box(app.root, getattr(app, "live_scale", 1.0)))
            text = "● " + s.message + (" (보는 중)" if s.watching else "")
            if text != getattr(app, "_live_text", ""):      # only when it changes
                app._live_text = text
                app._live_token = app.set_status(text)
            app.root.after(1000, lambda: _tick(app))
        else:
            app.live = None
            app._live_text = ""
            app.clear_status(getattr(app, "_live_token", None))
            app.flash_status(s.message, 5000)
    except tk.TclError:
        s.stop()
