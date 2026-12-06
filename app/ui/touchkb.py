"""On-screen keyboard (한글 / ABC / 123) for a touch screen with no keyboard.

Tap any text box → the keyboard comes up at the bottom (or top) of the screen
and types into that box. 확인 = the Enter key of that box, 닫기 hides it.
A real keyboard keeps working as before.

- install(root): once at start; every tk.Entry then shows the keyboard on a tap.
- Boxes that already have keys next to them (TouchPad, the pay keypad) are
  skipped: mark them with skip(entry). Number-only boxes: numbers(entry) opens
  the 123 page first.
- The keyboard is a child window of the box's own window, so a modal window's
  grab still lets it work. Keys never take the focus.
- On/off: automatic (on when Windows says a touch screen is there), or picked
  by hand in settings "터치 자판" (saved in data/touch.json).
- Mouse or finger? A mouse moves the pointer to the box before it clicks; a
  finger tap does not (Windows moves the pointer once, right onto the tap). A
  click after the pointer moved is a mouse click: no keyboard pops up, the real
  keyboard is used. Typing on the real keyboard also hides a keyboard that is up.

Hangul is composed with the usual 두벌식 rules (class Hangul, no tkinter)."""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
import tkinter as tk

from . import retro

log = logging.getLogger("salesslip")

# ------------------------------------------------------------- Enter key
# Values Tk puts in for a real Enter key press (anything else: "??", as Tk does).
_RETURN_FIELDS = {"%": "%", "#": "0", "K": "Return", "A": "\\r", "N": "65293", "T": "2", "E": "1",
                  "k": "13", "s": "0", "t": "0", "x": "0", "y": "0", "X": "0", "Y": "0"}


def press_return(e: tk.Entry) -> None:
    """Act as if Enter was pressed in ``e``.

    Tk sends a key event only to the box that has the focus, and drops it when
    this program has no focus at all (tkEvent.c / TkFocusKeyEvent). Windows can
    refuse focus_force while another program is in front, so in that case the
    box's Enter bindings are run here directly, in the same order Tk would."""
    try:
        e.focus_force()
        e.update_idletasks()
        if str(e.tk.call("focus")) == str(e):
            e.event_generate("<Return>")
            return
    except tk.TclError:
        return
    _run_return_bindings(e)


def _run_return_bindings(e: tk.Entry) -> None:
    fields = dict(_RETURN_FIELDS, W=str(e))
    for tag in e.bindtags():
        try:
            script = str(e.tk.call("bind", tag, "<Key-Return>")) or \
                str(e.tk.call("bind", tag, "<KeyPress>"))
            if not script:
                continue
            script = re.sub(r"%(.)", lambda m: fields.get(m.group(1), "??"), script)
            code = int(e.tk.call("catch", script))
        except (tk.TclError, ValueError):
            log.exception("touch keyboard: Enter binding failed")
            return
        if code == 3:                         # "break": stop like Tk does
            return
        if code == 1:
            log.error("touch keyboard: Enter binding error on %s", tag)


# ------------------------------------------------------------------ Hangul
CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ",
        "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
VOWEL_PAIRS = {("ㅗ", "ㅏ"): "ㅘ", ("ㅗ", "ㅐ"): "ㅙ", ("ㅗ", "ㅣ"): "ㅚ", ("ㅜ", "ㅓ"): "ㅝ",
               ("ㅜ", "ㅔ"): "ㅞ", ("ㅜ", "ㅣ"): "ㅟ", ("ㅡ", "ㅣ"): "ㅢ"}
FINAL_PAIRS = {("ㄱ", "ㅅ"): "ㄳ", ("ㄴ", "ㅈ"): "ㄵ", ("ㄴ", "ㅎ"): "ㄶ", ("ㄹ", "ㄱ"): "ㄺ",
               ("ㄹ", "ㅁ"): "ㄻ", ("ㄹ", "ㅂ"): "ㄼ", ("ㄹ", "ㅅ"): "ㄽ", ("ㄹ", "ㅌ"): "ㄾ",
               ("ㄹ", "ㅍ"): "ㄿ", ("ㄹ", "ㅎ"): "ㅀ", ("ㅂ", "ㅅ"): "ㅄ"}
FINAL_SPLIT = {v: k for k, v in FINAL_PAIRS.items()}


def is_jamo(ch: str) -> bool:
    return len(ch) == 1 and (ch in CHO or ch in JUNG)


def syllable(cho: str, jung: str, jong: str = "") -> str:
    """The character for the parts ('' parts allowed: a lone ㄱ or ㅏ)."""
    if cho and jung:
        return chr(0xAC00 + (CHO.index(cho) * 21 + JUNG.index(jung)) * 28 + JONG.index(jong))
    return cho or jung


class Hangul:
    """두벌식 composer. feed(jamo) -> (done, now): ``done`` is text that is
    finished, ``now`` the syllable still being made (shown at the cursor)."""

    def __init__(self):
        self.cho = self.jung = self.jong = ""
        self.history: list[tuple[str, str, str]] = []

    def now(self) -> str:
        return syllable(self.cho, self.jung, self.jong)

    def active(self) -> bool:
        return bool(self.cho or self.jung)

    def reset(self) -> str:
        """Finish the syllable; returns it."""
        s = self.now()
        self.cho = self.jung = self.jong = ""
        self.history = []
        return s

    def _start(self, cho="", jung="") -> None:
        self.cho, self.jung, self.jong = cho, jung, ""
        self.history = []

    def feed(self, ch: str) -> tuple[str, str]:
        state = (self.cho, self.jung, self.jong)
        done = ""
        if ch in JUNG:
            if self.jong:                                  # 각 + ㅏ -> 가 + 가 (the final moves on)
                first, moved = FINAL_SPLIT.get(self.jong, ("", self.jong))
                self.jong = first
                done = self.now()
                self._start(moved, ch)
                self.history = [("", "", ""), (moved, "", "")]     # 트 -> ㅌ -> (nothing)
            elif self.jung and (self.jung, ch) in VOWEL_PAIRS:
                self.jung = VOWEL_PAIRS[(self.jung, ch)]
            elif self.cho and not self.jung:
                self.jung = ch
            else:
                done = self.reset()
                self._start("", ch)
        elif ch in CHO:
            if self.cho and self.jung and not self.jong and ch in JONG:
                self.jong = ch
            elif self.jong and (self.jong, ch) in FINAL_PAIRS:
                self.jong = FINAL_PAIRS[(self.jong, ch)]
            else:
                done = self.reset()
                self._start(ch, "")
        else:
            raise ValueError(ch)
        if not done:
            self.history.append(state)
        return done, self.now()

    def back(self) -> str:
        """Take back the last jamo. Returns what is now shown ('' = nothing)."""
        if self.history:
            self.cho, self.jung, self.jong = self.history.pop()
        else:
            self.cho = self.jung = self.jong = ""
        return self.now()


def compose(keys: str) -> str:
    """Whole text for a row of jamo keys (for tests): compose('ㅎㅏㄴㄱㅡㄹ') -> '한글'."""
    h, out = Hangul(), ""
    for k in keys:
        if is_jamo(k):
            out += h.feed(k)[0]
        else:
            out += h.reset() + k
    return out + h.reset()


# ------------------------------------------------------------------ settings
def _cfg_path(create=True) -> str:
    from .. import paths
    return os.path.join(paths.data_dir(create), "touch.json")


# Windows GetSystemMetrics (values from the Windows SDK winuser.h, Windows 7+)
SM_DIGITIZER, SM_MAXIMUMTOUCHES = 94, 95
NID_INTEGRATED_TOUCH, NID_EXTERNAL_TOUCH, NID_READY = 0x01, 0x02, 0x80
_detected: "bool | None | str" = "unknown"     # cached has_touch_screen()


def has_touch_screen() -> bool | None:
    """Is a touch screen plugged in and ready? None when this computer cannot
    tell (not Windows). Asked once per run."""
    global _detected
    if _detected != "unknown":
        return _detected
    found = None
    if sys.platform == "win32":
        try:
            import ctypes
            metric = ctypes.windll.user32.GetSystemMetrics
            flags = metric(SM_DIGITIZER)
            found = bool(flags & (NID_INTEGRATED_TOUCH | NID_EXTERNAL_TOUCH) and flags & NID_READY) \
                or metric(SM_MAXIMUMTOUCHES) > 0
        except Exception:
            log.debug("touch screen check failed", exc_info=True)
    _detected = found
    log.info("touch screen: %s", {True: "yes", False: "no", None: "unknown"}[found])
    return found


def choice() -> bool | None:
    """The keyboard setting picked by hand in 설정, or None (automatic)."""
    try:
        with open(_cfg_path(False), encoding="utf-8") as f:
            v = json.load(f).get("keyboard")
        return None if v is None else bool(v)
    except (OSError, ValueError, AttributeError):
        return None


def enabled() -> bool:
    """Picked by hand, or automatic: on with a touch screen, off without one
    (on when the computer cannot tell)."""
    c = choice()
    if c is not None:
        return c
    t = has_touch_screen()
    return True if t is None else t


def set_enabled(on: bool | None) -> None:
    """True / False: picked by hand. None: back to automatic."""
    p = _cfg_path()
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump({} if on is None else {"keyboard": bool(on)}, f)
    os.replace(p + ".tmp", p)
    if not enabled():
        hide()


def skip(entry) -> None:
    """This box has its own keys: no pop-up keyboard for it."""
    entry._touchkb = "skip"


def numbers(entry) -> None:
    """Open the 123 page first for this box."""
    entry._touchkb = "123"


# ------------------------------------------------------------------ keyboard
HAN_ROWS = ("ㅂㅈㄷㄱㅅㅛㅕㅑㅐㅔ", "ㅁㄴㅇㄹㅎㅗㅓㅏㅣ", "ㅋㅌㅊㅍㅠㅜㅡ")
HAN_SHIFT = {"ㅂ": "ㅃ", "ㅈ": "ㅉ", "ㄷ": "ㄸ", "ㄱ": "ㄲ", "ㅅ": "ㅆ", "ㅐ": "ㅒ", "ㅔ": "ㅖ"}
ABC_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
NUM_ROWS = ("1234567890", "-/:()&@\".,", "?!'~+*#%")

_kb: "TouchKeyboard | None" = None


class TouchKeyboard(tk.Toplevel):
    closable = True
    key_w = 3

    def __init__(self, owner: tk.Misc):
        super().__init__(owner)
        self.withdraw()
        self.overrideredirect(True)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.configure(bg=retro.NAVY, bd=0)
        self.target: tk.Entry | None = None
        self.page = "han"
        self.shift = False
        self.han = Hangul()
        self.comp_at: int | None = None       # index of the syllable being made
        self.keys: dict[str, tk.Button] = {}
        self.body = None
        self._build()
        if sys.platform == "win32":
            self.after_idle(self._no_activate)

    def _no_activate(self):
        """Windows: tapping a key must not take the focus from the text box."""
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id()) or self.winfo_id()
            GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = -20, 0x08000000, 0x00000080
            u = ctypes.windll.user32
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, u.GetWindowLongW(hwnd, GWL_EXSTYLE)
                             | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            log.debug("touch keyboard: no-activate style not set", exc_info=True)

    # ------------------------------------------------------------- target
    def _alive(self):
        try:
            if self.target is not None and self.target.winfo_exists():
                return self.target
        except tk.TclError:
            pass
        return None

    def open_for(self, entry: tk.Entry) -> None:
        if entry is not self.target:
            self.finish()
            self.target = entry
            want = getattr(entry, "_touchkb", "") == "123" and "123" or "han"
            if want != self.page:
                self.page = want
                self.shift = False
                self._build()
        self.place_near(entry)

    def place_near(self, entry):
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = max(0, (sw - w) // 2)
        limit = _bottom_limit(entry, sh)                     # above the F-key bar
        bottom = entry.winfo_rooty() + entry.winfo_height()
        y = limit - h - 4 if bottom < limit - h - 8 else 4   # never over the box
        self.geometry(f"+{x}+{y}")
        self.deiconify()
        self.lift()

    # ------------------------------------------------------------- typing
    def _in_sync(self, e) -> bool:
        """Is the syllable being made still right before the cursor?"""
        if self.comp_at is None:
            return False
        try:
            return (e.index("insert") == self.comp_at + 1
                    and e.get()[self.comp_at:self.comp_at + 1] == self.han.now())
        except tk.TclError:
            return False

    def finish(self) -> None:
        self.han.reset()
        self.comp_at = None

    def _show(self, e, text: str) -> None:
        """Put ``text`` in place of the syllable being made."""
        if self.comp_at is not None:
            e.delete(self.comp_at, self.comp_at + 1)
            e.icursor(self.comp_at)
        if text:
            self.comp_at = e.index("insert")
            e.insert("insert", text)
        else:
            self.comp_at = None

    def type(self, ch: str) -> None:
        e = self._alive()
        if e is None or str(e.cget("state")) in ("disabled", "readonly"):
            return
        if not self._in_sync(e):
            self.finish()
        if e.selection_present():
            self.finish()
            e.delete("sel.first", "sel.last")
        if is_jamo(ch):
            done, now = self.han.feed(ch)
            if done:
                self._show(e, done)
                self.comp_at = None
            self._show(e, now)
        else:
            self.finish()
            e.insert("insert", ch)
        if self.shift and self.page != "abc":
            self.shift = False
            self._build()
        e.focus_set()

    def backspace(self) -> None:
        e = self._alive()
        if e is None or str(e.cget("state")) in ("disabled", "readonly"):
            return
        if self._in_sync(e) and self.han.active():
            self._show(e, self.han.back())
            if not self.han.active():
                self.finish()
        else:
            self.finish()
            if e.selection_present():
                e.delete("sel.first", "sel.last")
            else:
                i = e.index("insert")
                if i > 0:
                    e.delete(i - 1)
        e.focus_set()

    def enter(self) -> None:
        e = self._alive()
        self.finish()
        self.hide()
        if e is not None:
            press_return(e)

    def hide(self) -> None:
        self.finish()
        try:
            self.withdraw()
        except tk.TclError:
            pass

    # --------------------------------------------------------------- keys
    def _key(self, parent, text, cmd, bg=None, w=3, font="c_label"):
        b = retro.button(parent, text, cmd, bg=bg or retro.BTN, font=font, width=w, padx=2, pady=8,
                         takefocus=0)
        return b

    def toggle(self, page):
        self.finish()
        self.page = page
        self.shift = False
        self._build()

    def toggle_shift(self):
        self.shift = not self.shift
        self._build()

    def _build(self):
        if self.body is not None:
            self.body.destroy()
        self.keys = {}
        body = self.body = tk.Frame(self, bg=retro.PANEL, bd=2, relief="raised")
        body.pack(padx=2, pady=2)
        rows = {"han": HAN_ROWS, "abc": ABC_ROWS, "123": NUM_ROWS}[self.page]
        for row in rows:
            line = tk.Frame(body, bg=retro.PANEL)
            line.pack(pady=1)
            for ch in row:
                if self.page == "han" and self.shift:
                    ch = HAN_SHIFT.get(ch, ch)
                elif self.page == "abc" and self.shift:
                    ch = ch.upper()
                b = self._key(line, ch, lambda ch=ch: self.type(ch), w=self.key_w, font="c_mid")
                b.pack(side="left", padx=1)
                self.keys[ch] = b
        last = tk.Frame(body, bg=retro.PANEL)
        last.pack(pady=(2, 2))
        if self.page != "123":
            name = {"han": "쌍자음", "abc": "대문자"}[self.page]
            self._key(last, name if not self.shift else "▲ " + name, self.toggle_shift,
                      bg=retro.OK_BG if self.shift else retro.BTN, w=6, font="bold").pack(side="left", padx=1)
        for page, label in (("han", "한글"), ("abc", "ABC"), ("123", "123")):
            if page != self.page:
                self._key(last, label, lambda p=page: self.toggle(p), bg=retro.INFO_BG, w=5,
                          font="bold").pack(side="left", padx=1)
        self._key(last, "띄어쓰기", lambda: self.type(" "), w=10, font="bold").pack(side="left", padx=1)
        self._key(last, "← 지우기", self.backspace, bg=retro.WARN_BG, w=7, font="bold").pack(side="left", padx=1)
        self.enter_key = self._key(last, getattr(self, "enter_text", "확인"), self.enter, bg=retro.PRIMARY,
                                   w=6, font="button")
        self.enter_key.pack(side="left", padx=1)
        if self.closable:
            self._key(last, "닫기", self.hide, w=5, font="bold").pack(side="left", padx=1)


class KeyPanel(tk.Frame):
    """The same keyboard inside a window (always shown), typing into one box.
    on_enter: what 확인 does (e.g. 입장)."""
    closable = False
    key_w = 2                                     # a bit narrower: fits next to a list

    def __init__(self, parent, entry: tk.Entry, on_enter=None, enter_text="확인", page="han"):
        super().__init__(parent, bg=retro.PANEL)
        self.on_enter = on_enter
        self.enter_text = enter_text
        self.target = entry
        entry._touchkb = "skip"                  # no pop-up keyboard on top of this one
        self.page = page
        self.shift = False
        self.han = Hangul()
        self.comp_at = None
        self.keys = {}
        self.body = None
        self._build()

    def enter(self) -> None:
        self.finish()
        if self.on_enter:
            self.on_enter()

    def hide(self) -> None:
        self.finish()


for _name in ("_alive", "_in_sync", "finish", "_show", "type", "backspace", "_key", "toggle",
              "toggle_shift", "_build"):
    setattr(KeyPanel, _name, TouchKeyboard.__dict__[_name])


_avoid: tk.Misc | None = None      # the main window's F-key bar


def avoid(widget: tk.Misc) -> None:
    """The keyboard is placed above ``widget`` (the F-key bar), so it never covers it."""
    global _avoid
    _avoid = widget


def _bottom_limit(entry: tk.Entry, screen_h: int) -> int:
    """Lowest y the keyboard may reach: the top of the F-key bar when the box is
    in the main window and the bar is on screen, else the screen bottom."""
    try:
        if (_avoid is not None and _avoid.winfo_exists() and _avoid.winfo_viewable()
                and entry.winfo_toplevel() is _avoid.winfo_toplevel()):
            top = _avoid.winfo_rooty()
            if 0 < top < screen_h:
                return top
    except tk.TclError:
        pass
    return screen_h


def keyboard_for(entry: tk.Entry) -> TouchKeyboard:
    """The keyboard window for ``entry``'s window (one per window, made on first use)."""
    global _kb
    top = entry.winfo_toplevel()
    kb = getattr(top, "_touch_keyboard", None)
    try:
        if kb is None or not kb.winfo_exists():
            kb = TouchKeyboard(top)
            top._touch_keyboard = kb
    except tk.TclError:
        kb = TouchKeyboard(top)
        top._touch_keyboard = kb
    if _kb is not None and _kb is not kb:
        try:
            _kb.hide()
        except tk.TclError:
            pass
    _kb = kb
    return kb


def hide() -> None:
    if _kb is not None:
        try:
            _kb.hide()
        except tk.TclError:
            pass


# --------------------------------------------------------- mouse or finger
MOUSE_WINDOW = 0.8        # s: pointer moves this long before a press count
_moves: list[tuple[float, int, int]] = []
_mouse = False            # the last press was a mouse click


def _on_motion(e) -> None:
    _moves.append((time.monotonic(), e.x_root, e.y_root))
    if len(_moves) > 8:
        del _moves[:-8]


def _on_press(e) -> None:
    """A press after the pointer moved to 2+ other places just before = a mouse."""
    global _mouse
    now = time.monotonic()
    places = {(x, y) for t, x, y in _moves if now - t <= MOUSE_WINDOW and (x, y) != (e.x_root, e.y_root)}
    _mouse = len(places) >= 2
    _moves.clear()


def using_mouse() -> bool:
    return _mouse


def _typed(e) -> None:
    """A key on the real keyboard: hide the on-screen one that is up for this box."""
    if _kb is None or not (e.char and e.char.isprintable() or e.keysym in ("BackSpace", "Delete")):
        return
    try:
        if _kb.target is e.widget and _kb.winfo_viewable():
            _kb.hide()
    except tk.TclError:
        pass


def show(entry) -> TouchKeyboard | None:
    """Open the keyboard for ``entry`` (when on, the box wants one and the
    last click was not a mouse click)."""
    try:
        if (getattr(entry, "_touchkb", "") == "skip" or not enabled() or _mouse
                or str(entry.cget("state")) in ("disabled", "readonly")):
            return None
        kb = keyboard_for(entry)
        kb.open_for(entry)
        return kb
    except tk.TclError:
        return None


def install(root: tk.Misc) -> None:
    """Every text box shows the keyboard when tapped."""
    global _mouse
    _mouse = False
    _moves.clear()
    root.bind_all("<Motion>", _on_motion, add="+")
    root.bind_all("<ButtonPress-1>", _on_press, add="+")
    root.bind_class("Entry", "<ButtonRelease-1>", lambda e: show(e.widget), add="+")
    root.bind_class("Entry", "<KeyPress>", _typed, add="+")
