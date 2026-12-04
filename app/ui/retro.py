"""The app's look (clean, flat, modern). Every colour, font and widget style lives here.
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
BG = "#EEF1F6"          # window background
PANEL = "#FFFFFF"       # cards / panels
NAVY = "#1E293B"        # top bar, title bars (dark slate; old name kept)
WHITE = "#FFFFFF"
BLACK = "#1F2937"       # normal text
DIGITAL_BG = "#0F172A"  # the big total box
GREEN = "#34D399"
AMBER = "#FBBF24"
RED = "#F87171"
STRIPE = "#F6F8FC"
GREY_TEXT = "#6B7280"
CANCELED = "#A3AAB6"
WARN_BG = "#FFF4CC"
ERROR_FG = "#DC2626"
BORDER = "#D8DEE8"
ACCENT = "#2563EB"      # selected rows, focus ring
PRIMARY = "#2563EB"     # the main button of a window (white text)
SOFT_PRIMARY = "#DBE7FF"
SELECT = "#DBE7FF"      # chosen option (payment method …)
OK_BG = "#DCF5E4"
DANGER_BG = "#FDE2E2"
WARM_BG = "#FFF8EB"
BTN = "#E9EDF3"          # a plain button
FKEY_BG = "#FCFDFE"      # the bottom function-key bar (white, not turned into BTN)

CATEGORY_COLORS = {
    "음료": "#DCEEFF",
    "과자": "#FFF2C4",
    "세트": "#FFE0EA",
    "음식": "#DFF4D8",
    "기타": "#ECEFF4",
}
_EXTRA = ["#FFE4CC", "#E6DEFF", "#D4F3F1", "#F6DDF4", "#E8F4CC", "#F6E7D2"]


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

    mk("normal", FAMILY, 10)
    mk("bold", FAMILY, 10, "bold")
    mk("small", FAMILY, 9)
    mk("title", FAMILY, 14, "bold")
    mk("status", FAMILY, 11, "bold")
    mk("button", FAMILY, 11, "bold")
    mk("fkey", FAMILY, 10, "bold")
    mk("num", FIXED, 11)
    mk("num_bold", FIXED, 11, "bold")
    mk("total", FAMILY, 30, "bold")
    mk("change", FAMILY, 18, "bold")
    mk("card", FAMILY, 16, "bold")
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
                    font=F["normal"], rowheight=max(24, F["normal"].metrics("linespace") + 10),
                    borderwidth=0, relief="flat")
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])     # no sunken frame
    style.configure("Treeview.Heading", background="#F1F4F9", foreground=GREY_TEXT, font=F["bold"],
                    relief="flat", borderwidth=0, padding=(6, 6))
    style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", WHITE)])
    style.map("Treeview.Heading", background=[("active", "#E6EBF3")], relief=[("active", "flat")])
    style.map("TCombobox", fieldbackground=[("readonly", WHITE), ("disabled", STRIPE)],
              selectbackground=[("readonly", WHITE)], selectforeground=[("readonly", BLACK)],
              background=[("readonly", WHITE)])
    style.configure("TCombobox", padding=4, fieldbackground=WHITE, background=WHITE, bordercolor=BORDER,
                    lightcolor=WHITE, darkcolor=WHITE, arrowcolor=GREY_TEXT)
    style.configure("Vertical.TScrollbar", background="#D5DBE5", troughcolor=STRIPE, bordercolor=STRIPE,
                    lightcolor="#D5DBE5", darkcolor="#D5DBE5", arrowcolor=GREY_TEXT, gripcount=0,
                    relief="flat")
    style.map("Vertical.TScrollbar", background=[("active", "#BCC5D3")])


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
    if bg == PANEL:                  # old callers: a plain button, slightly grey on the white card
        bg = BTN
    fg = kw.pop("fg", WHITE if is_dark(bg) else BLACK)
    kw.setdefault("padx", 8)
    kw.setdefault("pady", 3)
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground=darker(bg, 0.9),
                  activeforeground=fg, disabledforeground="#A3AAB6", relief="flat", bd=0,
                  highlightthickness=0, font=F[font], cursor="hand2", **kw)
    if width:
        b.configure(width=width)
    return b


def mark(btn, on: bool, base=None) -> None:
    """Show a tab / filter button as chosen (dark, white text) or not (its own colour)."""
    base = base or getattr(btn, "_base_bg", None) or btn.cget("bg")
    btn._base_bg = base
    bg, fg = (NAVY, WHITE) if on else (base, BLACK)
    btn.configure(bg=bg, fg=fg, activebackground=darker(bg, 0.9), activeforeground=fg, relief="flat")


def entry(parent, width=20, var=None, justify="left", font="normal", **kw) -> tk.Entry:
    kw.setdefault("bg", WHITE)
    return tk.Entry(parent, width=width, textvariable=var, justify=justify, font=F[font],
                    relief="flat", bd=4, highlightthickness=1, highlightbackground=BORDER,
                    highlightcolor=ACCENT, insertbackground=BLACK, **kw)


def digital(parent, font="total", fg=GREEN, **kw) -> tk.Label:
    """Black box with bright digits (the big total display)."""
    return tk.Label(parent, bg=DIGITAL_BG, fg=fg, font=F[font], anchor="e", padx=12, **kw)


def tree(parent, columns, headings, widths, anchors=None, height=10, show="headings"):
    """A striped Treeview with a vertical scrollbar. Returns (frame, tree)."""
    fr = tk.Frame(parent, bg=WHITE, relief="flat", bd=0, highlightthickness=1,
                  highlightbackground=BORDER, highlightcolor=BORDER)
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
