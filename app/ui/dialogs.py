"""Simple dialogs. Standard ``messagebox`` for short messages; small custom
modal windows (Korean buttons) for typing a value or choosing an option."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from . import retro

TITLE = "매출 전표기"


def info(msg, parent=None):
    messagebox.showinfo(TITLE, msg, parent=parent)


def warn(msg, parent=None):
    messagebox.showwarning(TITLE, msg, parent=parent)


def error(msg, parent=None):
    messagebox.showerror(TITLE, msg, parent=parent)


def yesno(msg, parent=None) -> bool:
    return bool(messagebox.askyesno(TITLE, msg, parent=parent))


class _Modal(tk.Toplevel):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=retro.PANEL)
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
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
        else:
            x = top.winfo_rootx() + (top.winfo_width() - w) // 2
            y = top.winfo_rooty() + (top.winfo_height() - h) // 3
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = min(max(0, x), max(0, sw - w - 4))
        if y + h > sh - 40:            # no room under the button: open above it
            y = (below.winfo_rooty() - h - 2) if below is not None else sh - h - 40
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.wait_window()
        return self.result

    def cancel(self):
        self.result = None
        self.destroy()


def ask_text(parent, prompt, title=TITLE, show=None, initial="", width=24):
    """Type a value. Returns the text or None when canceled."""
    d = _Modal(parent, title)
    retro.label(d, prompt, font="bold", bg=retro.PANEL, justify="left").pack(padx=16, pady=(14, 6), anchor="w")
    var = tk.StringVar(value=initial)
    e = retro.entry(d, width=width, var=var, font="num", show=show or "")
    e.pack(padx=16, pady=4)
    e.select_range(0, "end")

    def ok(_=None):
        d.result = var.get()
        d.destroy()
    row = tk.Frame(d, bg=retro.PANEL)
    row.pack(pady=(8, 12))
    retro.button(row, "확인", ok, width=8).pack(side="left", padx=6)
    retro.button(row, "취소", d.cancel, width=8).pack(side="left", padx=6)
    e.bind("<Return>", ok)
    e.focus_set()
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
        box = tk.Frame(d, bg=retro.PANEL, relief="groove", bd=2)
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
            color = "#FFFFFF"
            tk.Radiobutton(row, text=f"{name}\n{price:,}원", value=pid, variable=var, indicatoron=0,
                           bd=3, width=10, font=retro.F["button"], bg=color, selectcolor="#9FC5FF",
                           activebackground=retro.darker(color), padx=4, pady=4
                           ).grid(row=i // 4, column=i % 4, padx=2, pady=2, sticky="nsew")

    def ok(_=None):
        d.result = tuple(v.get() for v in vars_)
        d.destroy()
    btns = tk.Frame(d, bg=retro.PANEL)
    btns.pack(fill="x", padx=12, pady=(6, 10))
    retro.button(btns, "담기 (Enter)", ok, bg="#FFD24D", font="button", width=12).pack(side="left", padx=4)
    retro.button(btns, "취소 (Esc)", d.cancel, width=10).pack(side="right", padx=4)
    d.bind("<Return>", ok)
    d.bind("<KP_Enter>", ok)
    # take the keyboard so Enter / Esc work right away (without a click first)
    d.after(30, lambda: d.winfo_exists() and d.focus_force())
    return d.run(below=below)
