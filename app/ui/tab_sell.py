"""① 판매하기 — quick-add buttons (left) and cart with the big total (right)."""
from __future__ import annotations

import tkinter as tk

from .. import cart as cart_mod, models
from ..db import transaction
from . import dialogs, retro
from .main_window import Tab

BTN_W = 160   # target button cell width (px)
BTN_H = 86    # button cell height (px)
NEXT_TEXT = "받을 금액 보기  (Enter / F12)"
DONE_TEXT = "판매 완료  (Enter / F12)"
GROUP = -1    # the one "세트" button that holds every set (settings: group_sets)


def _is_root_event(app, event) -> bool:
    """Keys typed inside dialogs must not trigger the sell shortcuts."""
    try:
        return event.widget.winfo_toplevel() is app.root
    except (AttributeError, tk.TclError, KeyError):
        return False


class SellTab(Tab):
    def build(self):
        self.cart = self.app.cart
        self.filter = "전체"
        self.page = 0
        self.buttons: list[tuple[int, str, tk.Button, str]] = []   # (pid, category, btn, base text)
        self.cat_buttons: dict[str, tk.Button] = {}
        self._cols = 0
        self._rows = 0
        self.stage = "pick"         # "pick" products -> Enter -> "pay" (받을 금액) -> Enter -> sold
        self._pay_total = 0
        self.hundreds = True        # 받은 돈 is typed without the last "00" (15 -> 1,500원)
        self._last_done = None      # (order no, change) of the sale just finished (2 seconds)
        self._done_job = None
        self.pay_dialog = None      # '받은 금액을 입력하세요' window (cash only)

        # ---- right: cart (packed first so it keeps its width)
        right = retro.panel(self.frame, width=430)
        right.pack(side="right", fill="y", padx=(2, 4), pady=4)
        right.pack_propagate(False)

        box = tk.Frame(right, bg=retro.DIGITAL_BG, relief="flat", bd=4)
        box.pack(fill="x", padx=6, pady=(6, 4))
        self.total_title = tk.Label(box, text="합계", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["status"])
        self.total_title.pack(side="left", padx=(8, 0))
        self.total_lbl = retro.digital(box, text="0원")
        self.total_lbl.pack(side="right", fill="x", expand=True)

        # order number (the paper 주문서 number) — the same number the customer screen shows
        orow = tk.Frame(right, bg=retro.DIGITAL_BG, relief="flat", bd=3)
        orow.pack(fill="x", padx=6, pady=(0, 4))
        self.order_title = tk.Label(orow, text="주문 번호", bg=retro.DIGITAL_BG, fg=retro.AMBER,
                                    font=retro.F["bold"])
        self.order_title.pack(side="left", padx=6)
        self.order_lbl = retro.digital(orow, font="change", fg=retro.AMBER, text="01번")
        self.order_lbl.pack(side="right", fill="x", expand=True)

        # bottom part of the right panel (packed bottom-up so the tree gets the rest)
        self.checkout_btn = retro.button(right, NEXT_TEXT, self.next_step, bg=retro.PRIMARY,
                                         font="button", pady=14)
        self.checkout_btn.pack(side="bottom", fill="x", padx=6, pady=(4, 6))

        chg = tk.Frame(right, bg=retro.DIGITAL_BG, relief="flat", bd=3)
        chg.pack(side="bottom", fill="x", padx=6, pady=2)
        tk.Label(chg, text="거스름돈", bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["bold"]).pack(side="left", padx=6)
        self.change_lbl = retro.digital(chg, font="change", fg=retro.GREEN, text="-")
        self.change_lbl.pack(side="right", fill="x", expand=True)

        # 받은 돈 is typed only in the '받은 금액을 입력하세요' window (pay_dialog.py)
        self.received = tk.StringVar()
        self.received.trace_add("write", lambda *_: self.update_totals())

        pay = tk.Frame(right, bg=retro.PANEL)
        pay.pack(side="bottom", fill="x", padx=6, pady=2)
        retro.label(pay, "결제", font="bold").pack(side="left", padx=(0, 4))
        self.pay = tk.StringVar(value="현금")
        self.pay_radios = {m: retro.radio(pay, m, m, self.pay, command=self.update_totals, padx=6)
                           for m in models.PAY_METHODS}
        self.apply_pay_methods(refresh=False)     # the totals are drawn at the end of build()

        # one row of big keys (touch); the F-key bar below shows the keys (F6, F8, Esc)
        ctl = tk.Frame(right, bg=retro.PANEL)
        ctl.pack(side="bottom", fill="x", padx=6, pady=(4, 2))
        for text, fn, bg in (("+", self.inc, retro.BTN), ("−", self.dec, retro.BTN),
                             ("삭제", self.remove, retro.BTN), ("수량", self.ask_qty, retro.BTN),
                             ("할인", self.ask_discount, retro.WARN_BG), ("비우기", self.clear, retro.DANGER_BG)):
            retro.button(ctl, text, fn, bg=bg, font="button", padx=2).pack(
                side="left", fill="x", expand=True, padx=1)

        fr, self.tv = retro.tree(right, ("name", "qty", "price", "amount"),
                                 ("상품", "수량", "단가", "금액"), (160, 48, 84, 92),
                                 ("w", "e", "e", "e"), height=8)
        fr.pack(side="top", fill="both", expand=True, padx=6, pady=2)
        self.tv.bind("<<TreeviewSelect>>", self._on_select)

        # ---- left: category filter + button grid + pager
        left = retro.panel(self.frame, relief="flat")
        left.pack(side="left", fill="both", expand=True, padx=(4, 2), pady=4)
        self.catbar = tk.Frame(left, bg=retro.PANEL)
        self.catbar.pack(side="top", fill="x", padx=4, pady=4)
        pager = tk.Frame(left, bg=retro.PANEL)
        pager.pack(side="bottom", fill="x", padx=4, pady=(0, 4))
        self.prev_btn = retro.button(pager, "◀ 앞 쪽", lambda: self.turn(-1), font="button", padx=18)
        self.prev_btn.pack(side="left")
        self.page_lbl = retro.label(pager, "", font="bold")
        self.page_lbl.pack(side="left", expand=True)
        self.next_btn = retro.button(pager, "다음 쪽 ▶", lambda: self.turn(1), font="button", padx=18)
        self.next_btn.pack(side="right")
        self.grid = tk.Frame(left, bg=retro.PANEL)
        self.grid.pack(side="top", fill="both", expand=True, padx=4)
        self.grid.bind("<Configure>", self._on_grid_resize)
        self.empty_lbl = retro.mascot(self.grid, "mascot.png", sub=2,
                                      text="아직 상품이 없어요.\nF2 상품 화면에서 상품을 추가해 주세요.",
                                      compound="top", font=retro.F["title"], fg=retro.GREY_TEXT)

        # ---- keys (work only while this tab is shown, never inside dialogs)
        root = self.app.root
        for n in range(0, 10):
            root.bind_all(str(n), lambda e, n=n: self._digit(e, n), add="+")
        root.bind_all("<Return>", self._enter, add="+")
        root.bind_all("<KP_Enter>", self._enter, add="+")
        root.bind_all("<Escape>", self._escape, add="+")
        self.update_totals()

    # ------------------------------------------------------------ products
    def reload(self):
        from .. import counting
        ticket = counting.mode_on(self.conn)
        if ticket:                                 # 입장권 POS: there is a 입장권 to sell
            if not counting.ticket_ready(self.conn) and not getattr(self, "_price_asked", False):
                self._price_asked = True           # once per run: the price comes first
                self.frame.after_idle(self._ask_ticket_price)
            if not getattr(self, "_ticket_mode", False):
                self.filter = counting.TICKET_CATEGORY   # opens on the 입장권 buttons
        self._ticket_mode = ticket and counting.ticket_ready(self.conn)   # filter set again once made
        removed = self.cart.refresh_from_db()
        for _, _, b, _ in self.buttons:
            b.destroy()
        self.buttons = []
        quick = list(models.quick_products(self.conn))
        sets = [p for p in quick if p["is_set"]]
        group = len(sets) >= 2 and models.get_setting(self.conn, "group_sets", "1") == "1"
        self.group_sets = sets if group else []
        for p in quick:
            if group and p["is_set"]:
                if p["id"] != sets[0]["id"]:
                    continue        # every set lives in the one 세트 button
                lo, hi = min(x["price"] for x in sets), max(x["price"] for x in sets)
                price = f"{lo:,}원" if lo == hi else f"{lo:,}~{hi:,}원"
                pid, cat, text = GROUP, models.SET_CATEGORY, f"세트 메뉴\n{price}"
            else:
                pid, cat = p["id"], p["category"]
                text = ("[세트] " if p["is_set"] else "") + p["name"] + f"\n{p['price']:,}원"
            color = retro.category_color(cat)
            edge = retro.darker(color, 0.75)
            fg = retro.WHITE if retro.is_dark(color) else retro.BLACK
            b = tk.Button(self.grid, text=text, bg=color, fg=fg, activebackground=retro.darker(color),
                          activeforeground=fg, relief="flat", bd=0, highlightthickness=1,
                          highlightbackground=edge, highlightcolor=edge, font=retro.F["button"],
                          wraplength=BTN_W - 16, cursor="hand2")
            b.configure(command=lambda pid=pid, b=b: self.add(pid, b))
            b._base = (color, fg)
            self.buttons.append((pid, cat, b, text))
        self._menu = [[p["name"], p["price"], p["is_set"]] for p in quick][:20]
        self.set_hundreds(models.get_setting(self.conn, "cash_hundreds", "1") == "1")
        self._shop = models.shop_name(self.conn)
        self._build_catbar()
        self.apply_stock_marks()
        self.apply_pay_methods()
        self._cols = 0
        self.layout()
        self.render_cart()
        if removed:
            self.app.flash_status("장바구니에서 숨긴 상품을 뺐어요: " + ", ".join(removed), 6000)

    def pay_methods(self) -> tuple[str, ...]:
        return models.pay_methods(self.conn)

    def default_pay(self) -> str:
        """현금 when it is on, else the first method that is on."""
        return self.pay_methods()[0]

    def apply_pay_methods(self, refresh: bool = True):
        """Show only the payment methods the shop takes (설정)."""
        on = self.pay_methods()
        for m, r in self.pay_radios.items():
            r.pack_forget()
        for m in on:
            self.pay_radios[m].pack(side="left", fill="x", expand=True, padx=1)
        if self.pay.get() not in on:
            self.pay.set(on[0])
            if refresh:
                self.update_totals()

    def apply_stock_marks(self):
        """[부족] / [품절] on the buttons of menus the kitchen marked (sets with them too)."""
        from .. import stock
        from .stock_ui import MARK
        marks = stock.marked(self.conn)
        for pid, _, b, text in self.buttons:
            lv = marks.get(pid, "") if pid != GROUP else ""
            color, fg = getattr(b, "_base", (b.cget("bg"), b.cget("fg")))
            if lv == "out":
                color, fg = retro.PANEL, retro.CANCELED
            want = MARK.get(lv, "") + text
            if b.cget("text") != want or b.cget("bg") != color:
                b.configure(text=want, bg=color, fg=fg, activebackground=retro.darker(color), activeforeground=fg)

    def _build_catbar(self):
        for b in self.cat_buttons.values():
            b.destroy()
        self.cat_buttons = {}
        cats = ["전체"] + list(dict.fromkeys(c for _, c, _, _ in self.buttons))
        if self.filter not in cats:
            self.filter = "전체"
        for c in cats:
            color = retro.BTN if c == "전체" else retro.category_color(c)
            b = retro.button(self.catbar, c, lambda c=c: self.set_filter(c), bg=color, font="button",
                             padx=16, pady=8)
            b.pack(side="left", padx=2)
            self.cat_buttons[c] = b
        self._mark_filter()
        if not getattr(self, "_catbar_bound", False):
            self._catbar_bound = True
            self.catbar.bind("<Configure>", lambda e: self._fit_catbar(), add="+")
        self.catbar.after_idle(self._fit_catbar)

    def _fit_catbar(self):
        """Narrow window: thinner category buttons so the last one is not cut off."""
        try:
            width = self.catbar.winfo_width()
            if width < 50 or not self.cat_buttons:
                return
            for pad in (16, 10, 6, 3):
                need = sum(b.winfo_reqwidth() - 2 * int(b.cget("padx")) + 2 * pad + 4
                           for b in self.cat_buttons.values())
                if need <= width:
                    break
            for b in self.cat_buttons.values():
                if int(b.cget("padx")) != pad:
                    b.configure(padx=pad)
        except tk.TclError:
            pass

    def _mark_filter(self):
        for c, b in self.cat_buttons.items():
            retro.mark(b, c == self.filter)

    def set_filter(self, cat):
        self.filter = cat
        self.page = 0
        self._mark_filter()
        self.layout()

    def turn(self, step):
        self.page += step
        self.layout()

    def _on_grid_resize(self, event):
        cols = max(2, event.width // BTN_W)
        rows = max(1, event.height // BTN_H)
        if (cols, rows) != (self._cols, self._rows):
            self._cols, self._rows = cols, rows
            self.layout()

    def visible_buttons(self):
        vis = [x for x in self.buttons if self.filter == "전체" or x[1] == self.filter]
        per = max(1, (self._cols or 4) * (self._rows or 6))
        pages = max(1, (len(vis) + per - 1) // per)
        self.page = min(max(0, self.page), pages - 1)
        return vis[self.page * per:(self.page + 1) * per], pages

    def layout(self):
        """Show/hide the existing buttons for the current filter and page."""
        cols = self._cols or 4
        shown, pages = self.visible_buttons()
        shown_ids = {id(x[2]) for x in shown}
        for _, _, b, _ in self.buttons:
            if id(b) not in shown_ids:
                b.grid_remove()
        for i, (pid, cat, b, text) in enumerate(shown):
            b.configure(text=(f"{i + 1}. " if i < 9 else "") + text)
            b.grid(row=i // cols, column=i % cols, sticky="nsew", padx=2, pady=2)
        for c in range(12):
            self.grid.columnconfigure(c, weight=1 if c < cols else 0, uniform="btn" if c < cols else "",
                                      minsize=0)
        for r in range(max(self._rows, 1) + 2):
            self.grid.rowconfigure(r, minsize=BTN_H - 4 if r < (self._rows or 6) else 0)
        if self.buttons:
            self.empty_lbl.place_forget()
        else:
            self.empty_lbl.place(relx=0.5, rely=0.4, anchor="center")
        self.page_lbl.configure(text=f"{self.page + 1} / {pages} 쪽" if pages > 1 else "")
        self.prev_btn.configure(state="normal" if self.page > 0 else "disabled")
        self.next_btn.configure(state="normal" if self.page < pages - 1 else "disabled")
        self._shown = shown

    # ----------------------------------------------------------------- cart
    def add(self, pid, button=None):
        """One click = add 1. A set with menus to pick (e.g. drink) first opens
        a small window under its button."""
        if pid == GROUP:
            picked = self.pick_set_group(button)
            if picked is None:
                return
            pid, choices = picked
            from .stock_ui import confirm_set
            if not confirm_set(self.conn, pid, choices or None, self.app.root):
                return
            try:
                idx = self.cart.add(pid, choices=choices or None)
            except models.UserError as e:
                dialogs.warn(str(e), self.app.root)
                return
            self.render_cart(select=idx)
            return
        choices = None
        from .stock_ui import confirm_add, confirm_set
        p = models.get_product(self.conn, pid)
        if p is not None and p["is_set"]:
            # a set: check the menus that really go in (after the pick), not the
            # whole set (콜라 out must not stop a set sold with 사이다)
            if models.set_has_choice(self.conn, pid):
                choices = self.pick_set_menu(p, button)
                if choices is None:
                    return
            if not confirm_set(self.conn, pid, choices, self.app.root):
                return
        elif not confirm_add(self.conn, pid, self.app.root):
            return
        try:
            idx = self.cart.add(pid, choices=choices)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self.render_cart(select=idx)

    def pick_set_menu(self, p, button=None):
        """Ask which menu to put in the set. Returns choices or None."""
        slots = []
        for s in models.get_set_slots(self.conn, p["id"]):
            opts = [(o["product_id"], o["name"], o["price"]) for o in s["options"] if o["active"]]
            if not opts:
                dialogs.warn("이 세트에 지금 팔 수 없는 상품이 들어 있어요.", self.app.root)
                return None
            slots.append((s["qty"], opts))
        return dialogs.choose_set_menu(self.app.root, f"[세트] {p['name']}  {p['price']:,}원", slots,
                                       below=button)

    def pick_set_group(self, button=None):
        """The 세트 button: pick the set, then its drink, with the number keys the
        items already have on screen. Returns (set_id, choices) or None."""
        sets = []
        for p in self.group_sets:
            slots, labels, main = [], {}, None
            for i, s in enumerate(models.get_set_slots(self.conn, p["id"])):
                opts = [(o["product_id"], o["name"], o["price"]) for o in s["options"] if o["active"]]
                if not opts:
                    break           # cannot be sold right now
                if len(opts) == 1 and main is None:
                    main = opts[0][0]
                if len(opts) > 1 and all(o["category"] == "음료" for o in s["options"] if o["active"]):
                    labels[i] = "음료 고르기"
                slots.append((s["qty"], opts))
            else:
                if slots:
                    sets.append({"id": p["id"], "name": p["name"], "price": p["price"], "main": main,
                                 "slots": slots, "labels": labels})
        if not sets:
            dialogs.warn("지금 팔 수 있는 세트가 없어요.", self.app.root)
            return None
        # the numbers the items show on screen right now (1. 떡볶이, 3. 콜라 ...)
        shown = getattr(self, "_shown", [])[:9]
        keys = {pid: i + 1 for i, (pid, *_rest) in enumerate(shown) if pid != GROUP}
        return dialogs.choose_set_group(self.app.root, sets, keys, below=button)

    def selected_index(self):
        sel = self.tv.selection()
        if not sel:
            return None
        iid = sel[0]
        if not iid.startswith("L"):        # the 할인 line
            return None
        return int(iid[1:].split("p")[0])

    def _on_select(self, _=None):
        sel = self.tv.selection()
        if sel and "p" in sel[0]:   # a set component line -> select its set line
            parent = sel[0].split("p")[0]
            self.tv.selection_set(parent)

    def render_cart(self, select=None):
        tv = self.tv
        tv.delete(*tv.get_children())
        for i, ln in enumerate(self.cart.lines):
            name = ("[세트] " if ln.is_set else "") + ln.name
            tv.insert("", "end", iid=f"L{i}", values=(name, ln.qty, f"{ln.unit_price:,}", f"{ln.amount:,}"),
                      tags=(retro.stripe(i),))
            for j, (pname, pq) in enumerate(ln.parts):
                tv.insert("", "end", iid=f"L{i}p{j}", values=(f"   └ {pname} ×{pq * ln.qty}", "", "", ""),
                          tags=(retro.stripe(i), "part"))
        if self.cart.discount:
            tv.insert("", "end", iid="D", tags=(retro.stripe(len(self.cart.lines)), "error"),
                      values=(models.discount_text(self.cart.discount_spec), "", "",
                              f"−{self.cart.discount:,}"))
        if select is not None and 0 <= select < len(self.cart.lines):
            tv.selection_set(f"L{select}")
            tv.see(f"L{select}")
        if self.stage == "pay" and (self.cart.is_empty() or self.cart.total != self._pay_total):
            self.back_to_pick(push=False)     # cart changed: show the new amount first
        self.update_totals()

    def ask_discount(self):
        """[할인] / F6: take won or % off the whole order (also from the pay window)."""
        if self.cart.is_empty():
            self.app.flash_status("장바구니가 비어 있어요.")
            return
        from .discount_dialog import REMOVE, ask_discount
        reopen = self.stage == "pay"
        if reopen:
            self.back_to_pick(push=False)        # one window at a time
        spec = ask_discount(self.app.root, self.cart.subtotal, self.cart.discount_spec)
        if spec is not None:
            try:
                self.cart.set_discount(None if spec == REMOVE else spec)
            except models.UserError as e:
                dialogs.warn(str(e), self.app.root)
            self.render_cart()
        if reopen and not self.cart.is_empty():
            self.enter_pay()

    def _with_selected(self, fn):
        i = self.selected_index()
        if i is None:
            if len(self.cart.lines) == 1:
                i = 0
            else:
                self.app.flash_status("먼저 장바구니에서 상품을 골라 주세요.")
                return
        fn(i)

    def inc(self):
        def go(i):
            from .stock_ui import confirm_add, confirm_set
            line = self.cart.lines[i]
            ok = (confirm_set(self.conn, line.product_id, line.choices or None, self.app.root) if line.is_set
                  else confirm_add(self.conn, line.product_id, self.app.root))
            if ok:                     # one more of a menu the kitchen said is gone: ask first
                self.cart.inc(i)
                self.render_cart(select=i)
        self._with_selected(go)

    def dec(self):
        def go(i):
            self.cart.dec(i)
            self.render_cart(select=min(i, len(self.cart.lines) - 1))
        self._with_selected(go)

    def remove(self):
        def go(i):
            self.cart.remove(i)
            self.render_cart(select=min(i, len(self.cart.lines) - 1))
        self._with_selected(go)

    def ask_qty(self):
        def go(i):
            ln = self.cart.lines[i]
            text = dialogs.ask_text(self.app.root, f"'{ln.name}' 수량을 넣어 주세요.", initial=str(ln.qty), width=10)
            if text is None:
                return
            try:
                q = int(text.strip().replace(",", ""))
                if q < 0:
                    raise ValueError
            except ValueError:
                dialogs.warn("수량에는 0 이상 숫자만 넣어 주세요. (0은 빼기)", self.app.root)
                return
            self.cart.set_qty(i, q)
            self.render_cart(select=i if q > 0 else None)
        self._with_selected(go)

    def clear(self):
        if self.cart.is_empty():
            return
        if dialogs.yesno("정말 지울까요?", self.app.root):
            self.cart.clear()
            self.received.set("")
            self.render_cart()

    # --------------------------------------------------------------- money
    def set_hundreds(self, on: bool):
        """받은 돈 typed without the last 00 (15 -> 1,500원) or as the full amount."""
        on = bool(on)
        if on != self.hundreds:
            self.hundreds = on
            self.received.set("")

    def received_amount(self):
        """Money received in won, or None if the box is empty / not a number."""
        text = self.received.get().strip()
        if not text:
            return None
        try:
            n = models.parse_price(text)
        except ValueError:
            return None
        return n * 100 if self.hundreds else n

    def _show_received(self, won: int):
        if self.hundreds:
            self.received.set(str(-(-won // 100)))      # round up to the next 100원
        else:
            self.received.set(f"{won:,}")

    def add_received(self, amount):
        self._show_received((self.received_amount() or 0) + amount)

    def exact_received(self):
        self._show_received(self.cart.total)

    def update_totals(self):
        try:
            self._update_totals()
        finally:
            self.push_display()

    def _change(self):
        """(received, change) for cash, (None, None) otherwise / when empty.
        change is None if the box holds something that is not a number."""
        if self.pay.get() != "현금" or not self.received.get().strip():
            return None, None
        rec = self.received_amount()
        if rec is None:
            return None, None
        return rec, cart_mod.calc_change(self.cart.total, rec)

    def display_state(self, done=None) -> dict:
        """What the customer screen shows (plain data, sent over the network)."""
        received, change = self._change()
        return {
            "shop": getattr(self, "_shop", None) or models.shop_name(self.conn),
            "lines": [[("[세트] " if ln.is_set else "") + ln.name, ln.qty, ln.amount,
                       [n for n, _ in ln.parts][:4] if ln.is_set else []]
                      for ln in self.cart.lines],
            "total": self.cart.total, "pay": self.pay.get(), "received": received, "change": change,
            "discount": self.cart.discount, "discount_text": models.discount_text(self.cart.discount_spec),
            "stage": self.stage, "menu": getattr(self, "_menu", []), "done": done,
        }

    def push_display(self, done=None):
        if getattr(self.app, "link", None) is not None:
            self.app.push_display(self.display_state(done))

    def _update_totals(self):
        total = self.cart.total
        self.total_lbl.configure(text=retro.won(total))
        cash = self.pay.get() == "현금"
        self.refresh_order()
        if not cash or not self.received.get().strip():
            if self._last_done and self._last_done[1] is not None:
                self.change_lbl.configure(text=retro.won(self._last_done[1]), fg=retro.GREEN)
            elif cash and self.stage == "pay":
                self.change_lbl.configure(text="비우면 딱 맞게", fg=retro.GREEN)
            else:
                self.change_lbl.configure(text="-", fg=retro.GREEN)
            self.total_lbl.configure(fg=retro.GREEN)
            return
        _, change = self._change()
        if self.received_amount() is None:
            self.change_lbl.configure(text="숫자만", fg=retro.RED)
            self.total_lbl.configure(fg=retro.GREEN)
        elif change < 0:
            self.change_lbl.configure(text=f"{-change:,}원 모자람", fg=retro.RED)
            self.total_lbl.configure(fg=retro.RED)
        else:
            self.change_lbl.configure(text=retro.won(change), fg=retro.GREEN)
            self.total_lbl.configure(fg=retro.GREEN)

    def refresh_order(self):
        """주문 번호 (or 테이블 in table mode): what this order will get, or what the
        one just sold got (until the next item)."""
        from .. import tables
        if not self.cart.is_empty():
            self._last_done = None
        if self._last_done:
            order, _, table = self._last_done
            if table:
                self.order_title.configure(text="방금 판 테이블")
                self.order_lbl.configure(text=f"{table}번", fg=retro.GREEN)
            elif table is None:
                self.order_title.configure(text="방금 판 주문")
                self.order_lbl.configure(text=f"{order:02d}번", fg=retro.GREEN)
            else:
                self.order_title.configure(text="방금 판 주문")
                self.order_lbl.configure(text="포장", fg=retro.GREEN)
        elif self.app.remote is not None:       # 계산 기기: the admin laptop gives the number
            waiting = self.app.remote.waiting_count()
            self.order_title.configure(text="주문 번호")
            self.order_lbl.configure(text=f"보내는 중 {waiting}" if waiting else "관리자가 줘요",
                                     fg=retro.AMBER)
        elif tables.is_on(self.conn):
            nxt = tables.next_free(self.conn)
            free = tables.free_count(self.conn)
            self.order_title.configure(text=f"테이블 (빈 곳 {free})")
            if nxt is None:
                self.order_lbl.configure(text="빈 곳 없음", fg=retro.RED)
            else:
                self.order_lbl.configure(text=f"{nxt}번", fg=retro.AMBER)
        else:
            nxt = models.order_number(models.next_slip_no(self.conn))
            self.order_title.configure(text="주문 번호")
            self.order_lbl.configure(text=f"{nxt:02d}번", fg=retro.AMBER)

    # ------------------------------------------------- Enter, Enter = sold
    def next_step(self):
        """Enter / F12 / the yellow button: first show 받을 금액, then sell."""
        if self.cart.is_empty():
            self.app.flash_status("장바구니가 비어 있어요.")
            return
        if self.stage == "pick":
            self.enter_pay()
        else:
            self.checkout()

    def enter_pay(self):
        self.stage = "pay"
        self._pay_total = self.cart.total
        self.total_title.configure(text="받을 금액")
        self.checkout_btn.configure(text=DONE_TEXT)
        self.update_totals()
        from .pay_dialog import PayDialog       # every payment goes through this window
        self.close_pay_dialog()
        self.pay_dialog = PayDialog(self)

    def close_pay_dialog(self):
        d, self.pay_dialog = self.pay_dialog, None
        if d is not None:
            d.close()
            self.frame.focus_set()     # keys go back to the sell screen

    def back_to_pick(self, push: bool = True):
        self.stage = "pick"
        self.total_title.configure(text="합계")
        self.checkout_btn.configure(text=NEXT_TEXT)
        self.close_pay_dialog()
        if push:
            self.update_totals()

    def _ask_ticket_price(self):
        """입장권 POS without a price yet: ask it (the 입장권 product is made then)."""
        from .. import counting
        from . import counting_ui
        try:
            if self.frame.winfo_exists() and counting.needs_price(self.conn):
                counting_ui.setup_tickets(self.app)
        except tk.TclError:
            pass

    def checkout(self, parent=None):
        parent = parent or self.pay_dialog or self.app.root
        if self.cart.is_empty():
            self.app.flash_status("장바구니가 비어 있어요.")
            return
        pay = self.pay.get()
        received, change = None, None
        if pay == "현금" and not self.received.get().strip():
            received, change = self.cart.total, 0       # nothing typed = paid the exact amount
        elif pay == "현금":
            received, change = self._change()
            if received is None:
                ex = "15" if self.hundreds else "1500"
                dialogs.warn(f"받은 돈에는 숫자만 넣어 주세요. (예: {ex})", parent)
                return
            if change < 0:
                dialogs.warn(f"받은 돈이 {(-change):,}원 모자라요.", parent)
                return
        if self.app.remote is not None:    # 계산 기기: the sale is saved on the admin laptop
            self.app.remote.sell(self.cart, pay, received, change)
            self.received.set("")
            self.pay.set(self.default_pay())
            self.back_to_pick(push=False)
            self.render_cart()
            return
        from .. import tables
        table = None                       # None = order-number mode, 0 = no table (포장)
        if tables.is_on(self.conn):
            table = tables.next_free(self.conn)
            if table is None:
                if not dialogs.yesno("빈 테이블이 없어요. (8개 모두 사용 중)\n"
                                     "테이블 없이 (포장으로) 팔까요?", parent):
                    return
                table = 0
        from .. import counting
        units, names = [], []
        if counting.mode_on(self.conn):        # 입장권 POS: a name for every ticket first
            units = counting.ticket_units(self.conn, self.cart.lines)
            if units:
                from . import counting_ui
                if any(u["price"] == 0 for u in units) and not dialogs.yesno(
                        "입장권 가격이 0원이에요. 그래도 0원으로 팔까요?\n"
                        "(가격은 [F2 상품]에서 바꿀 수 있어요)", parent):
                    return
                names = counting_ui.ask_names(parent, units)
                if names is None:              # 판매 취소: nothing is saved, the cart stays
                    return
        issued = []
        with transaction(self.conn):           # the sale and its tickets: all or nothing
            slip_id, slip_no, total = self.cart.checkout(pay, table_no=table or None)
            if units:
                issued = counting.issue(self.conn, slip_id, units, names)
        order = models.order_number(slip_no)
        self._last_done = (order, change, table)
        self.received.set("")
        self.pay.set(self.default_pay())
        self.back_to_pick(push=False)
        self.render_cart()
        self.app.mark_changed("slips")
        self.push_display(done={"no": slip_no, "order": order, "total": total,
                                "received": received, "change": change, "table": table})
        self.app.tables_changed()          # table laptops: the table's order, the kitchen's new order
        if table:
            msg = f"{table}번 테이블로 안내해 주세요!\n\n합계 {retro.won(total)}"
        elif table == 0:
            msg = f"포장 주문 ({order:02d}번)\n\n합계 {retro.won(total)}"
        else:
            msg = f"{order:02d}번 주문서 번호가 맞는지 확인해주세요!\n\n합계 {retro.won(total)}"
        if change is not None:
            msg += f"\n받은 돈 {retro.won(received)}\n거스름돈 {retro.won(change)}"
        msg += f"\n(전표번호 {slip_no})"
        if issued:                                  # ticket numbers: stays until 확인
            from . import counting_ui
            counting_ui.show_tickets(self.app.root, issued,
                                     f"합계 {retro.won(total)}" + ("" if change is None else
                                                                 f" / 거스름돈 {retro.won(change)}"))
        else:
            dialogs.toast(msg, self.app.root)      # closes by itself after 2 seconds
        if self._done_job is not None:
            self.frame.after_cancel(self._done_job)
        self._done_job = self.frame.after(dialogs.NOTICE_MS, self._forget_done)

    def _forget_done(self):
        """2 seconds after a sale: the order strip shows the next number again."""
        self._done_job = None
        if self._last_done is not None:
            self._last_done = None
            self.update_totals()

    # ---------------------------------------------------------------- keys
    def _active(self, event) -> bool:
        return self.app.current == "sell" and _is_root_event(self.app, event)

    def _digit(self, event, n):
        if not self._active(event) or isinstance(event.widget, (tk.Entry,)):
            return
        if self.stage == "pay":       # numbers are money now (normally typed in the pay window)
            if self.pay.get() == "현금":
                self.received.set(self.received.get() + str(n))
            return
        shown = getattr(self, "_shown", [])
        if 1 <= n <= len(shown):
            self.add(shown[n - 1][0], shown[n - 1][2])

    def _enter(self, event):
        if self._active(event) and not isinstance(event.widget, tk.Button):
            self.next_step()

    def _escape(self, event):
        if not self._active(event):
            return
        if self.stage == "pay":
            self.back_to_pick()
        else:
            self.clear()

    # ------------------------------------------------------------ recovery
    def offer_recovery(self):
        if not cart_mod.has_draft(self.conn):
            return
        rec = cart_mod.load_draft(self.conn)
        if not rec.lines:
            if rec.skipped:
                dialogs.info("지난번 장바구니에 있던 상품은 지금 팔지 않는 상품이라 불러오지 않았어요.", self.app.root)
            cart_mod.discard_draft(self.conn)
            return
        choice = dialogs.choose(self.app.root, cart_mod.recovery_message(rec),
                                [("load", "불러오기"), ("drop", "버리기")])
        if choice == "drop":
            if dialogs.yesno("정말 버릴까요? 다시 되돌릴 수 없어요.", self.app.root):
                cart_mod.discard_draft(self.conn)
                return
            choice = "load"
        if choice == "load" or choice is None:   # closing the window keeps the cart
            cart_mod.restore(self.cart, rec)
            self.render_cart()
