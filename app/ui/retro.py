"""The app's look. Every colour, font and widget style lives here.
(The module keeps its old name "retro" so the rest of the code did not have to change.)

Three skins (chosen in 설정, kept in data/skin.json so it is known before the
database opens; a new skin is used from the next start):
    store  편의점 (default) — a convenience-store till: bright white screen, dark
           top bar with an orange stripe, strong coloured tiles, a green pay button
    cute   귀여운           — pastel colours, the round Jua font and the mascot 전표콩
    retro  레트로           — an old grey Windows-98-style till: raised 3D buttons,
           navy bars, green digits on a black display
All colours are our own (not any real shop's or program's).

Fonts are chosen ONCE at start-up (``init``) from ``tkinter.font.families()``
and cached as named Font objects; widgets reuse them.
"""
from __future__ import annotations

import json
import os
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

# --------------------------------------------------------------- skins ---
SKIN_NAMES = {"clean": "깔끔", "store": "편의점", "cute": "귀여운", "retro": "레트로", "ocean": "바다",
              "cafe": "카페"}
DEFAULT_SKIN = "clean"

_COLOR_KEYS = ("BG", "PANEL", "NAVY", "WHITE", "BLACK", "DIGITAL_BG", "GREEN", "GREEN_ON_DARK", "AMBER",
               "RED", "STRIPE", "GREY_TEXT", "CANCELED", "WARN_BG", "ERROR_FG", "BORDER", "ACCENT", "PRIMARY",
               "SOFT_PRIMARY", "SELECT", "OK_BG", "DANGER_BG", "DANGER", "WARM_BG", "INFO_BG", "BTN",
               "FKEY_BG", "BAR_LINE", "OUTLINE", "WARN_BADGE", "ERROR_BAR",
               "BUSY_BG", "FREE_BG", "WAIT_BG", "PLACE_BG", "ALERT_BG")

SKINS: dict[str, dict] = {
    # 깔끔 (기본): like a real shop app. White panels on light grey, near-black text,
    # one blue for the main action, pale category colours with dark text, bigger letters.
    "clean": dict(
        BG="#F2F4F6", PANEL="#FFFFFF", NAVY="#191F28", WHITE="#FFFFFF", BLACK="#191F28",
        DIGITAL_BG="#FFFFFF", GREEN="#1B64DA", GREEN_ON_DARK="#7DB4FF", AMBER="#3182F6", RED="#E42939",
        STRIPE="#F9FAFB", GREY_TEXT="#6B7684", CANCELED="#B0B8C1", WARN_BG="#FFF4D6", ERROR_FG="#E42939",
        BORDER="#E5E8EB", ACCENT="#3182F6", PRIMARY="#3182F6", SOFT_PRIMARY="#E8F3FF", SELECT="#DCEBFF",
        OK_BG="#E8F3FF", DANGER_BG="#FFEBEE", DANGER="#E42939", WARM_BG="#F9FAFB", INFO_BG="#F2F4F6",
        BTN="#F2F4F6", FKEY_BG="#FFFFFF", BAR_LINE="#333D4B", OUTLINE="#C9CFD6", WARN_BADGE="#E8930C",
        ERROR_BAR="#8A1C1C", BUSY_BG="#FFE4E6", FREE_BG="#E3F6EC", WAIT_BG="#FFF4D6", PLACE_BG="#EEF0F3",
        ALERT_BG="#FFFFFF",
        CATEGORY_COLORS={"음료": "#E5F0FF", "과자": "#FFF2D9", "세트": "#FFE8EC", "음식": "#E2F5EA",
                         "기타": "#EEF0F3"},
        EXTRA=["#EEE8FF", "#DFF5F3", "#FCE8F3", "#ECF5DC", "#FDEEDD", "#E6ECF6"],
        HEAD_BG="#FFFFFF", HEAD_FG="#191F28", HEAD_SUB="#8B95A1", HEAD_STATUS="#3182F6",
        HEAD_LINE="#E5E8EB", HEAD_LINE_H=1, HEAD_BTN="#F2F4F6", HEAD_BTN_FG="#333D4B",
        TABLE_HEAD="#F2F4F6", TABLE_HEAD_FG="#4E5968",
        font="plain", mascot=False, raised=False, big=True),
    "store": dict(
        BG="#EDEFF2", PANEL="#FFFFFF", NAVY="#202327", WHITE="#FFFFFF", BLACK="#1E2124",
        DIGITAL_BG="#FFF3EC", GREEN="#0A8F4E", GREEN_ON_DARK="#5BE39A", AMBER="#F05A28", RED="#E0262B",
        STRIPE="#F6F7F9", GREY_TEXT="#6B7078", CANCELED="#B0B4BA", WARN_BG="#FFF0BF", ERROR_FG="#D3262B",
        BORDER="#D9DCE1", ACCENT="#F05A28", PRIMARY="#0A9B55", SOFT_PRIMARY="#DDF4E7", SELECT="#FFD9C7",
        OK_BG="#DDF4E7", DANGER_BG="#FDE1DE", DANGER="#D3262B", WARM_BG="#FFF7F0", INFO_BG="#E1EEFA",
        BTN="#EEF0F3", FKEY_BG="#FFFFFF", BAR_LINE="#3E4248", OUTLINE="#8E949C", WARN_BADGE="#D08A1E",
        ERROR_BAR="#6E2418", BUSY_BG="#FFD9C7", FREE_BG="#DDF4E7", WAIT_BG="#FFF0BF", PLACE_BG="#E4E7EB",
        ALERT_BG="#FFF3D6",
        CATEGORY_COLORS={"음료": "#2F86D0", "과자": "#F2A81D", "세트": "#E8513A", "음식": "#2E9E5B",
                         "기타": "#6F7680"},
        EXTRA=["#8A62C2", "#1A9E96", "#C9518D", "#6E8F25", "#B9772E", "#4A6FA8"],
        font="plain", mascot=False, raised=False),
    "cute": dict(
        BG="#FDF3EE", PANEL="#FFFFFF", NAVY="#7A5C61", WHITE="#FFFFFF", BLACK="#4A3B3F",
        DIGITAL_BG="#FFF0F4", GREEN="#1E9E78", GREEN_ON_DARK="#A8F0D4", AMBER="#E8668E", RED="#E5484D",
        STRIPE="#FFF7F9", GREY_TEXT="#8C7A80", CANCELED="#C2B4B8", WARN_BG="#FFF1C9", ERROR_FG="#D93A48",
        BORDER="#EED9DF", ACCENT="#FF9EB5", PRIMARY="#2FAE8A", SOFT_PRIMARY="#D9F4EA", SELECT="#FFD6E2",
        OK_BG="#D9F4EA", DANGER_BG="#FFE0E3", DANGER="#E5484D", WARM_BG="#FFF7F0", INFO_BG="#E1EEFB",
        BTN="#F7EDF0", FKEY_BG="#FFFFFF", BAR_LINE="#96787D", OUTLINE="#D2B3BB", WARN_BADGE="#D08A1E",
        ERROR_BAR="#6E2418", BUSY_BG="#FFD3DE", FREE_BG="#D4F3E6", WAIT_BG="#FFF1C9", PLACE_BG="#F3E9E4",
        ALERT_BG="#FFF4D6",
        CATEGORY_COLORS={"음료": "#BFE3FF", "과자": "#FFE4A8", "세트": "#FFC4D6", "음식": "#C9F0D8",
                         "기타": "#E9E1F2"},
        EXTRA=["#FFD3B8", "#D9D2FF", "#BDEDE6", "#F7CDEB", "#E3F2B8", "#F2DCC4"],
        font="cute", mascot=True, raised=False),
    "retro": dict(
        BG="#C0C0C0", PANEL="#D4D0C8", NAVY="#000080", WHITE="#FFFFFF", BLACK="#000000",
        DIGITAL_BG="#000000", GREEN="#00FF00", GREEN_ON_DARK="#00FF00", AMBER="#FFB000", RED="#FF3030",
        STRIPE="#E8F0FF", GREY_TEXT="#5A5A5A", CANCELED="#8A8A8A", WARN_BG="#FFF3A0", ERROR_FG="#C00000",
        BORDER="#808080", ACCENT="#808080", PRIMARY="#008000", SOFT_PRIMARY="#CFF2C2", SELECT="#FFF3A0",
        OK_BG="#CFF2C2", DANGER_BG="#FFD0D0", DANGER="#C00000", WARM_BG="#FFFBE6", INFO_BG="#BFE3FF",
        BTN="#D4D0C8", FKEY_BG="#D4D0C8", BAR_LINE="#4040A0", OUTLINE="#404040", WARN_BADGE="#C08000",
        ERROR_BAR="#800000", BUSY_BG="#FFC8DC", FREE_BG="#CFF2C2", WAIT_BG="#FFF3A0", PLACE_BG="#B8B8B8",
        ALERT_BG="#FFF3A0",
        CATEGORY_COLORS={"음료": "#BFE3FF", "과자": "#FFF4A8", "세트": "#FFC8DC", "음식": "#CFF2C2",
                         "기타": "#E4E4E4"},
        EXTRA=["#FFD9B3", "#D9CCFF", "#C2F0EE", "#F2D0F0", "#E0F0B0", "#F5E0C0"],
        font="retro", mascot=False, raised=True),
    # 바다: cool blue and white, like a beach snack bar
    "ocean": dict(
        BG="#E8F2F8", PANEL="#FFFFFF", NAVY="#0E3B5C", WHITE="#FFFFFF", BLACK="#14283A",
        DIGITAL_BG="#E6F4FD", GREEN="#0B8A6A", GREEN_ON_DARK="#7BE6CB", AMBER="#0B6FB8", RED="#D8363A",
        STRIPE="#F3F8FC", GREY_TEXT="#5F7283", CANCELED="#AEBBC6", WARN_BG="#FFF2C4", ERROR_FG="#CC2E33",
        BORDER="#D3E2EC", ACCENT="#1E9BE0", PRIMARY="#0A7CC0", SOFT_PRIMARY="#DBEEFA", SELECT="#C9E7FA",
        OK_BG="#DAF3EC", DANGER_BG="#FDE2E2", DANGER="#CC2E33", WARM_BG="#F2F9FD", INFO_BG="#DDEFFC",
        BTN="#EAF2F7", FKEY_BG="#FFFFFF", BAR_LINE="#2F5E80", OUTLINE="#8BA3B5", WARN_BADGE="#D08A1E",
        ERROR_BAR="#6E2418", BUSY_BG="#C9E7FA", FREE_BG="#DAF3EC", WAIT_BG="#FFF2C4", PLACE_BG="#E1EAF0",
        ALERT_BG="#FFF3D6",
        CATEGORY_COLORS={"음료": "#1E86D0", "과자": "#E9A21B", "세트": "#E0554A", "음식": "#139C8A",
                         "기타": "#62788A"},
        EXTRA=["#5B6FD6", "#0FA3B8", "#C4508C", "#5F9A2E", "#B97A2E", "#3C7CA8"],
        font="plain", mascot=False, raised=False),
    # 카페: warm cream and coffee brown
    "cafe": dict(
        BG="#F2ECE3", PANEL="#FFFDF9", NAVY="#3A2A21", WHITE="#FFFFFF", BLACK="#2F251F",
        DIGITAL_BG="#FBF2E4", GREEN="#3E8A4E", GREEN_ON_DARK="#A3E2AE", AMBER="#A9532A", RED="#C7362C",
        STRIPE="#FAF5EE", GREY_TEXT="#7A6A5E", CANCELED="#BFB3A8", WARN_BG="#FCEFC2", ERROR_FG="#BF332A",
        BORDER="#E6DACB", ACCENT="#C47A45", PRIMARY="#7E5236", SOFT_PRIMARY="#F0E3D5", SELECT="#F5D9BF",
        OK_BG="#E1F0DD", DANGER_BG="#F8DFD9", DANGER="#BF332A", WARM_BG="#FBF4EA", INFO_BG="#E7EEF3",
        BTN="#F3EBE1", FKEY_BG="#FFFDF9", BAR_LINE="#5E4636", OUTLINE="#A8927F", WARN_BADGE="#C27F1C",
        ERROR_BAR="#6E2418", BUSY_BG="#F5D9BF", FREE_BG="#E1F0DD", WAIT_BG="#FCEFC2", PLACE_BG="#EAE1D6",
        ALERT_BG="#FCF0D4",
        CATEGORY_COLORS={"음료": "#D7E6F0", "과자": "#F6E2B3", "세트": "#F2CDBE", "음식": "#D6E8CF",
                         "기타": "#E7DED4"},
        EXTRA=["#E9D3C0", "#DCD3EC", "#CDE6E1", "#EFD3DF", "#E3EBC4", "#EEDDC2"],
        font="plain", mascot=False, raised=False),
}

SKIN = DEFAULT_SKIN
RAISED = False          # 3D raised buttons and sunken boxes (레트로)
BIG = False             # one size bigger letters (깔끔)
SHOW_MASCOT = False     # the built-in mascot 전표콩 (귀여운). The user's own pictures always show.
FONT_STYLE = "plain"
CATEGORY_COLORS: dict = {}
_EXTRA: list = []


def apply_skin(name: str) -> str:
    """Make ``name`` the current skin (sets this module's colour names). Must run
    before any widget is made; returns the skin used (unknown names -> default)."""
    global SKIN, RAISED, SHOW_MASCOT, FONT_STYLE, CATEGORY_COLORS, _EXTRA, BIG
    if name not in SKINS:
        name = DEFAULT_SKIN
    s = SKINS[name]
    g = globals()
    for k in _COLOR_KEYS:
        g[k] = s[k]
    # bars: the top bar, pop-up title bars, screen headers (dark with white letters,
    # except 깔끔: white with dark letters and a thin line under it)
    g["HEAD_BG"] = s.get("HEAD_BG", s["NAVY"])
    g["HEAD_FG"] = s.get("HEAD_FG", s["WHITE"])
    g["HEAD_SUB"] = s.get("HEAD_SUB", s["CANCELED"])
    g["HEAD_STATUS"] = s.get("HEAD_STATUS", s["AMBER"])
    g["HEAD_LINE"] = s.get("HEAD_LINE", s["ACCENT"])
    g["HEAD_LINE_H"] = int(s.get("HEAD_LINE_H", 4))
    g["HEAD_BTN"] = s.get("HEAD_BTN", s["BAR_LINE"])          # buttons on a bar
    g["HEAD_BTN_FG"] = s.get("HEAD_BTN_FG", s["WHITE"])
    g["TABLE_HEAD"] = s.get("TABLE_HEAD", s["BAR_LINE"])      # the customer screen's list heading
    g["TABLE_HEAD_FG"] = s.get("TABLE_HEAD_FG", s["WHITE"])
    CATEGORY_COLORS = dict(s["CATEGORY_COLORS"])
    _EXTRA = list(s["EXTRA"])
    RAISED = bool(s["raised"])
    BIG = bool(s.get("big"))
    SHOW_MASCOT = bool(s["mascot"])
    FONT_STYLE = s["font"]
    SKIN = name
    return name


def _skin_path(create: bool = True) -> str:
    from .. import paths
    return os.path.join(paths.data_dir(create), "skin.json")


def saved_skin() -> str:
    try:
        with open(_skin_path(create=False), encoding="utf-8") as f:
            name = json.load(f).get("skin")
    except (OSError, ValueError, AttributeError):
        return DEFAULT_SKIN
    return name if name in SKINS else DEFAULT_SKIN


def save_skin(name: str) -> None:
    if name not in SKINS:
        raise ValueError(name)
    path = _skin_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"skin": name}, f)
    os.replace(tmp, path)


apply_skin(DEFAULT_SKIN)     # names exist from import time; init() applies the saved skin


# touch: nothing you press is smaller than about a fingertip
TOUCH = 44              # px, smallest height of a pressable thing


def is_dark(hex_color: str) -> bool:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return False
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 140


def darker(hex_color: str, factor: float | None = None) -> str:
    """A darker shade (pressed buttons, edges). Pale colours get only a little darker
    by default, so a pressed pale button does not turn muddy."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if factor is None:
        factor = 0.92 if (0.299 * r + 0.587 * g + 0.114 * b) > 215 else 0.85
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


_RETRO_PROP = ["굴림", "Gulim", "돋움", "Dotum"]
_RETRO_MONO = ["굴림체", "GulimChe", "돋움체", "DotumChe"]


def cancel_timers(root: tk.Misc) -> None:
    """Drop every waiting after() job of this Tk (when the main window goes away),
    so no timer runs on a destroyed window ("invalid command name ...")."""
    try:
        jobs = root.tk.splitlist(root.tk.call("after", "info"))
    except tk.TclError:
        return
    for job in jobs:
        try:
            # only the waiting event: root.after_cancel would also delete the
            # callback's Tcl command, which its own widget deletes again on destroy
            root.tk.call("after", "cancel", job)
        except tk.TclError:
            pass


def _cancel_own_timers(widget) -> None:
    """Cancel the waiting after() jobs whose callback belongs to ``widget``.

    tkinter names an after() callback "<id><function name>" and deletes it when
    its widget is destroyed, but Tcl's timer stays. Python can then give the same
    name to a new callback (ids are reused), and the old timer calls *that* one
    — seen as "<lambda>() missing 1 required positional argument: 'e'", and it
    could run a wrong button's action. So the timer goes first."""
    names = widget._tclCommands
    if not names:
        return
    names = set(names)
    try:
        jobs = widget.tk.splitlist(widget.tk.call("after", "info"))
    except tk.TclError:
        return
    for job in jobs:
        try:
            script = widget.tk.splitlist(widget.tk.call("after", "info", job))[0]
            if script in names:
                widget.tk.call("after", "cancel", job)
        except tk.TclError:
            pass


_orig_destroy = tk.Misc.destroy


def _destroy(self):
    _cancel_own_timers(self)
    _orig_destroy(self)


def guard_timers() -> None:
    """Install the fix above once (tk.Misc.destroy runs for every widget)."""
    if tk.Misc.destroy is not _destroy:
        tk.Misc.destroy = _destroy


guard_timers()


def init(root: tk.Misc, skin: str | None = None) -> None:
    """Apply the skin (the saved one when ``skin`` is None), choose fonts once,
    create cached Font objects and the ttk styles."""
    global FAMILY, FIXED, CUTE, _ROOT
    if F and _ROOT is root:
        return
    apply_skin(saved_skin() if skin is None else skin)
    from . import touchkb
    touchkb.install(root)           # tap a text box -> on-screen keyboard
    try:
        root.bind("<Destroy>", lambda e, r=root: cancel_timers(r) if e.widget is r else None, add="+")
    except tk.TclError:
        pass
    F.clear()           # a new Tk root (fonts belong to one Tk interpreter)
    _IMAGES.clear()
    _ROOT = root
    if FONT_STYLE == "cute":
        load_private_fonts()
    families = set(tkfont.families(root))
    prop = (_RETRO_PROP + _PROP) if FONT_STYLE == "retro" else _PROP
    mono = (_RETRO_MONO + _MONO) if FONT_STYLE == "retro" else _MONO
    FAMILY = _pick(prop, families, tkfont.nametofont("TkDefaultFont").actual("family"))
    FIXED = _pick(mono, families, tkfont.nametofont("TkFixedFont").actual("family"))
    CUTE = _pick(_CUTE, families, FAMILY) if FONT_STYLE == "cute" else FAMILY
    cute_w = "normal" if CUTE != FAMILY else "bold"      # Jua is already thick

    def mk(name, family, size, weight="normal"):
        if BIG and not name.startswith("c_"):
            size += 1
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
        root.option_add(f"*{cls}.relief", "raised" if RAISED else "flat")
        root.option_add(f"*{cls}.offRelief", "raised" if RAISED else "flat")
        root.option_add(f"*{cls}.overRelief", "raised" if RAISED else "flat")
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
    if RAISED:      # 레트로: raised column heads, navy selected row with white text
        style.configure("Treeview.Heading", relief="raised", borderwidth=2)
        style.map("Treeview", background=[("selected", NAVY)], foreground=[("selected", WHITE)])
        style.map("Treeview.Heading", background=[("active", darker(BTN, 0.94))], relief=[("active", "raised")])
    else:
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
    if img is None and name.startswith("mascot") and not SHOW_MASCOT:
        pass                                # this skin has no built-in mascot
    elif img is None:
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


def panel(parent, relief="raised", bd=2, bg=None, **kw) -> tk.Frame:
    """A card: flat with a thin border, or (레트로 skin) a raised 3D box.
    (``relief``/``bd`` are only used by the 레트로 skin.)"""
    bg = bg or PANEL
    if RAISED:
        kw.setdefault("highlightthickness", 0)
        return tk.Frame(parent, relief=relief, bd=bd, bg=bg, **kw)
    kw.setdefault("highlightthickness", 1)
    kw.setdefault("highlightbackground", BORDER)
    kw.setdefault("highlightcolor", BORDER)
    return tk.Frame(parent, relief="flat", bd=0, bg=bg, **kw)


def label(parent, text="", font="normal", bg=None, fg=None, **kw) -> tk.Label:
    return tk.Label(parent, text=text, font=F[font], bg=bg or parent.cget("bg"), fg=fg or BLACK, **kw)


def button(parent, text, command=None, bg=None, font="bold", width=None, **kw) -> tk.Button:
    """A button (flat, or raised 3D in the 레트로 skin). Dark colours get white text automatically."""
    bg = bg or BTN
    if bg == PANEL and not RAISED:   # old callers: a plain button, a key cap on the paper panel
        bg = BTN
    fg = kw.pop("fg", WHITE if is_dark(bg) else BLACK)
    kw.setdefault("padx", 12)
    kw.setdefault("pady", 8)         # touch: about a fingertip high
    edge = darker(bg, 0.78)          # a thin darker edge, like a printed key
    look = (dict(relief="raised", bd=3, highlightthickness=0) if RAISED else
            dict(relief="flat", bd=0, highlightthickness=1, highlightbackground=edge, highlightcolor=edge))
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground=darker(bg, 0.88),
                  activeforeground=fg, disabledforeground=CANCELED, font=F[font], cursor="hand2",
                  **look, **kw)
    if width:
        b.configure(width=width)
    return b


def mark(btn, on: bool, base=None) -> None:
    """Show a tab / filter button as chosen (dark, white text) or not (its own colour)."""
    base = base or getattr(btn, "_base_bg", None) or btn.cget("bg")
    btn._base_bg = base
    bg, fg = (NAVY, WHITE) if on else (base, WHITE if is_dark(base) else BLACK)
    edge = NAVY if on else darker(base, 0.78)
    btn.configure(bg=bg, fg=fg, activebackground=darker(bg, 0.9), activeforeground=fg,
                  relief=("sunken" if on else "raised") if RAISED else "flat",
                  highlightbackground=edge, highlightcolor=edge)


def entry(parent, width=20, var=None, justify="left", font="normal", keys=None, **kw) -> tk.Entry:
    """A text box. keys: the touch keyboard page it opens first ("123" or "han");
    by default "123" for a number box (num font, not left-aligned)."""
    kw.setdefault("bg", WHITE)
    look = (dict(relief="sunken", bd=3, highlightthickness=0) if RAISED else
            dict(relief="flat", bd=7, highlightthickness=2, highlightbackground=BORDER, highlightcolor=ACCENT))
    e = tk.Entry(parent, width=width, textvariable=var, justify=justify, font=F[font],
                 insertbackground=BLACK, **look, **kw)
    if keys is None and font.startswith("num") and justify != "left":
        keys = "123"
    if keys:
        e._touchkb = keys
    return e


def digital(parent, font="total", fg=None, **kw) -> tk.Label:
    """Display-glass box with bright digits (the big total display)."""
    return tk.Label(parent, bg=DIGITAL_BG, fg=fg or GREEN, font=F[font], anchor="e", padx=12, **kw)


def radio(parent, text, value, variable, command=None, font="button", **kw) -> tk.Radiobutton:
    """A choice that looks like a key: yellow when chosen. Touch sized."""
    kw.setdefault("padx", 10)
    kw.setdefault("pady", 8)
    bg = kw.pop("bg", BTN)
    edge = darker(bg, 0.78)
    look = (dict(bd=3, relief="raised", offrelief="raised", highlightthickness=0) if RAISED else
            dict(bd=0, highlightthickness=1, highlightbackground=edge, highlightcolor=edge))
    return tk.Radiobutton(parent, text=text, value=value, variable=variable, indicatoron=0,
                          font=F[font], bg=bg, fg=BLACK, selectcolor=SELECT,
                          activebackground=darker(bg, 0.9), cursor="hand2", command=command,
                          **look, **kw)


def head_line(parent, **pack) -> tk.Frame:
    """The line under a bar (a thick accent stripe, or a thin grey line in 깔끔)."""
    line = tk.Frame(parent, bg=HEAD_LINE, height=HEAD_LINE_H)
    pack.setdefault("fill", "x")
    line.pack(**pack)
    return line


def titlebar(win, title, on_close, bg=None, fg=None) -> tk.Frame:
    """The app's own title bar for a pop-up window (no Windows title bar at all):
    title on the left, a big ✕ for a finger on the right; drag the bar to move."""
    bg = bg or HEAD_BG
    fg = fg or (WHITE if is_dark(bg) else HEAD_FG)
    try:
        win.overrideredirect(True)
    except tk.TclError:
        pass
    win.configure(highlightthickness=1 if not is_dark(bg) else 2, highlightbackground=OUTLINE,
                  highlightcolor=OUTLINE)
    bar = tk.Frame(win, bg=bg)
    bar.pack(side="top", fill="x")
    if not is_dark(bg):                       # a light bar: a thin line keeps it apart from the body
        tk.Frame(win, bg=HEAD_LINE, height=1).pack(side="top", fill="x")
    close = tk.Button(bar, text="✕", command=on_close, bg=bg, fg=fg if is_dark(bg) else HEAD_SUB,
                      activebackground=DANGER, activeforeground=WHITE, relief="flat", bd=0,
                      highlightthickness=0, font=F["title"], width=3, cursor="hand2")
    close.pack(side="right", fill="y")
    lbl = tk.Label(bar, text=title, bg=bg, fg=fg, font=F["title"], anchor="w", padx=14 if not is_dark(bg) else 12,
                   pady=10 if not is_dark(bg) else 8)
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
    fr = (tk.Frame(parent, bg=WHITE, relief="sunken", bd=2, highlightthickness=0) if RAISED else
          tk.Frame(parent, bg=WHITE, relief="flat", bd=0, highlightthickness=1,
                   highlightbackground=BORDER, highlightcolor=BORDER))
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


def monitors(win) -> list[tuple[int, int, int, int]]:
    """(left, top, right, bottom) of every monitor; the main one first.
    Windows: EnumDisplayMonitors + GetMonitorInfoW (MONITORINFOF_PRIMARY = 1).
    Elsewhere: one screen. Never raises."""
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class _MonitorInfo(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            user32 = ctypes.windll.user32
            user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
            found = []
            Proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                      ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

            def each(hmon, hdc, rect, data):
                info = _MonitorInfo()
                info.cbSize = ctypes.sizeof(_MonitorInfo)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    r = info.rcMonitor
                    found.append((bool(info.dwFlags & 1), (r.left, r.top, r.right, r.bottom)))
                return True
            cb = Proc(each)
            user32.EnumDisplayMonitors(None, None, cb, 0)
            if found:
                found.sort(key=lambda m: not m[0])
                return [r for _, r in found]
        except Exception:
            pass
    return [(0, 0, sw, sh)]
