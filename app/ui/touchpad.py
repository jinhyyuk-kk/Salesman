"""On-screen keys for typing a password with a finger (touch screen, no keyboard).

TouchPad types into the entry that last had the focus (attach() each entry).
Two pages: numbers (default) and letters (with a 대문자 key). A real keyboard
keeps working as before. The keys never take the focus, so the cursor stays in
the entry."""
from __future__ import annotations

import tkinter as tk

from . import retro

NUM_ROWS = (("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"))
ABC_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")


class TouchPad(tk.Frame):
    def __init__(self, parent, on_enter=None, bg=None, enter_text="확인", page="123",
                 upper=False, letters=True):
        """page: "123" or "abc" first; upper: capital letters first;
        letters=False: numbers only (no ABC key)."""
        bg = bg or retro.PANEL
        super().__init__(parent, bg=bg)
        self.on_enter = on_enter
        self.enter_text = enter_text
        self.bg = bg
        self.target: tk.Entry | None = None
        self.letters = letters
        self.page = page if letters else "123"
        self.upper = upper
        self.keys: dict[str, tk.Button] = {}     # text typed -> button (for tests)
        self.body = None
        self._build()

    # ------------------------------------------------------------- entries
    def attach(self, entry: tk.Entry) -> tk.Entry:
        """Keys type into ``entry`` when it has the focus (the first one by default)."""
        if self.target is None:
            self.target = entry
        entry._touchkb = "skip"            # keys are right here: no pop-up keyboard
        entry.bind("<FocusIn>", lambda e, w=entry: self._set_target(w), add="+")
        return entry

    def _set_target(self, w):
        self.target = w

    def _alive(self) -> tk.Entry | None:
        try:
            if self.target is not None and self.target.winfo_exists():
                return self.target
        except tk.TclError:
            pass
        return None

    def type(self, ch: str) -> None:
        e = self._alive()
        if e is None:
            return
        if e.selection_present():
            e.delete("sel.first", "sel.last")
        e.insert("insert", ch)
        e.focus_set()

    def backspace(self) -> None:
        e = self._alive()
        if e is None:
            return
        if e.selection_present():
            e.delete("sel.first", "sel.last")
        else:
            i = e.index("insert")
            if i > 0:
                e.delete(i - 1)
        e.focus_set()

    def clear(self) -> None:
        e = self._alive()
        if e is not None:
            e.delete(0, "end")
            e.focus_set()

    def enter(self) -> None:
        if self.on_enter:
            self.on_enter()

    # --------------------------------------------------------------- keys
    def _key(self, parent, text, cmd, bg=None, w=3, font="c_label"):
        b = retro.button(parent, text, cmd, bg=bg or retro.BTN, font=font, width=w, padx=4, pady=6,
                         takefocus=0)
        return b

    def _build(self):
        if self.body is not None:
            self.body.destroy()
        self.keys = {}
        body = self.body = tk.Frame(self, bg=self.bg)
        body.pack()
        if self.page == "123":
            for r, row in enumerate(NUM_ROWS):
                for c, ch in enumerate(row):
                    b = self._key(body, ch, lambda ch=ch: self.type(ch), w=4, font="c_mid")
                    b.grid(row=r, column=c, padx=2, pady=2, sticky="nsew")
                    self.keys[ch] = b
            if self.letters:
                self._key(body, "ABC", self.toggle_page, bg=retro.INFO_BG, w=4).grid(
                    row=3, column=0, padx=2, pady=2, sticky="nsew")
            b = self._key(body, "0", lambda: self.type("0"), w=4, font="c_mid")
            b.grid(row=3, column=1, padx=2, pady=2, sticky="nsew")
            self.keys["0"] = b
            self._key(body, "← 지우기", self.backspace, bg=retro.WARN_BG, w=6, font="bold").grid(
                row=3, column=2, padx=2, pady=2, sticky="nsew")
            if self.letters:
                self._key(body, "모두 지우기", self.clear, w=6, font="bold").grid(
                    row=4, column=0, columnspan=1, padx=2, pady=2, sticky="nsew")
                self._key(body, self.enter_text, self.enter, bg=retro.PRIMARY, w=8, font="button").grid(
                    row=4, column=1, columnspan=2, padx=2, pady=2, sticky="nsew")
            else:              # numbers only: 모두 지우기 takes the ABC place, the big key the whole row
                self._key(body, "모두 지우기", self.clear, w=4, font="bold").grid(
                    row=3, column=0, padx=2, pady=2, sticky="nsew")
                self._key(body, self.enter_text, self.enter, bg=retro.PRIMARY, w=8, font="button").grid(
                    row=4, column=0, columnspan=3, padx=2, pady=2, sticky="nsew")
        else:
            for r, row in enumerate(ABC_ROWS):
                line = tk.Frame(body, bg=self.bg)
                line.pack(pady=1)
                for ch in row:
                    ch = ch.upper() if self.upper else ch
                    b = self._key(line, ch, lambda ch=ch: self.type(ch), w=2)
                    b.pack(side="left", padx=1)
                    self.keys[ch] = b
            last = tk.Frame(body, bg=self.bg)
            last.pack(pady=(3, 0))
            self._key(last, "123", self.toggle_page, bg=retro.INFO_BG, w=4).pack(side="left", padx=1)
            self._key(last, "대문자" if not self.upper else "소문자", self.toggle_upper,
                      bg=retro.OK_BG, w=5, font="bold").pack(side="left", padx=1)
            self._key(last, "← 지우기", self.backspace, bg=retro.WARN_BG, w=6, font="bold").pack(side="left", padx=1)
            self._key(last, self.enter_text, self.enter, bg=retro.PRIMARY, w=6, font="button").pack(
                side="left", padx=1)

    def toggle_page(self):
        self.page = "abc" if self.page == "123" else "123"
        self._build()

    def toggle_upper(self):
        self.upper = not self.upper
        self._build()
