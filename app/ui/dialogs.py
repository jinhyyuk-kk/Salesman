"""The app's own dialog windows, drawn with plain Tk in the retro look —
no Windows message boxes or file windows anywhere (see filepick.py for files).

Message boxes: info / warn / error / yesno. Small modal windows for typing a
value or choosing an option."""
from __future__ import annotations

import tkinter as tk

from . import retro

TITLE = "매출 전표기"

def _kind(kind):
    """kind -> (badge colour, badge text, title bar colour) in the current skin.
    A light header (깔끔): every box has the same white bar; only the badge tells."""
    head = retro.HEAD_BG
    return {"info": (retro.PRIMARY, "i", head),
            "warn": (retro.WARN_BADGE, "!", head),
            "error": (retro.DANGER, "×", retro.ERROR_BAR if retro.is_dark(head) else head),
            "ask": (retro.PRIMARY, "?", head)}[kind]


def _parent(parent):
    """The window to open over. A window that is already closed (e.g. the pay
    window, while its 판매 완료 was still running) falls back to the main window."""
    if parent is not None:
        try:
            if parent.winfo_exists():
                return parent
        except tk.TclError:
            pass
        try:
            return parent._root()
        except (tk.TclError, AttributeError):
            pass
    return tk._get_default_root("dialog")


class _Modal(tk.Toplevel):
    """A pop-up window drawn completely by the app: its own title bar (no Windows
    title bar), a big ✕, buttons sized for a finger."""
    def __init__(self, parent, title, bar=None):
        parent = _parent(parent)
        super().__init__(parent)
        self.title(title)
        self.configure(bg=retro.PANEL)
        self.resizable(False, False)
        retro.titlebar(self, title, lambda: self.cancel(), bg=bar)
        try:       # a hidden window (e.g. during login) would hide its transient too
            if parent.winfo_toplevel().winfo_viewable():
                self.transient(parent.winfo_toplevel())
        except tk.TclError:
            pass
        self.result = None
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda e: self.cancel())

    def run(self, below=None):
        """Show modally. ``below``: a widget to open just under (else centred)."""
        self.update_idletasks()
        top = self.master.winfo_toplevel()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        if below is not None:
            x = below.winfo_rootx()
            y = below.winfo_rooty() + below.winfo_height() + 2
        elif top.winfo_viewable():
            x = top.winfo_rootx() + (top.winfo_width() - w) // 2
            y = top.winfo_rooty() + (top.winfo_height() - h) // 3
        else:                          # parent hidden: middle of the screen
            x = (self.winfo_screenwidth() - w) // 2
            y = (self.winfo_screenheight() - h) // 3
        bottom = retro.work_area(self, x + w // 2, y)[3]
        if below is not None and y + h > bottom - 4:   # no room under the button
            above = below.winfo_rooty() - h - 2
            if above >= retro.work_area(self, x + w // 2, above)[1]:
                y = above                              # open above it ...
        x, y = retro.fit_inside(self, x, y, w, h)      # ... and never under the taskbar
        self.geometry(f"+{x}+{y}")
        self.deiconify()
        retro.keep_on_screen(self)     # grows later (e.g. set choices)? stay on screen
        self.lift()
        try:
            self.attributes("-topmost", True)    # never hidden behind the full-screen window
        except tk.TclError:
            pass
        try:
            self.grab_set()
        except tk.TclError:
            pass
        retro.force_focus(getattr(self, "first_focus", None) or self)
        self.wait_window()
        return self.result

    def cancel(self):
        self.result = None
        self.destroy()


def message(kind, msg, parent=None, buttons=(("확인", True),), default=True, cancel=None):
    """A message box in the app's own look. Returns the value of the pressed button."""
    color, badge, bar = _kind(kind)
    d = _Modal(parent, TITLE, bar=bar)
    d.result = cancel
    body = tk.Frame(d, bg=retro.PANEL)
    body.pack(padx=18, pady=(14, 8))
    if kind in ("info", "ask") and not retro.is_dark(retro.HEAD_BG):
        pass                                   # 깔끔: just the words, no picture or badge
    elif kind in ("info", "ask") and retro.image("mascot_small.png") is not None:
        retro.mascot(body, "mascot_small.png", bg=retro.PANEL).pack(side="left", anchor="n", padx=(0, 12))
    else:
        c = tk.Canvas(body, width=44, height=44, bg=retro.PANEL, highlightthickness=0)
        c.create_oval(3, 3, 41, 41, fill=color, outline=color, width=1)
        c.create_text(22, 22, text=badge, fill=retro.WHITE, font=retro.F["big"])
        c.pack(side="left", anchor="n", padx=(0, 14))
    d.msg_lbl = tk.Label(body, text=str(msg), bg=retro.PANEL, fg=retro.BLACK, font=retro.F["button"],
                         justify="left", wraplength=440, anchor="w")
    d.msg_lbl.pack(side="left", fill="x")
    row = tk.Frame(d, bg=retro.PANEL)
    row.pack(pady=(4, 14))

    def press(value):
        d.result = value
        d.destroy()
    d.buttons = {}
    for text, value in buttons:
        b = retro.button(row, text, lambda v=value: press(v), width=8, font="button", pady=10,
                         bg=retro.PRIMARY if value == default else retro.PANEL)
        b.pack(side="left", padx=6)
        d.buttons[text] = b
    d.bind("<Return>", lambda e: press(default))
    d.bind("<KP_Enter>", lambda e: press(default))
    return d.run()


NOTICE_MS = 2000        # the "판매 완료" notice closes by itself after this many ms


def toast(msg, parent=None, ms=NOTICE_MS):
    """A notice over the window that closes by itself (no button, no waiting).
    It does not take the keyboard, so the next order can be typed right away.
    The first line is shown big. A click closes it early. Returns the frame."""
    root = _parent(parent).winfo_toplevel()
    old = getattr(root, "_toast", None)
    if old is not None:
        try:
            old.destroy()
        except tk.TclError:
            pass
    first, _, rest = str(msg).partition("\n")
    plain = not retro.is_dark(retro.HEAD_BG)          # 깔끔: a white card with a thin edge
    edge = retro.OUTLINE if plain else retro.ACCENT
    f = tk.Frame(root, bg=retro.WHITE, padx=28 if plain else 24, pady=20 if plain else 16,
                 highlightthickness=1 if plain else 3, highlightbackground=edge, highlightcolor=edge)
    retro.mascot(f, "mascot_cheer.png", sub=2).pack(side="left", padx=(0, 14))      # 전표콩 cheering
    text = tk.Frame(f, bg=retro.WHITE)
    text.pack(side="left")
    tk.Label(text, text=first, bg=retro.WHITE, fg=retro.AMBER, font=retro.F["big"]).pack()
    if rest.strip():
        tk.Label(text, text=rest.strip("\n"), bg=retro.WHITE, fg=retro.BLACK, font=retro.F["button"],
                 justify="center").pack(pady=(8, 0))
    f.place(relx=0.5, rely=0.42, anchor="center")
    f.lift()
    root._toast = f
    f.msg = str(msg)

    def close(e=None):
        try:
            if f.winfo_exists():
                f.destroy()
        except tk.TclError:
            pass
        if getattr(root, "_toast", None) is f:
            root._toast = None
    for w in (f, *f.winfo_children(), *text.winfo_children()):
        w.bind("<Button-1>", close)
    f.after(ms, close)
    return f


def info(msg, parent=None):
    message("info", msg, parent)


def warn(msg, parent=None):
    message("warn", msg, parent)


def error(msg, parent=None):
    message("error", msg, parent)


def yesno(msg, parent=None) -> bool:
    """예 / 아니요. Enter = 예, Esc or closing = 아니요."""
    return bool(message("ask", msg, parent, buttons=(("예", True), ("아니요", False)),
                        default=True, cancel=False))


def ask_text(parent, prompt, title=TITLE, show=None, initial="", width=24, touch=None):
    """Type a value. Returns the text or None when canceled.
    touch (default: on for a password, show="*"): on-screen keys for a finger."""
    d = _Modal(parent, title)
    retro.label(d, prompt, font="bold", bg=retro.PANEL, justify="left").pack(padx=16, pady=(14, 6), anchor="w")
    var = tk.StringVar(value=initial)
    e = retro.entry(d, width=width, var=var, font="num", show=show or "")
    e.pack(padx=16, pady=4)
    e.select_range(0, "end")

    def ok(_=None):
        d.result = var.get()
        d.destroy()
    touch = bool(show) if touch is None else touch
    row = tk.Frame(d, bg=retro.PANEL)
    row.pack(pady=(8, 12))
    if not touch:                     # the touch keys have their own 확인
        retro.button(row, "확인", ok, width=8).pack(side="left", padx=6)
    retro.button(row, "취소", d.cancel, width=8).pack(side="left", padx=6)
    e.bind("<Return>", ok)
    if touch:
        from .touchpad import TouchPad
        pad = TouchPad(d, on_enter=ok)
        pad.pack(before=row, padx=16, pady=(6, 0))
        pad.attach(e)
    else:
        from . import touchkb
        d.after(150, lambda: d.winfo_exists() and touchkb.show(e))
    d.first_focus = e
    return d.run()


def ask_login(parent, prompt, title=TITLE):
    """아이디 + 비밀번호 in one window. Returns (id, password) or None when canceled.
    Enter in 아이디 goes to 비밀번호; Enter in 비밀번호 = 확인."""
    d = _Modal(parent, title)
    retro.label(d, prompt, font="bold", bg=retro.PANEL, justify="left").pack(padx=16, pady=(14, 6), anchor="w")
    grid = tk.Frame(d, bg=retro.PANEL)
    grid.pack(padx=16, pady=4)
    id_var, pw_var = tk.StringVar(), tk.StringVar()
    retro.label(grid, "아이디", bg=retro.PANEL).grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
    e_id = retro.entry(grid, width=20, var=id_var, font="num")
    e_id.grid(row=0, column=1, pady=3)
    retro.label(grid, "비밀번호", bg=retro.PANEL).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
    e_pw = retro.entry(grid, width=20, var=pw_var, font="num", show="*")
    e_pw.grid(row=1, column=1, pady=3)
    d.id_entry, d.pw_entry = e_id, e_pw

    def ok(_=None):
        if not id_var.get().strip():
            e_id.focus_set()
            return
        if not pw_var.get():
            e_pw.focus_set()
            return
        d.result = (id_var.get().strip(), pw_var.get())
        d.destroy()
    from .touchpad import TouchPad

    def pad_enter():
        if d.focus_get() is e_id and not pw_var.get():
            e_pw.focus_set()
        else:
            ok()
    pad = TouchPad(d, on_enter=pad_enter, page="abc")       # a finger is enough (no keyboard)
    pad.pack(padx=16, pady=(6, 0))
    pad.attach(e_id)
    pad.attach(e_pw)
    d.pad = pad
    row = tk.Frame(d, bg=retro.PANEL)
    row.pack(pady=(8, 12))
    retro.button(row, "취소", d.cancel, width=8).pack(side="left", padx=6)
    e_id.bind("<Return>", lambda e: e_pw.focus_set())
    e_pw.bind("<Return>", ok)
    d.first_focus = e_id
    return d.run()


def choose(parent, prompt, options, title=TITLE):
    """options: list of (key, label). Returns the chosen key or None."""
    d = _Modal(parent, title)
    retro.label(d, prompt, font="bold", bg=retro.PANEL).pack(padx=16, pady=(14, 8))
    row = tk.Frame(d, bg=retro.PANEL)
    row.pack(padx=12, pady=(0, 6))

    def pick(k):
        d.result = k
        d.destroy()
    for k, text in options:
        retro.button(row, text, lambda k=k: pick(k), width=10).pack(side="left", padx=5)
    retro.button(d, "취소", d.cancel, width=8, font="normal").pack(pady=(4, 12))
    return d.run()


def choose_set_menu(parent, title, slots, below=None):
    """Pick the menus of a set (e.g. which drink).

    slots: [(qty, [(product_id, name, price), ...]), ...] — a slot with one
    option is fixed and only shown; a slot with several is a choice.
    Returns a tuple with the chosen product id per slot, or None if canceled.
    The first option of every choice is selected already, so Enter is enough.
    """
    d = _Modal(parent, title)
    retro.label(d, title, font="title", bg=retro.PANEL).pack(padx=14, pady=(10, 2), anchor="w")
    retro.label(d, "고를 메뉴를 누르고 [담기]를 눌러 주세요.", bg=retro.PANEL,
                fg=retro.GREY_TEXT).pack(padx=14, anchor="w")
    vars_ = []
    n_choice = 0
    for qty, options in slots:
        box = tk.Frame(d, bg=retro.PANEL, relief="flat", bd=2)
        box.pack(fill="x", padx=12, pady=4)
        var = tk.IntVar(value=options[0][0])
        vars_.append(var)
        if len(options) == 1:
            retro.label(box, f"✔ {options[0][1]} ×{qty}  (기본으로 들어가요)", bg=retro.PANEL,
                        font="bold").pack(side="left", padx=8, pady=4)
            continue
        n_choice += 1
        retro.label(box, f"고르기 {n_choice} (×{qty})", bg=retro.PANEL, font="bold",
                    fg=retro.NAVY).pack(anchor="w", padx=8, pady=(4, 2))
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=6, pady=(0, 6))
        for i, (pid, name, price) in enumerate(options):
            retro.radio(row, f"{name}\n{price:,}원", pid, var, width=10, padx=4, bg=retro.WHITE
                        ).grid(row=i // 4, column=i % 4, padx=2, pady=2, sticky="nsew")

    def ok(_=None):
        d.result = tuple(v.get() for v in vars_)
        d.destroy()
    btns = tk.Frame(d, bg=retro.PANEL)
    btns.pack(fill="x", padx=12, pady=(6, 10))
    retro.button(btns, "담기 (Enter)", ok, bg=retro.PRIMARY, font="button", width=12).pack(side="left", padx=4)
    retro.button(btns, "취소 (Esc)", d.cancel, width=10).pack(side="right", padx=4)
    d.bind("<Return>", ok)
    d.bind("<KP_Enter>", ok)
    d.ok = ok                      # tests / screenshots
    # take the keyboard so Enter / Esc work right away (without a click first)
    d.after(30, lambda: d.winfo_exists() and retro.force_focus(d))
    return d.run(below=below)


def assign_keys(items, preferred, taken=()):
    """Number keys 1-9 for items. ``preferred``: {item: digit} (e.g. the number
    the product already has on the Sell screen); clashes and missing ones get
    the smallest free digit. Returns {item: digit} (items past 9 get none)."""
    used = set(taken)
    out = {}
    for it in items:
        d = preferred.get(it)
        if d and d not in used and 1 <= d <= 9:
            out[it] = d
            used.add(d)
    for it in items:
        if it in out:
            continue
        free = next((d for d in range(1, 10) if d not in used), None)
        if free is None:
            break
        out[it] = free
        used.add(free)
    return out


def choose_set_group(parent, sets, quick_keys=None, below=None, title="[세트] 세트 메뉴"):
    """One button for all sets: ① pick the set (e.g. 떡볶이 / 김밥) with the
    same number key the item has on the Sell screen, ② pick the drink the same
    way; the final price shows as soon as the set is picked.

    sets: [{"id", "name", "price", "main": product id or None,
            "slots": [(qty, [(pid, name, price), ...]), ...],
            "labels": {slot index: "음료 고르기"} (optional)}, ...]
    quick_keys: {product id: number on the Sell screen}
    Returns (set_id, choices) or None when canceled.
    """
    quick_keys = quick_keys or {}
    d = _Modal(parent, title)
    retro.label(d, title, font="title", bg=retro.PANEL).pack(padx=14, pady=(10, 2), anchor="w")
    retro.label(d, "숫자 키나 버튼으로 고르고 Enter 를 누르면 담겨요.", bg=retro.PANEL,
                fg=retro.GREY_TEXT).pack(padx=14, anchor="w")

    set_by_id = {s["id"]: s for s in sets}
    set_keys = assign_keys([s["id"] for s in sets],
                           {s["id"]: quick_keys.get(s["main"]) for s in sets if s.get("main")})
    state = {"set": None, "picks": {}, "opt_keys": {}}   # opt_keys: digit -> (slot index, pid)

    box1 = tk.Frame(d, bg=retro.PANEL, relief="flat", bd=2)
    box1.pack(fill="x", padx=12, pady=4)
    retro.label(box1, "① 어떤 세트?", bg=retro.PANEL, font="bold", fg=retro.NAVY).pack(anchor="w", padx=8, pady=(4, 2))
    row1 = tk.Frame(box1, bg=retro.PANEL)
    row1.pack(fill="x", padx=6, pady=(0, 6))
    set_var = tk.IntVar(value=0)
    for i, s in enumerate(sets):
        k = set_keys.get(s["id"])
        text = (f"{k}. " if k else "") + f"{s['name']}\n{s['price']:,}원"
        color = retro.WARM_BG
        retro.radio(row1, text, s["id"], set_var, width=14, padx=4, bg=color,
                    command=lambda sid=s["id"]: pick_set(sid)
                    ).grid(row=i // 3, column=i % 3, padx=2, pady=2, sticky="nsew")

    box2 = tk.Frame(d, bg=retro.PANEL, relief="flat", bd=2)
    box2.pack(fill="x", padx=12, pady=4)

    final = tk.Frame(d, bg=retro.DIGITAL_BG, relief="flat", bd=4)
    final.pack(fill="x", padx=12, pady=(6, 2))
    tk.Label(final, text="최종 가격", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["bold"]).pack(side="left", padx=8)
    price_lbl = retro.digital(final, font="change", text="-")
    price_lbl.pack(side="right", fill="x", expand=True)
    what_lbl = retro.label(d, "", bg=retro.PANEL, font="bold", justify="left", wraplength=460)
    what_lbl.pack(fill="x", padx=14, pady=(2, 0))

    def choice_slots(s):
        return [(i, qty, opts) for i, (qty, opts) in enumerate(s["slots"]) if len(opts) > 1]

    def render_options():
        for w in box2.winfo_children():
            w.destroy()
        s = set_by_id.get(state["set"])
        state["opt_keys"] = {}
        if s is None:
            retro.label(box2, "② 고르기  (먼저 세트를 골라 주세요)", bg=retro.PANEL, font="bold",
                        fg=retro.GREY_TEXT).pack(anchor="w", padx=8, pady=6)
            return
        fixed = [f"{opts[0][1]} ×{qty}" for qty, opts in s["slots"] if len(opts) == 1]
        if fixed:
            retro.label(box2, "들어가는 것: " + ", ".join(fixed), bg=retro.PANEL,
                        font="normal").pack(anchor="w", padx=8, pady=(4, 0))
        slots = choice_slots(s)
        if not slots:
            retro.label(box2, "② 고를 메뉴가 없는 세트예요.", bg=retro.PANEL, font="bold",
                        fg=retro.GREY_TEXT).pack(anchor="w", padx=8, pady=6)
            return
        taken = set(set_keys.values())
        for n, (si, qty, opts) in enumerate(slots, start=1):
            label = "② " + slot_label(s, si) + (f" {n}" if len(slots) > 1 else "")
            retro.label(box2, f"{label} (×{qty})", bg=retro.PANEL, font="bold",
                        fg=retro.NAVY).pack(anchor="w", padx=8, pady=(4, 2))
            row = tk.Frame(box2, bg=retro.PANEL)
            row.pack(fill="x", padx=6, pady=(0, 6))
            keys = assign_keys([o[0] for o in opts], {o[0]: quick_keys.get(o[0]) for o in opts}, taken)
            taken |= set(keys.values())
            var = tk.IntVar(value=state["picks"].get(si, 0))
            for j, (pid, name, price) in enumerate(opts):
                k = keys.get(pid)
                if k:
                    state["opt_keys"][k] = (si, pid)
                retro.radio(row, (f"{k}. " if k else "") + f"{name}\n{price:,}원", pid, var, width=12,
                            padx=4, bg=retro.WHITE, command=lambda si=si, pid=pid: pick_option(si, pid)
                            ).grid(row=j // 4, column=j % 4, padx=2, pady=2, sticky="nsew")
            state.setdefault("vars", {})[si] = var

    def slot_label(s, si):
        return (s.get("labels") or {}).get(si, "메뉴 고르기")

    def missing():
        s = set_by_id.get(state["set"])
        if s is None:
            return ["세트"]
        return [opts for i, _, opts in choice_slots(s) if state["picks"].get(i) is None]

    def render_price(warn=False):
        s = set_by_id.get(state["set"])
        if s is None:
            price_lbl.configure(text="-", fg=retro.GREEN)
            what_lbl.configure(text="세트를 골라 주세요." if warn else "", fg=retro.ERROR_FG)
            return
        price_lbl.configure(text=f"{s['price']:,}원", fg=retro.GREEN)
        names = []
        for i, (qty, opts) in enumerate(s["slots"]):
            if len(opts) == 1:
                names.append(opts[0][1])
            else:
                pid = state["picks"].get(i)
                names.append(next((o[1] for o in opts if o[0] == pid), "?"))
        text = s["name"] + " = " + " + ".join(names)
        need = [slot_label(s, i).replace(" 고르기", "") for i, _, _ in choice_slots(s)
                if state["picks"].get(i) is None]
        if need:
            text += f"\n{', '.join(dict.fromkeys(need))}를 골라 주세요."
            what_lbl.configure(text=text, fg=retro.ERROR_FG if warn else retro.BLACK)
        else:
            what_lbl.configure(text=text + "\nEnter 를 누르면 담겨요.", fg=retro.BLACK)

    def pick_set(sid):
        if state["set"] != sid:
            state["set"] = sid
            old = state["picks"]
            s = set_by_id[sid]
            # keep the drink when switching 떡볶이 <-> 김밥 if the new set has it too
            state["picks"] = {i: old[i] for i, _, opts in choice_slots(s)
                              if i in old and any(o[0] == old[i] for o in opts)}
            state.pop("vars", None)
        set_var.set(sid)
        render_options()
        render_price()

    def pick_option(si, pid):
        state["picks"][si] = pid
        var = state.get("vars", {}).get(si)
        if var is not None:
            var.set(pid)
        render_price()

    def ok(_=None):
        if missing():
            render_price(warn=True)
            return
        s = set_by_id[state["set"]]
        choices = tuple(opts[0][0] if len(opts) == 1 else state["picks"][i]
                        for i, (qty, opts) in enumerate(s["slots"]))
        d.result = (s["id"], choices)
        d.destroy()

    def key(event):
        ch = event.char or ""
        if not ch.isdigit():                  # number pad / generated events: use the key name
            ch = (event.keysym or "").replace("KP_", "")
        if len(ch) != 1 or not ch.isdigit():
            return None
        n = int(ch)
        sid = next((sid for sid, k in set_keys.items() if k == n), None)
        if sid is not None:
            pick_set(sid)
        elif n in state["opt_keys"]:
            pick_option(*state["opt_keys"][n])
        return "break"

    btns = tk.Frame(d, bg=retro.PANEL)
    btns.pack(fill="x", padx=12, pady=(6, 10))
    retro.button(btns, "담기 (Enter)", ok, bg=retro.PRIMARY, font="button", width=12).pack(side="left", padx=4)
    retro.button(btns, "취소 (Esc)", d.cancel, width=10).pack(side="right", padx=4)
    d.bind("<Return>", ok)
    d.bind("<KP_Enter>", ok)
    d.bind("<Key>", key)
    d.pick_set, d.pick_option, d.ok, d.key = pick_set, pick_option, ok, key   # tests / screenshots
    if len(sets) == 1:
        pick_set(sets[0]["id"])
    else:
        render_options()
        render_price()
    d.after(30, lambda: d.winfo_exists() and retro.force_focus(d))
    return d.run(below=below)
