"""할인 — take some won or some percent off the whole order.

Opened from the Sell screen ([할인] / F6) and from the pay window. The amount
is worked out with models.discount_amount (integer won; percent rounds down),
the same function the cart and the saved slip use.
"""
from __future__ import annotations

import tkinter as tk

from .. import models
from . import dialogs, retro

QUICK = (("pct", 10), ("pct", 20), ("pct", 50), ("won", 500), ("won", 1000))
REMOVE = ("remove", 0)


class DiscountDialog(dialogs._Modal):
    def __init__(self, parent, subtotal: int, current=None):
        super().__init__(parent, "할인")
        self.subtotal = int(subtotal)
        self.result = None
        kind, value = current if current else ("won", 0)
        self.kind = tk.StringVar(value=kind)
        self.value = tk.StringVar(value=str(value) if value else "")

        tk.Label(self, text=" 할인", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["title"],
                 anchor="w").pack(fill="x")
        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(padx=16, pady=10, fill="x")
        retro.label(body, f"할인 전 합계  {retro.won(self.subtotal)}", font="button").pack(anchor="w")

        row = tk.Frame(body, bg=retro.PANEL)
        row.pack(fill="x", pady=(10, 4))
        for value, text in (("won", "원 빼기"), ("pct", "% 빼기")):
            tk.Radiobutton(row, text=text, value=value, variable=self.kind, indicatoron=0, bd=0,
                           font=retro.F["bold"], bg=retro.BTN, selectcolor=retro.SELECT, padx=14, pady=4,
                           activebackground=retro.darker(retro.BTN, 0.9),
                           command=self.refresh).pack(side="left", padx=(0, 4))
        self.entry = retro.entry(row, width=10, var=self.value, justify="right", font="num_bold")
        self.entry.pack(side="left", padx=8, ipady=2)
        self.unit = retro.label(row, "원", font="bold")
        self.unit.pack(side="left")

        quick = tk.Frame(body, bg=retro.PANEL)
        quick.pack(fill="x", pady=4)
        for spec in QUICK:
            retro.button(quick, models.discount_text(spec).replace(" 할인", ""), lambda s=spec: self.pick(s),
                         padx=10).pack(side="left", padx=(0, 4))

        box = tk.Frame(body, bg=retro.DIGITAL_BG)
        box.pack(fill="x", pady=(10, 0))
        self.cut_lbl = tk.Label(box, text="", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["bold"])
        self.cut_lbl.pack(side="left", padx=10)
        self.after_lbl = retro.digital(box, font="change", fg=retro.GREEN, text="")
        self.after_lbl.pack(side="right", fill="x", expand=True)
        self.note = retro.label(body, "", font="bold", fg=retro.ERROR_FG)
        self.note.pack(anchor="w", pady=(4, 0))

        btns = tk.Frame(self, bg=retro.PANEL)
        btns.pack(pady=(0, 12))
        retro.button(btns, "할인 넣기", self.ok, width=10, bg=retro.PRIMARY, font="button").pack(side="left", padx=4)
        if current:
            retro.button(btns, "할인 없애기", self.remove, width=10, bg=retro.DANGER_BG,
                         font="button").pack(side="left", padx=4)
        retro.button(btns, "취소", self.cancel, width=8, font="button").pack(side="left", padx=4)
        self.value.trace_add("write", lambda *_: self.refresh())
        self.entry.bind("<Return>", lambda e: self.ok())
        self.bind("<Return>", lambda e: self.ok())
        self.first_focus = self.entry
        self.refresh()

    # ------------------------------------------------------------ values
    def spec(self):
        """(kind, value) typed now. Raises models.UserError with a Korean reason."""
        text = self.value.get().strip().replace(",", "").replace("원", "").replace("%", "")
        if not text:
            raise models.UserError("할인할 만큼을 넣어 주세요.")
        if not text.isdigit():
            raise models.UserError("숫자만 넣어 주세요. (예: 500 또는 10)")
        spec = (self.kind.get(), int(text))
        models.discount_amount(self.subtotal, spec)          # 0~100 % check
        if spec[0] == "won" and spec[1] > self.subtotal:
            raise models.UserError(f"할인은 합계({retro.won(self.subtotal)})보다 클 수 없어요.")
        return spec

    def refresh(self):
        self.unit.configure(text="%" if self.kind.get() == "pct" else "원")
        try:
            spec = self.spec()
        except models.UserError as e:
            self.cut_lbl.configure(text="할인 후")
            self.after_lbl.configure(text=retro.won(self.subtotal))
            typed = self.value.get().strip()
            self.note.configure(text=str(e) if typed else "")
            return
        cut = models.discount_amount(self.subtotal, spec)
        self.cut_lbl.configure(text=f"−{cut:,}원  →  할인 후")
        self.after_lbl.configure(text=retro.won(self.subtotal - cut))
        self.note.configure(text="")

    def pick(self, spec):
        self.kind.set(spec[0])
        self.value.set(str(spec[1]))
        self.refresh()

    def ok(self):
        try:
            spec = self.spec()
        except models.UserError as e:
            self.note.configure(text=str(e))
            return
        self.result = spec if spec[1] > 0 else REMOVE
        self.destroy()

    def remove(self):
        self.result = REMOVE
        self.destroy()


def ask_discount(parent, subtotal: int, current=None):
    """Returns ("won", n) / ("pct", p), REMOVE, or None when canceled."""
    return DiscountDialog(parent, subtotal, current).run()
