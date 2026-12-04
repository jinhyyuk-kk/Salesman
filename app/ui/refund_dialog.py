"""환불하기 — choose how many of each item of a slip to give back.

Opened from ③ 전표 보기 after the password. Every line shows what can still be
given back; [전부] fills in everything. The amount shown is computed with
models.refund_line_amount, the same function that saves it, so the window never
shows a different number from what is recorded.
"""
from __future__ import annotations

import tkinter as tk

from .. import models
from . import dialogs, retro


class RefundDialog(dialogs._Modal):
    def __init__(self, parent, slip, items):
        super().__init__(parent, "환불하기")
        self.slip = slip
        self.items = [it for it in items if it["qty"] > it["refund_qty"]]
        self.qty = {it["id"]: tk.IntVar(value=0) for it in self.items}
        self.result = None

        tk.Label(self, text=" 환불하기", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["title"],
                 anchor="w").pack(fill="x")
        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(padx=16, pady=10, fill="x")
        retro.label(body, f"전표 {slip['slip_no']}  ·  {slip['created_at'][11:16]}  ·  {slip['pay_method']}"
                          f"  ·  낸 돈 {retro.won(slip['total'])}", font="bold").pack(anchor="w")
        if slip["refund_amount"]:
            retro.label(body, f"이미 {retro.won(slip['refund_amount'])}을 돌려줬어요.", font="small",
                        fg=retro.GREY_TEXT).pack(anchor="w")
        retro.label(body, "돌려줄 상품의 개수를 정해 주세요. (세트는 세트째로 환불해요)", font="normal",
                    fg=retro.GREY_TEXT).pack(anchor="w", pady=(6, 4))

        table = tk.Frame(body, bg=retro.PANEL)
        table.pack(fill="x")
        for col, (text, anchor) in enumerate((("상품", "w"), ("남은 개수", "e"), ("환불할 개수", "center"),
                                              ("돌려줄 돈", "e"))):
            retro.label(table, text, font="bold", fg=retro.GREY_TEXT, anchor=anchor).grid(
                row=0, column=col, sticky="ew", padx=6, pady=(0, 4))
        self.amount_lbls = {}
        for r, it in enumerate(self.items, start=1):
            left = it["qty"] - it["refund_qty"]
            name = ("[세트] " if it["is_set"] else "") + it["product_name"]
            retro.label(table, name, font="button", anchor="w").grid(row=r, column=0, sticky="w", padx=6, pady=2)
            retro.label(table, f"{left}개", font="num", anchor="e").grid(row=r, column=1, sticky="e", padx=6)
            step = tk.Frame(table, bg=retro.PANEL)
            step.grid(row=r, column=2, padx=6)
            retro.button(step, "−", lambda i=it: self.step(i, -1), width=3).pack(side="left")
            tk.Label(step, textvariable=self.qty[it["id"]], width=4, bg=retro.WHITE, font=retro.F["num_bold"],
                     highlightthickness=1, highlightbackground=retro.BORDER).pack(side="left", padx=4, ipady=2)
            retro.button(step, "+", lambda i=it: self.step(i, 1), width=3).pack(side="left")
            lbl = retro.label(table, "0원", font="num_bold", anchor="e", width=10)
            lbl.grid(row=r, column=3, sticky="e", padx=6)
            self.amount_lbls[it["id"]] = lbl
        table.grid_columnconfigure(0, weight=1)

        bar = tk.Frame(body, bg=retro.PANEL)
        bar.pack(fill="x", pady=(10, 0))
        retro.button(bar, "전부 환불", self.all, bg=retro.SOFT_PRIMARY).pack(side="left")
        retro.button(bar, "모두 0개", self.none).pack(side="left", padx=4)
        box = tk.Frame(body, bg=retro.DIGITAL_BG)
        box.pack(fill="x", pady=(10, 0))
        tk.Label(box, text="돌려줄 돈", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["bold"]).pack(
            side="left", padx=10)
        self.total_lbl = retro.digital(box, font="change", fg=retro.GREEN, text="0원")
        self.total_lbl.pack(side="right", fill="x", expand=True)
        self.note = retro.label(body, "", font="bold", fg=retro.ERROR_FG)
        self.note.pack(anchor="w", pady=(4, 0))

        btns = tk.Frame(self, bg=retro.PANEL)
        btns.pack(pady=(0, 12))
        self.ok_btn = retro.button(btns, "환불하기", self.ok, width=10, bg=retro.PRIMARY, font="button")
        self.ok_btn.pack(side="left", padx=6)
        retro.button(btns, "취소", self.cancel, width=10, font="button").pack(side="left", padx=6)
        self.bind("<Return>", lambda e: self.ok())
        if len(self.items) == 1:          # one line: most refunds are "all of it"
            self.all()
        self.refresh()

    # ------------------------------------------------------------ values
    def step(self, it, d):
        left = it["qty"] - it["refund_qty"]
        v = self.qty[it["id"]]
        v.set(min(left, max(0, v.get() + d)))
        self.refresh()

    def all(self):
        for it in self.items:
            self.qty[it["id"]].set(it["qty"] - it["refund_qty"])
        self.refresh()

    def none(self):
        for v in self.qty.values():
            v.set(0)
        self.refresh()

    def chosen(self) -> dict:
        return {iid: v.get() for iid, v in self.qty.items() if v.get() > 0}

    def total(self) -> int:
        return sum(models.refund_line_amount(it, self.qty[it["id"]].get()) for it in self.items)

    def refresh(self):
        for it in self.items:
            a = models.refund_line_amount(it, self.qty[it["id"]].get())
            self.amount_lbls[it["id"]].configure(text=retro.won(a))
        self.total_lbl.configure(text=retro.won(self.total()))
        self.note.configure(text="")

    def ok(self):
        if not self.chosen():
            self.note.configure(text="환불할 상품의 개수를 1개 이상 정해 주세요.")
            return
        self.result = self.chosen()
        self.destroy()


def ask_refund(parent, slip, items):
    """Returns {slip_item_id: qty} or None."""
    d = RefundDialog(parent, slip, items)
    return d.run()
