"""The app's look (cute pastel, with the mascot 전표콩; sized for touch). Every colour, font and widget style lives here.
(The module keeps its old name "retro" so the rest of the code did not have to change.)

Fonts are chosen ONCE at start-up (``init``) from ``tkinter.font.families()``
and cached as named Font objects; widgets reuse them.
"""
from __future__ import annotations

import os
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

# ------------------------------------------------------------- colours ---
# Cute pastel look: cream background, soft cocoa bars and text, a pink stripe,
# pastel product tiles, a mint pay button, and the app's own mascot '전표콩'
# (tools/make_mascot.py). Only a few small pictures: light on a 2 GB laptop.
BG = "#FDF3EE"          # window background (cream pink)
PANEL = "#FFFFFF"       # panels
NAVY = "#7A5C61"        # top bar, title bars, chosen tab (rosy cocoa; old name kept)
WHITE = "#FFFFFF"
BLACK = "#4A3B3F"       # normal text (soft dark cocoa)
DIGITAL_BG = "#FFF0F4"  # the big total box (pink tint)
GREEN = "#1E9E78"       # total / change digits (mint green)
GREEN_ON_DARK = "#A8F0D4"  # the same meaning on a dark background
AMBER = "#E8668E"       # labels on the total box, notices (rose pink)
RED = "#E5484D"         # not enough money
STRIPE = "#FFF7F9"
GREY_TEXT = "#8C7A80"
CANCELED = "#C2B4B8"
WARN_BG = "#FFF1C9"
ERROR_FG = "#D93A48"
BORDER = "#EED9DF"
ACCENT = "#FF9EB5"      # pink stripe under the top bar, focus ring
PRIMARY = "#2FAE8A"     # the main button of a window: mint (white text)
SOFT_PRIMARY = "#D9F4EA"
SELECT = "#FFD6E2"      # chosen option / selected row (pink tint, dark text)
OK_BG = "#D9F4EA"
DANGER_BG = "#FFE0E3"
DANGER = "#E5484D"      # red button (white text)
WARM_BG = "#FFF7F0"
INFO_BG = "#E1EEFB"      # light blue button
BTN = "#F7EDF0"          # a plain button
FKEY_BG = "#FFFFFF"      # the bottom function-key bar
BAR_LINE = "#96787D"     # thin lines on the dark bars
OUTLINE = "#D2B3BB"      # outline of pop-up windows

# product tiles: pastel colours with dark cocoa text
CATEGORY_COLORS = {
    "음료": "#BFE3FF",
    "과자": "#FFE4A8",
    "세트": "#FFC4D6",
    "음식": "#C9F0D8",
    "기타": "#E9E1F2",
}
_EXTRA = ["#FFD3B8", "#D9D2FF", "#BDEDE6", "#F7CDEB", "#E3F2B8", "#F2DCC4"]

# touch: nothing you press is smaller than about a fingertip
TOUCH = 44              # px, smallest height of a pressable thing


def is_dark(hex_color: str) -> bool:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return False
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 140


def darker(hex_color: str, factor: float = 0.85) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % (int(r * factor), int(g * factor), int(b * factor))


def category_color(cat: str) -> str:
    if cat in CATEGORY_COLORS:
        return CATEGORY_COLORS[cat]
    return _EXTRA[sum(map(ord, cat or "")) % len(_EXTRA)]


# --------------------------------------------------------------- fonts ---
F: dict[str, tkfont.Font] = {}
FAMILY = "TkDefaultFont"
FIXED = "TkFixedFont"
_ROOT = None

_PROP = ["맑은 고딕", "Malgun Gothic", "NanumBarunGothic", "나눔바른고딕", "NanumGothic", "나눔고딕",
         "굴림", "Gulim"]
# numbers: a font whose digits all have the same width, so amounts line up
_MONO = ["Consolas", "D2Coding", "NanumGothicCoding", "나눔고딕코딩", "굴림체", "GulimChe",
         "Courier New"]


# a round, friendly font for titles, buttons and big numbers: Jua (주아체, SIL OFL),
# shipped in assets/fonts and loaded for this program only (nothing is installed)
CUTE_FILE = ("assets", "fonts", "Jua-Regular.ttf")
_CUTE = ["Jua", "주아"]
CUTE = "TkDefaultFont"
_loaded_fonts = False


def load_private_fonts() -> bool:
    """Make the bundled font usable by Tk without installing it. Windows:
    AddFontResourceExW(FR_PRIVATE); Linux: fontconfig FcConfigAppFontAddFile.
    Must run before the first Tk font is made. Returns True when added."""
    global _loaded_fonts
    if _loaded_fonts:
        return True
    try:
        from .. import paths
        path = paths.resource_path(*CUTE_FILE)
        if not os.path.exists(path):
            return False
        import ctypes
        if sys.platform == "win32":
            FR_PRIVATE = 0x10
            ok = ctypes.windll.gdi32.AddFontResourceExW(ctypes.c_wchar_p(path), FR_PRIVATE, None) > 0
        else:
            fc = ctypes.CDLL("libfontconfig.so.1")
            fc.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            ok = bool(fc.FcConfigAppFontAddFile(None, path.encode("utf-8")))
    except (OSError, AttributeError, ImportError):
        ok = False
    _loaded_fonts = ok
    return ok


def _pick(candidates, families, default):
    for name in candidates:
        if name in families:
            return name
    return default


def init(root: tk.Misc) -> None:
    """Choose fonts once, create cached Font objects and the ttk styles."""
    global FAMILY, FIXED, CUTE, _ROOT
    if F and _ROOT is root:
        return
    F.clear()           # a new Tk root (fonts belong to one Tk interpreter)
    _IMAGES.clear()
    load_private_fonts()
    _ROOT = root
    families = set(tkfont.families(root))
    FAMILY = _pick(_PROP, families, tkfont.nametofont("TkDefaultFont").actual("family"))
    FIXED = _pick(_MONO, families, tkfont.nametofont("TkFixedFont").actual("family"))
    CUTE = _pick(_CUTE, families, FAMILY)
    cute_w = "normal" if CUTE != FAMILY else "bold"      # Jua is already thick

    def mk(name, family, size, weight="normal"):
        F[name] = tkfont.Font(root=root, name=f"retro_{name}", family=family, size=size, weight=weight)

    mk("normal", FAMILY, 11)
    mk("bold", FAMILY, 11, "bold")
    mk("small", FAMILY, 10)
    mk("title", CUTE, 15, cute_w)
    mk("status", CUTE, 13, cute_w)
    mk("button", CUTE, 14, cute_w)
    mk("fkey", CUTE, 13, cute_w)
    mk("num", FIXED, 12)
    mk("num_bold", FIXED, 12, "bold")
    mk("total", CUTE, 34, cute_w)
    mk("change", CUTE, 21, cute_w)
    mk("card", CUTE, 17, cute_w)
    mk("big", CUTE, 19, cute_w)
    # customer screen (another laptop facing the customer): big and easy to read
    mk("c_shop", CUTE, 24, cute_w)
    mk("c_huge", CUTE, 54, cute_w)
    mk("c_big", CUTE, 30, cute_w)
    mk("c_mid", CUTE, 21, cute_w)
    mk("c_row", FAMILY, 18, "bold")
    mk("c_num", FIXED, 18, "bold")
    mk("c_part", FAMILY, 13)
    mk("c_label", CUTE, 16, cute_w)
    root.option_add("*Font", F["normal"])
    root.option_add("*Background", BG)
    root.option_add("*Foreground", BLACK)
    # Tk's activeForeground option has the class "Background", so the line above would also
    # turn the text of a pointed-at / just-touched button pale grey. Keep it dark.
    root.option_add("*activeForeground", BLACK)
    root.option_add("*Entry.Background", WHITE)
    root.option_add("*Listbox.Background", WHITE)
    # flat, modern controls everywhere (also for widgets made without the helpers below)
    for cls in ("Button", "Radiobutton", "Checkbutton"):
        root.option_add(f"*{cls}.relief", "flat")
        root.option_add(f"*{cls}.offRelief", "flat")
        root.option_add(f"*{cls}.overRelief", "flat")
        root.option_add(f"*{cls}.highlightThickness", 0)
    root.option_add("*Checkbutton.selectColor", WHITE)
    root.option_add("*Label.foreground", BLACK)
    _ttk_styles(root)


def _ttk_styles(root):
    style = ttk.Style(root)
    names = style.theme_names()
    style.theme_use("clam" if "clam" in names else "default")
    style.configure("Treeview", background=WHITE, fieldbackground=WHITE, foreground=BLACK,
                    font=F["normal"], rowheight=max(TOUCH - 6, F["normal"].metrics("linespace") + 16),
                    borderwidth=0, relief="flat")
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])     # no sunken frame
    style.configure("Treeview.Heading", background=BTN, foreground=BLACK, font=F["bold"],
                    relief="flat", borderwidth=0, padding=(6, 8))
    style.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", BLACK)])
    style.map("Treeview.Heading", background=[("active", darker(BTN, 0.94))], relief=[("active", "flat")])
    style.map("TCombobox", fieldbackground=[("readonly", WHITE), ("disabled", STRIPE)],
              selectbackground=[("readonly", WHITE)], selectforeground=[("readonly", BLACK)],
              background=[("readonly", BTN)])
    style.configure("TCombobox", padding=8, fieldbackground=WHITE, background=BTN, bordercolor=BORDER,
                    lightcolor=WHITE, darkcolor=WHITE, arrowcolor=BLACK, arrowsize=22)
    root.option_add("*TCombobox*Listbox.font", F["button"])     # the drop-down list: big rows
    # wide scroll bar: easy to drag with a finger
    style.configure("Vertical.TScrollbar", background=BTN, troughcolor=STRIPE, bordercolor=STRIPE,
                    lightcolor=BTN, darkcolor=BTN, arrowcolor=BLACK, gripcount=0, relief="flat",
                    arrowsize=26)
    style.map("Vertical.TScrollbar", background=[("active", darker(BTN, 0.9))])


# ------------------------------------------------------------- helpers ---

_IMAGES: dict = {}


def image(name: str, sub: int = 1):
    """A picture from assets/ (PNG, read by Tk itself: no Pillow needed), made once
    per Tk root; ``sub`` = 2 makes it half as big. Returns None when it cannot be read."""
    key = (name, sub)
    if key in _IMAGES:
        return _IMAGES[key]
    img = _user_character(name, sub)        # the user's own picture in data/characters
    if img is None:
        try:
            from .. import paths
            img = tk.PhotoImage(master=_ROOT, file=paths.resource_path("assets", name))
            if sub > 1:
                img = img.subsample(sub, sub)
        except tk.TclError:
            img = None
    _IMAGES[key] = img
    return img


def _user_character(name: str, sub: int):
    """A picture the user put in data/characters for the place of a built-in mascot
    picture, fitted into the same square (so no screen changes size). None if there is
    none or it cannot be read (then the built-in 전표콩 is shown)."""
    from .. import characters
    slot = characters.BUILTIN_SLOT.get(name)
    path = characters.find(slot) if slot else None
    if not path:
        return None
    try:
        import base64
        import io
        from PIL import Image                    # only when a user picture exists
        box = (96 if name == "mascot_small.png" else 256) // max(1, sub)
        with Image.open(path) as im:
            im = im.convert("RGBA")
            im.thumbnail((box, box), Image.LANCZOS)
            canvas = Image.new("RGBA", (box, box), (0, 0, 0, 0))
            canvas.paste(im, ((box - im.width) // 2, (box - im.height) // 2), im)
        buf = io.BytesIO()
        canvas.save(buf, "PNG")
        return tk.PhotoImage(master=_ROOT, data=base64.b64encode(buf.getvalue()).decode("ascii"))
    except Exception:            # a broken picture must never stop the app
        log_user_picture_error(path)
        return None


def log_user_picture_error(path: str) -> None:
    import logging
    logging.getLogger("salesslip").warning("character picture could not be read: %s", os.path.basename(path))


def reset_images() -> None:
    """Forget loaded pictures (after the user changed a character picture)."""
    _IMAGES.clear()


def mascot(parent, name="mascot.png", sub=1, bg=None, **kw) -> tk.Label:
    """전표콩, the app's own mascot, as a label (empty if the picture is missing)."""
    img = image(name, sub)
    lbl = tk.Label(parent, bg=bg or parent.cget("bg"), bd=0, **kw)
    if img is not None:
        lbl.configure(image=img)
    return lbl

def _grab_keyboard(widget) -> None:
    # Windows: a new window of a program that is not in front does not get the keys
    # without -force. X11 (Linux): plain focus is enough, and Tk 8.6.14 can crash
    # in TkSetFocusWin on "focus -force" after focus windows were destroyed while
    # no window manager runs (seen under Xvfb), so -force is not used there.
    if sys.platform == "win32":
        widget.focus_force()
    else:
        widget.focus_set()


def force_focus(widget) -> None:
    """Give the keyboard to ``widget``, but only once its window is on screen
    (focus on a window that is not mapped yet is not kept reliably by Tk)."""
    try:
        if widget.winfo_ismapped():
            _grab_keyboard(widget)
            return
        top = widget.winfo_toplevel()
    except tk.TclError:
        return

    def mapped(e=None):
        if e is not None and e.widget is not top:     # children's <Map> come here too
            return
        try:
            top.unbind("<Map>", bind_id)
            if widget.winfo_exists() and widget.winfo_ismapped():
                _grab_keyboard(widget)
        except tk.TclError:
            pass
    bind_id = top.bind("<Map>", mapped, add="+")


def won(n) -> str:
    return f"{int(n):,}원"


def panel(parent, relief="raised", bd=2, bg=PANEL, **kw) -> tk.Frame:
    """A white card with a thin border. (``relief``/``bd`` are accepted for old callers;
    the card is always flat.)"""
    kw.setdefault("highlightthickness", 1)
    kw.setdefault("highlightbackground", BORDER)
    kw.setdefault("highlightcolor", BORDER)
    return tk.Frame(parent, relief="flat", bd=0, bg=bg, **kw)


def label(parent, text="", font="normal", bg=None, fg=BLACK, **kw) -> tk.Label:
    return tk.Label(parent, text=text, font=F[font], bg=bg or parent.cget("bg"), fg=fg, **kw)


def button(parent, text, command=None, bg=BTN, font="bold", width=None, **kw) -> tk.Button:
    """Flat button. Dark colours get white text automatically."""
    if bg == PANEL:                  # old callers: a plain button, a key cap on the paper panel
        bg = BTN
    fg = kw.pop("fg", WHITE if is_dark(bg) else BLACK)
    kw.setdefault("padx", 12)
    kw.setdefault("pady", 8)         # touch: about a fingertip high
    edge = darker(bg, 0.78)          # a thin darker edge, like a printed key
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground=darker(bg, 0.88),
                  activeforeground=fg, disabledforeground=CANCELED, relief="flat", bd=0,
                  highlightthickness=1, highlightbackground=edge, highlightcolor=edge,
                  font=F[font], cursor="hand2", **kw)
    if width:
        b.configure(width=width)
    return b


def mark(btn, on: bool, base=None) -> None:
    """Show a tab / filter button as chosen (dark, white text) or not (its own colour)."""
    base = base or getattr(btn, "_base_bg", None) or btn.cget("bg")
    btn._base_bg = base
    bg, fg = (NAVY, WHITE) if on else (base, WHITE if is_dark(base) else BLACK)
    edge = NAVY if on else darker(base, 0.78)
    btn.configure(bg=bg, fg=fg, activebackground=darker(bg, 0.9), activeforeground=fg, relief="flat",
                  highlightbackground=edge, highlightcolor=edge)


def entry(parent, width=20, var=None, justify="left", font="normal", **kw) -> tk.Entry:
    kw.setdefault("bg", WHITE)
    return tk.Entry(parent, width=width, textvariable=var, justify=justify, font=F[font],
                    relief="flat", bd=7, highlightthickness=2, highlightbackground=BORDER,
                    highlightcolor=ACCENT, insertbackground=BLACK, **kw)


def digital(parent, font="total", fg=GREEN, **kw) -> tk.Label:
    """Display-glass box with bright digits (the big total display)."""
    return tk.Label(parent, bg=DIGITAL_BG, fg=fg, font=F[font], anchor="e", padx=12, **kw)


def radio(parent, text, value, variable, command=None, font="button", **kw) -> tk.Radiobutton:
    """A choice that looks like a key: yellow when chosen. Touch sized."""
    kw.setdefault("padx", 10)
    kw.setdefault("pady", 8)
    bg = kw.pop("bg", BTN)
    edge = darker(bg, 0.78)
    return tk.Radiobutton(parent, text=text, value=value, variable=variable, indicatoron=0, bd=0,
                          font=F[font], bg=bg, fg=BLACK, selectcolor=SELECT,
                          activebackground=darker(bg, 0.9), highlightthickness=1,
                          highlightbackground=edge, highlightcolor=edge,
                          cursor="hand2", command=command, **kw)


def titlebar(win, title, on_close, bg=None) -> tk.Frame:
    """The app's own title bar for a pop-up window (no Windows title bar at all):
    title on the left, a big ✕ for a finger on the right; drag the bar to move."""
    bg = bg or NAVY
    try:
        win.overrideredirect(True)
    except tk.TclError:
        pass
    win.configure(highlightthickness=2, highlightbackground=OUTLINE, highlightcolor=OUTLINE)
    bar = tk.Frame(win, bg=bg)
    bar.pack(side="top", fill="x")
    close = tk.Button(bar, text="✕", command=on_close, bg=bg, fg=WHITE, activebackground=DANGER,
                      activeforeground=WHITE, relief="flat", bd=0, highlightthickness=0,
                      font=F["title"], width=3, cursor="hand2")
    close.pack(side="right", fill="y")
    lbl = tk.Label(bar, text=title, bg=bg, fg=WHITE, font=F["title"], anchor="w", padx=12, pady=8)
    lbl.pack(side="left", fill="x", expand=True)
    start = {}

    def press(e):
        start.update(x=e.x_root, y=e.y_root, wx=win.winfo_rootx(), wy=win.winfo_rooty())

    def drag(e):
        if start:
            win.geometry(f"+{start['wx'] + e.x_root - start['x']}+{start['wy'] + e.y_root - start['y']}")
    for w in (bar, lbl):
        w.bind("<ButtonPress-1>", press)
        w.bind("<B1-Motion>", drag)
    win.title_lbl = lbl
    win.close_btn = close
    return bar


def tree(parent, columns, headings, widths, anchors=None, height=10, show="headings"):
    """A striped Treeview with a vertical scrollbar. Returns (frame, tree)."""
    fr = tk.Frame(parent, bg=WHITE, relief="flat", bd=0, highlightthickness=1,
                  highlightbackground=BORDER, highlightcolor=BORDER)
    tv = ttk.Treeview(fr, columns=columns, show=show, height=height, selectmode="browse")
    sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    configure_columns(tv, columns, headings, widths, anchors)
    drag_scroll(tv)
    tv.tag_configure("odd", background=WHITE)
    tv.tag_configure("even", background=STRIPE)
    tv.tag_configure("part", foreground=GREY_TEXT)
    tv.tag_configure("canceled", foreground=CANCELED)
    tv.tag_configure("error", foreground=ERROR_FG)
    tv.tag_configure("total", font=F["bold"])
    tv.tag_configure("hidden", foreground=CANCELED)
    sb.pack(side="right", fill="y")
    tv.pack(side="left", fill="both", expand=True)
    return fr, tv


def drag_scroll(tv) -> None:
    """Touch: slide a finger up/down on a list to scroll it (a tap still selects)."""
    state = {}

    def press(e):
        state.update(y=e.y, moved=False)

    def motion(e):
        if "y" not in state:
            return
        try:
            step = max(16, int(ttk.Style(tv).lookup("Treeview", "rowheight") or 30))
        except (ValueError, tk.TclError):
            step = 30
        dy = e.y - state["y"]
        if abs(dy) >= step:
            tv.yview_scroll(-int(dy / step), "units")
            state["y"] = e.y
            state["moved"] = True
    tv.bind("<ButtonPress-1>", press, add="+")
    tv.bind("<B1-Motion>", motion, add="+")


def configure_columns(tv, columns, headings, widths, anchors=None):
    tv.configure(columns=columns, displaycolumns=columns)
    anchors = anchors or ["w"] * len(columns)
    for c, h, w, a in zip(columns, headings, widths, anchors):
        tv.heading(c, text=h, anchor="center")
        tv.column(c, width=w, minwidth=30, anchor=a, stretch=True)


def stripe(i: int) -> str:
    return "odd" if i % 2 == 0 else "even"


def fill_tree(tv, rows, tags=None):
    """Replace all rows in one batch. rows: list of value tuples."""
    tv.delete(*tv.get_children())
    for i, values in enumerate(rows):
        extra = tags[i] if tags else ()
        tv.insert("", "end", iid=str(i), values=values, tags=(stripe(i), *extra))


# ------------------------------------------------------------ keep on screen
def work_area(win, x: int = 0, y: int = 0) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the usable screen at point (x, y): on
    Windows the monitor's work area (the screen without the taskbar), from
    MonitorFromPoint + GetMonitorInfoW; elsewhere the screen minus 40 px at the
    bottom for a panel. Never raises."""
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class _MonitorInfo(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            user32 = ctypes.windll.user32
            user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user32.MonitorFromPoint.restype = wintypes.HMONITOR
            user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
            user32.GetMonitorInfoW.restype = wintypes.BOOL
            mon = user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)  # NEAREST
            info = _MonitorInfo()
            info.cbSize = ctypes.sizeof(_MonitorInfo)
            if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                r = info.rcWork
                if r.right > r.left and r.bottom > r.top:
                    return r.left, r.top, r.right, r.bottom
        except Exception:
            pass
    return 0, 0, sw, max(200, sh - 40)


def fit_inside(win, x: int, y: int, w: int, h: int) -> tuple[int, int]:
    """Move (x, y) so a w×h window stays inside the work area (above the
    taskbar). If it is taller than the work area, its top edge stays visible."""
    left, top, right, bottom = work_area(win, x + w // 2, y + min(h, 40) // 2)
    x = max(left, min(x, right - w - 4))
    y = max(top, min(y, bottom - h - 4))
    return x, y


def keep_on_screen(win) -> None:
    """Whenever ``win`` changes size (e.g. more choices appear), push it back
    inside the work area so nothing hides under the taskbar. The move runs
    just after the resize event: a geometry change made inside <Configure>
    itself is lost by Tk (checked under X11)."""
    pending = []

    def check():
        pending.clear()
        try:
            if not win.winfo_exists() or not win.winfo_viewable():
                return
            win.update_idletasks()
            w = max(win.winfo_width(), win.winfo_reqwidth())
            h = max(win.winfo_height(), win.winfo_reqheight())
            x, y = win.winfo_rootx(), win.winfo_rooty()
            nx, ny = fit_inside(win, x, y, w, h)
            if (nx, ny) != (x, y):
                win.geometry(f"+{nx}+{ny}")
        except tk.TclError:
            pass

    def on_configure(event):
        if event.widget is win and not pending:
            try:
                pending.append(win.after(1, check))
            except tk.TclError:
                pass
    win.bind("<Configure>", on_configure, add="+")
    win.after(50, check)
