"""'받은 금액을 입력하세요' window: the payment step of the sell tab (Enter).

Every sale goes through it. 현금: type the money (number pad for the touch
screen); 카드 / 계좌이체: just confirm.

It does not keep any money state of its own: the entry is bound to the sell
tab's ``received`` variable, so the change box, the customer screen and
``checkout()`` all see exactly what is typed here. The number pad is for the
cashier's touch screen. Not modal-blocking (no wait_window): Enter sells,
Esc / 취소 goes back to picking products.
"""
import tkinter as tk

from .. import models
from . import retro

PAD = (("7", "8", "9"), ("4", "5", "6"), ("1", "2", "3"), ("00", "0", "←"))
QUICK_CASH = (1000, 5000, 10000, 50000)


class PayDialog(tk.Toplevel):
    def __init__(self, sell):
        root = sell.app.root
        super().__init__(root)
        self.withdraw()            # shown only once it has its place (Windows: else it opens at 0,0)
        self.sell = sell
        self.title("결제")
        self.configure(bg=retro.PANEL)
        self.resizable(False, False)
        retro.titlebar(self, "받은 금액을 입력하세요", self.cancel)
        self.transient(root)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(padx=12, pady=8)

        box = tk.Frame(body, bg=retro.DIGITAL_BG, relief="flat", bd=3)
        box.pack(fill="x", pady=(0, 6))
        head = tk.Frame(box, bg=retro.DIGITAL_BG)
        head.pack(side="left", padx=6)
        tk.Label(head, text="받을 금액", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["bold"]).pack(anchor="w")
        cut = sell.cart.discount
        # the discount is shown under "받을 금액" (one row less: the window fits a 768-px screen)
        self.disc_lbl = tk.Label(head, text=(f"{models.discount_text(sell.cart.discount_spec)} "
                                             f"(−{cut:,}원, 원래 {sell.cart.subtotal:,}원)") if cut else "할인 없음",
                                 bg=retro.DIGITAL_BG, fg=retro.ERROR_FG if cut else retro.GREY_TEXT,
                                 font=retro.F["bold" if cut else "small"])
        self.disc_lbl.pack(anchor="w")
        self.total_lbl = retro.digital(box, font="change", text=retro.won(sell.cart.total))
        self.total_lbl.pack(side="right", fill="x", expand=True)

        methods = tk.Frame(body, bg=retro.PANEL)
        methods.pack(fill="x", pady=(0, 4))
        retro.label(methods, "결제", font="bold").pack(side="left", padx=(0, 4))
        on = models.pay_methods(sell.conn)
        if sell.pay.get() not in on:
            sell.pay.set(on[0])
        for m in on:
            retro.radio(methods, m, m, sell.pay, command=self.on_method, pady=10).pack(
                side="left", fill="x", expand=True, padx=2)
        retro.button(methods, "할인 F6", sell.ask_discount, bg=retro.WARN_BG, font="button").pack(
            side="left", fill="y", padx=(8, 0))

        # card / transfer: nothing to type
        self.other_part = tk.Frame(body, bg=retro.PANEL)
        self.other_lbl = retro.label(self.other_part, "", font="big", fg=retro.NAVY)
        self.other_lbl.pack(pady=30)

        # cash: money box and change on the left, number pad on the right
        # (side by side so the window stays short enough for a 768-px-high screen)
        self.cash_part = tk.Frame(body, bg=retro.PANEL)
        cash = tk.Frame(self.cash_part, bg=retro.PANEL)
        cash.pack(side="left", fill="both", expand=True, padx=(0, 10))
        keys = tk.Frame(self.cash_part, bg=retro.PANEL)
        keys.pack(side="right", fill="y")
        retro.label(cash, "받은 금액", font="button").pack(anchor="w", pady=(4, 2))
        row = tk.Frame(cash, bg=retro.PANEL)
        row.pack(fill="x", pady=2)
        tk.Label(row, text="00원" if sell.hundreds else "원", bg=retro.PANEL,
                 font=retro.F["num_bold"]).pack(side="right")
        self.entry = tk.Entry(row, textvariable=sell.received, font=retro.F["change"], width=9,
                              justify="right", bg=retro.WARN_BG, relief="flat", bd=3)
        self.entry.pack(side="right", fill="x", expand=True, padx=(0, 4))
        self.entry._touchkb = "skip"          # the number keys are right here
        hint = "15 → 1,500원 · 비우면 딱 맞게" if sell.hundreds else "비우면 딱 맞게"
        retro.label(cash, hint, font="small", fg=retro.GREY_TEXT).pack(anchor="e")

        chg = tk.Frame(cash, bg=retro.DIGITAL_BG, relief="flat", bd=3)
        chg.pack(fill="x", pady=6)
        tk.Label(chg, text="거스름돈", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["bold"]).pack(
            anchor="w", padx=6)
        self.change_lbl = retro.digital(chg, font="change", text="-")
        self.change_lbl.pack(fill="x")

        money = tk.Frame(cash, bg=retro.PANEL)
        money.pack(fill="x", pady=(4, 0))
        for i, amt in enumerate(QUICK_CASH):
            retro.button(money, f"{amt:,}", lambda a=amt: sell.add_received(a), font="bold", padx=2).grid(
                row=i // 2, column=i % 2, sticky="nsew", padx=1, pady=1)
        money.grid_columnconfigure(0, weight=1, uniform="m")
        money.grid_columnconfigure(1, weight=1, uniform="m")
        quick = tk.Frame(cash, bg=retro.PANEL)
        quick.pack(fill="x", pady=(4, 0))
        retro.button(quick, "딱 맞게", sell.exact_received, bg=retro.OK_BG, font="bold").pack(
            side="left", fill="x", expand=True, padx=1)
        retro.button(quick, "지우기", lambda: sell.received.set(""), font="bold").pack(
            side="left", fill="x", expand=True, padx=1)

        for r, row_keys in enumerate(PAD):
            for c, k in enumerate(row_keys):
                b = retro.button(keys, k, lambda k=k: self.press(k), font="big", width=3, pady=6,
                                 bg=retro.WARN_BG if k == "←" else retro.WHITE)
                b.grid(row=r, column=c, padx=2, pady=2, sticky="nsew")

        self.btns = btns = tk.Frame(body, bg=retro.PANEL)
        btns.pack(fill="x", pady=(8, 0))
        retro.button(btns, "판매 완료 (Enter)", self.done, bg=retro.PRIMARY, font="button", pady=12).pack(
            side="left", fill="x", expand=True, padx=2)
        retro.button(btns, "취소 (Esc)", self.cancel, font="button", pady=12).pack(side="left", padx=2)

        self.bind("<Return>", lambda e: (self.done(), "break")[1])
        self.bind("<KP_Enter>", lambda e: (self.done(), "break")[1])
        self.bind("<Escape>", lambda e: (self.cancel(), "break")[1])
        self.bind("<F12>", lambda e: (self.done(), "break")[1])
        for k in ("F1", "F2", "F3", "F4", "F5", "F8", "F9"):     # no tab switching while paying
            self.bind(f"<{k}>", lambda e: "break")
        self._trace = sell.received.trace_add("write", lambda *_: self.refresh())
        self.on_method(place=False)
        self._place()
        self.lift()
        self._focus()
        try:
            self.grab_set()        # the cart can't be changed by a stray tap while paying
        except tk.TclError:
            pass

    def _focus(self):
        """Keys (numbers, Enter, Esc) must come here, not to the sell screen."""
        if self.sell.pay.get() == "현금":
            retro.force_focus(self.entry)
            self.entry.icursor("end")
        else:
            retro.force_focus(self)

    def on_method(self, place=True):
        """Show the money box only for cash."""
        cash = self.sell.pay.get() == "현금"
        self.cash_part.pack_forget()
        self.other_part.pack_forget()
        if cash:
            self.cash_part.pack(fill="x", before=self.btns)
        else:
            self.other_lbl.configure(text=f"{self.sell.pay.get()}로 받아요")
            self.other_part.pack(fill="x", before=self.btns)
        self.sell.update_totals()
        self.refresh()
        if place:
            self._focus()

    def _place(self):
        self.update_idletasks()
        top = self.master.winfo_toplevel()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = top.winfo_rootx() + (top.winfo_width() - w) // 2
        y = top.winfo_rooty() + (top.winfo_height() - h) // 2
        x, y = retro.fit_inside(self, x, y, w, h)     # never under the taskbar
        self.geometry(f"+{x}+{y}")
        self.deiconify()
        if not getattr(self, "_kept", False):
            self._kept = True
            retro.keep_on_screen(self)

    # ----------------------------------------------------------------- input
    def press(self, key):
        v = self.sell.received
        text = v.get()
        if key == "←":
            v.set(text[:-1])
        elif len(text) < 9:
            v.set(text + key)
        self.entry.icursor("end")

    def refresh(self):
        if not self.winfo_exists():
            return
        text = self.sell.received.get().strip()
        if not text:
            self.change_lbl.configure(text="0원 (딱 맞게)", fg=retro.GREEN)
            return
        rec = self.sell.received_amount()
        if rec is None:
            self.change_lbl.configure(text="숫자만", fg=retro.RED)
            return
        change = rec - self.sell.cart.total
        if change < 0:
            self.change_lbl.configure(text=f"{-change:,}원 모자람", fg=retro.RED)
        else:
            self.change_lbl.configure(text=retro.won(change), fg=retro.GREEN)

    # --------------------------------------------------------------- buttons
    def done(self):
        self.sell.checkout(parent=self)       # closes this window when the sale is saved

    def cancel(self):
        self.sell.back_to_pick()               # closes this window

    def close(self):
        try:
            self.sell.received.trace_remove("write", self._trace)
        except tk.TclError:
            pass
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if self.winfo_exists():
            self.destroy()
