"""The app's look (a convenience-store till: bright, bold tiles; sized for touch). Every colour, font and widget style lives here.
(The module keeps its old name "retro" so the rest of the code did not have to change.)

Fonts are chosen ONCE at start-up (``init``) from ``tkinter.font.families()``
and cached as named Font objects; widgets reuse them.
"""
from __future__ import annotations

import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

# ------------------------------------------------------------- colours ---
# Convenience-store till: bright white screen, a dark top bar with an orange
# stripe, strong coloured product tiles, a big green pay button, a bright total
# box with large bold digits. Original colours (not any real shop's). No images:
# cheap on a 2 GB laptop.
BG = "#EDEFF2"          # window background
PANEL = "#FFFFFF"       # panels
NAVY = "#202327"        # top bar, title bars, chosen tab (near-black; old name kept)
WHITE = "#FFFFFF"
BLACK = "#1E2124"       # normal text
DIGITAL_BG = "#FFF3EC"  # the big total box (light orange tint)
GREEN = "#0A8F4E"       # total / change digits (money green)
GREEN_ON_DARK = "#5BE39A"  # the same meaning on a dark background
AMBER = "#F05A28"       # labels on the total box, notices (store orange)
RED = "#E0262B"         # not enough money
STRIPE = "#F6F7F9"
GREY_TEXT = "#6B7078"
CANCELED = "#B0B4BA"
WARN_BG = "#FFF0BF"
ERROR_FG = "#D3262B"
BORDER = "#D9DCE1"
ACCENT = "#F05A28"      # orange stripe under the top bar, focus ring
PRIMARY = "#0A9B55"     # the main button of a window: 결제 green (white text)
SOFT_PRIMARY = "#DDF4E7"
SELECT = "#FFD9C7"      # chosen option / selected row (orange tint, dark text)
OK_BG = "#DDF4E7"
DANGER_BG = "#FDE1DE"
DANGER = "#D3262B"      # red button (white text)
WARM_BG = "#FFF7F0"
INFO_BG = "#E1EEFA"      # light blue button
BTN = "#EEF0F3"          # a plain button
FKEY_BG = "#FFFFFF"      # the bottom function-key bar
BAR_LINE = "#3E4248"     # thin lines on the dark bars
OUTLINE = "#8E949C"      # outline of pop-up windows

# product tiles: strong colours (white or dark text is picked automatically)
CATEGORY_COLORS = {
    "음료": "#2F86D0",
    "과자": "#F2A81D",
    "세트": "#E8513A",
    "음식": "#2E9E5B",
    "기타": "#6F7680",
}
_EXTRA = ["#8A62C2", "#1A9E96", "#C9518D", "#6E8F25", "#B9772E", "#4A6FA8"]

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


def _pick(candidates, families, default):
    for name in candidates:
        if name in families:
            return name
    return default


def init(root: tk.Misc) -> None:
    """Choose fonts once, create cached Font objects and the ttk styles."""
    global FAMILY, FIXED, _ROOT
    if F and _ROOT is root:
        return
    F.clear()           # a new Tk root (fonts belong to one Tk interpreter)
    _ROOT = root
    families = set(tkfont.families(root))
    FAMILY = _pick(_PROP, families, tkfont.nametofont("TkDefaultFont").actual("family"))
    FIXED = _pick(_MONO, families, tkfont.nametofont("TkFixedFont").actual("family"))

    def mk(name, family, size, weight="normal"):
        F[name] = tkfont.Font(root=root, name=f"retro_{name}", family=family, size=size, weight=weight)

    mk("normal", FAMILY, 11)
    mk("bold", FAMILY, 11, "bold")
    mk("small", FAMILY, 10)
    mk("title", FAMILY, 14, "bold")
    mk("status", FAMILY, 12, "bold")
    mk("button", FAMILY, 13, "bold")
    mk("fkey", FAMILY, 12, "bold")
    mk("num", FIXED, 12)
    mk("num_bold", FIXED, 12, "bold")
    mk("total", FAMILY, 32, "bold")
    mk("change", FAMILY, 20, "bold")
    mk("card", FAMILY, 16, "bold")
    mk("big", FAMILY, 18, "bold")
    # customer screen (another laptop facing the customer): big and easy to read
    mk("c_shop", FAMILY, 22, "bold")
    mk("c_huge", FAMILY, 50, "bold")
    mk("c_big", FAMILY, 30, "bold")
    mk("c_mid", FAMILY, 20, "bold")
    mk("c_row", FAMILY, 18, "bold")
    mk("c_num", FIXED, 18, "bold")
    mk("c_part", FAMILY, 13)
    mk("c_label", FAMILY, 15, "bold")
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
