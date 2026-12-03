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

    def run(self):
        self.update_idletasks()
        top = self.master.winfo_toplevel()
        x = top.winfo_rootx() + (top.winfo_width() - self.winfo_width()) // 2
        y = top.winfo_rooty() + (top.winfo_height() - self.winfo_height()) // 3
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
