"""Retro Korean-supermarket POS look. Every colour, font and widget style lives here.

Fonts are chosen ONCE at start-up (``init``) from ``tkinter.font.families()``
and cached as named Font objects; widgets reuse them.
"""
from __future__ import annotations

import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

# ------------------------------------------------------------- colours ---
BG = "#C0C0C0"
PANEL = "#D4D0C8"
NAVY = "#000080"
WHITE = "#FFFFFF"
BLACK = "#000000"
GREEN = "#00FF00"
AMBER = "#FFB000"
RED = "#FF3030"
STRIPE = "#E8F0FF"
GREY_TEXT = "#707070"
CANCELED = "#9A9A9A"
WARN_BG = "#FFF3A0"
ERROR_FG = "#C00000"

CATEGORY_COLORS = {
    "음료": "#BFE3FF",
    "과자": "#FFF4A8",
    "세트": "#FFC8DC",
    "음식": "#CFF2C2",
    "기타": "#E4E4E4",
}
_EXTRA = ["#FFD9B3", "#D9CCFF", "#C2F0EE", "#F2D0F0", "#E0F0B0", "#F5E0C0"]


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

_PROP = ["굴림", "Gulim", "돋움", "Dotum", "맑은 고딕", "Malgun Gothic", "NanumGothic", "나눔고딕",
         "NanumBarunGothic"]
_MONO = ["굴림체", "GulimChe", "돋움체", "DotumChe", "NanumGothicCoding", "나눔고딕코딩",
         "D2Coding", "Consolas", "Courier New"]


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

    mk("normal", FAMILY, 10)
    mk("bold", FAMILY, 10, "bold")
    mk("small", FAMILY, 9)
    mk("title", FAMILY, 14, "bold")
    mk("status", FAMILY, 11, "bold")
    mk("button", FAMILY, 11, "bold")
    mk("fkey", FAMILY, 10, "bold")
    mk("num", FIXED, 11)
    mk("num_bold", FIXED, 11, "bold")
    mk("total", FIXED, 30, "bold")
    mk("change", FIXED, 18, "bold")
    mk("card", FIXED, 16, "bold")
    mk("big", FAMILY, 18, "bold")
    # customer screen (another laptop facing the customer): big and easy to read
    mk("c_shop", FAMILY, 22, "bold")
    mk("c_huge", FIXED, 50, "bold")
    mk("c_big", FAMILY, 30, "bold")
    mk("c_mid", FAMILY, 20, "bold")
    mk("c_row", FAMILY, 18, "bold")
    mk("c_num", FIXED, 18, "bold")
    mk("c_part", FAMILY, 13)
    root.option_add("*Font", F["normal"])
    root.option_add("*Background", BG)
    # Tk's activeForeground option has the class "Background", so the line above would also
    # turn the text of a pointed-at / just-touched button pale grey. Keep it black.
    root.option_add("*activeForeground", BLACK)
    root.option_add("*Entry.Background", WHITE)
    root.option_add("*Listbox.Background", WHITE)
    _ttk_styles(root)


def _ttk_styles(root):
    style = ttk.Style(root)
    names = style.theme_names()
    style.theme_use("clam" if "clam" in names else "default")
    style.configure("Treeview", background=WHITE, fieldbackground=WHITE, foreground=BLACK,
                    font=F["normal"], rowheight=max(20, F["normal"].metrics("linespace") + 6))
    style.configure("Treeview.Heading", background=PANEL, foreground=BLACK, font=F["bold"],
                    relief="raised", borderwidth=2)
    style.map("Treeview", background=[("selected", NAVY)], foreground=[("selected", WHITE)])
    style.map("Treeview.Heading", background=[("active", darker(PANEL, 0.93))])
    style.configure("TCombobox", fieldbackground=WHITE, background=PANEL)
    style.configure("Vertical.TScrollbar", background=PANEL, troughcolor=BG, arrowcolor=BLACK)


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
    return tk.Frame(parent, relief=relief, bd=bd, bg=bg, **kw)


def label(parent, text="", font="normal", bg=None, fg=BLACK, **kw) -> tk.Label:
    return tk.Label(parent, text=text, font=F[font], bg=bg or parent.cget("bg"), fg=fg, **kw)


def button(parent, text, command=None, bg=PANEL, font="bold", width=None, **kw) -> tk.Button:
    b = tk.Button(parent, text=text, command=command, bg=bg, activebackground=darker(bg),
                  relief="raised", bd=3, font=F[font], cursor="hand2", **kw)
    if width:
        b.configure(width=width)
    return b


def entry(parent, width=20, var=None, justify="left", font="normal", **kw) -> tk.Entry:
    return tk.Entry(parent, width=width, textvariable=var, justify=justify, font=F[font],
                    relief="sunken", bd=2, bg=WHITE, **kw)


def digital(parent, font="total", fg=GREEN, **kw) -> tk.Label:
    """Black box with bright digits (the big total display)."""
    return tk.Label(parent, bg=BLACK, fg=fg, font=F[font], anchor="e", padx=10, **kw)


def tree(parent, columns, headings, widths, anchors=None, height=10, show="headings"):
    """A striped Treeview with a vertical scrollbar. Returns (frame, tree)."""
    fr = tk.Frame(parent, bg=PANEL, relief="sunken", bd=2)
    tv = ttk.Treeview(fr, columns=columns, show=show, height=height, selectmode="browse")
    sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    configure_columns(tv, columns, headings, widths, anchors)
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
