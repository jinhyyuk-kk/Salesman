"""'받은 금액을 입력하세요' window (cash payment step of the sell tab).

It does not keep any money state of its own: the entry is bound to the sell
tab's ``received`` variable, so the change box, the customer screen and
``checkout()`` all see exactly what is typed here. The number pad is for the
cashier's touch screen. Not modal-blocking (no wait_window): Enter sells,
Esc / 취소 goes back to picking products.
"""
import tkinter as tk

from . import retro

PAD = (("7", "8", "9"), ("4", "5", "6"), ("1", "2", "3"), ("00", "0", "←"))


class PayDialog(tk.Toplevel):
    def __init__(self, sell):
        root = sell.app.root
        super().__init__(root)
        self.sell = sell
        self.title("받은 금액 입력")
        self.configure(bg=retro.PANEL)
        self.resizable(False, False)
        self.transient(root)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        tk.Label(self, text=" 받은 금액을 입력하세요", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["title"],
                 anchor="w").pack(fill="x")
        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(padx=12, pady=8)

        box = tk.Frame(body, bg=retro.BLACK, relief="sunken", bd=3)
        box.pack(fill="x", pady=(0, 6))
        tk.Label(box, text="받을 금액", bg=retro.BLACK, fg=retro.AMBER, font=retro.F["bold"]).pack(side="left", padx=6)
        self.total_lbl = retro.digital(box, font="change", text=retro.won(sell.cart.total))
        self.total_lbl.pack(side="right", fill="x", expand=True)

        row = tk.Frame(body, bg=retro.PANEL)
        row.pack(fill="x", pady=2)
        retro.label(row, "받은 금액", font="button").pack(side="left")
        tk.Label(row, text="00원" if sell.hundreds else "원", bg=retro.PANEL,
                 font=retro.F["num_bold"]).pack(side="right")
        self.entry = tk.Entry(row, textvariable=sell.received, font=retro.F["change"], width=9,
                              justify="right", bg="#FFFFC0", relief="sunken", bd=3)
        self.entry.pack(side="right", padx=4)
        hint = "15 → 1,500원 · 비우면 딱 맞게" if sell.hundreds else "비우면 딱 맞게"
        retro.label(body, hint, font="small", fg=retro.GREY_TEXT).pack(anchor="e")

        chg = tk.Frame(body, bg=retro.BLACK, relief="sunken", bd=3)
        chg.pack(fill="x", pady=6)
        tk.Label(chg, text="거스름돈", bg=retro.BLACK, fg=retro.AMBER, font=retro.F["bold"]).pack(side="left", padx=6)
        self.change_lbl = retro.digital(chg, font="change", text="-")
        self.change_lbl.pack(side="right", fill="x", expand=True)

        pad = tk.Frame(body, bg=retro.PANEL)
        pad.pack(pady=2)
        for r, keys in enumerate(PAD):
            for c, k in enumerate(keys):
                b = retro.button(pad, k, lambda k=k: self.press(k), font="button", width=5, pady=4,
                                 bg="#FFE0B0" if k == "←" else retro.PANEL)
                b.grid(row=r, column=c, padx=2, pady=2, sticky="nsew")
        quick = tk.Frame(body, bg=retro.PANEL)
        quick.pack(fill="x", pady=(4, 0))
        retro.button(quick, "딱 맞게", sell.exact_received, bg="#CFF2C2", font="normal").pack(
            side="left", fill="x", expand=True, padx=2)
        retro.button(quick, "지우기", lambda: sell.received.set(""), font="normal").pack(
            side="left", fill="x", expand=True, padx=2)

        btns = tk.Frame(body, bg=retro.PANEL)
        btns.pack(fill="x", pady=(8, 0))
        retro.button(btns, "판매 완료 (Enter)", self.done, bg="#FFD24D", font="button", pady=6).pack(
            side="left", fill="x", expand=True, padx=2)
        retro.button(btns, "취소 (Esc)", self.cancel, font="button", pady=6).pack(side="left", padx=2)

        self.bind("<Return>", lambda e: (self.done(), "break")[1])
        self.bind("<KP_Enter>", lambda e: (self.done(), "break")[1])
        self.bind("<Escape>", lambda e: (self.cancel(), "break")[1])
        self.bind("<F12>", lambda e: (self.done(), "break")[1])
        for k in ("F1", "F2", "F3", "F4", "F5", "F8", "F9"):     # no tab switching while paying
            self.bind(f"<{k}>", lambda e: "break")
        self._trace = sell.received.trace_add("write", lambda *_: self.refresh())
        self.refresh()
        self._place()
        self.lift()
        self.entry.focus_force()   # keys (numbers, Enter, Esc) must come here, not the sell screen
        self.entry.icursor("end")
        try:
            self.grab_set()        # the cart can't be changed by a stray tap while paying
        except tk.TclError:
            pass

    def _place(self):
        self.update_idletasks()
        top = self.master.winfo_toplevel()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = top.winfo_rootx() + (top.winfo_width() - w) // 2
        y = top.winfo_rooty() + (top.winfo_height() - h) // 2
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = min(max(0, x), max(0, sw - w - 4))
        y = min(max(0, y), max(0, sh - h - 40))
        self.geometry(f"+{x}+{y}")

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
