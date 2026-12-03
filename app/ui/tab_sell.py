"""① 판매하기 — quick-add buttons (left) and cart with the big total (right)."""
from __future__ import annotations

import tkinter as tk

from .. import cart as cart_mod, models
from . import dialogs, retro
from .main_window import Tab

BTN_W = 140   # target button cell width (px)
BTN_H = 66    # button cell height (px)
QUICK_CASH = (1000, 5000, 10000, 50000)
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

        # ---- right: cart (packed first so it keeps its width)
        right = retro.panel(self.frame, width=395)
        right.pack(side="right", fill="y", padx=(2, 4), pady=4)
        right.pack_propagate(False)

        box = tk.Frame(right, bg=retro.BLACK, relief="sunken", bd=4)
        box.pack(fill="x", padx=6, pady=(6, 4))
        tk.Label(box, text="합계", bg=retro.BLACK, fg=retro.AMBER, font=retro.F["status"]).pack(side="left", padx=(8, 0))
        self.total_lbl = retro.digital(box, text="0원")
        self.total_lbl.pack(side="right", fill="x", expand=True)

        # bottom part of the right panel (packed bottom-up so the tree gets the rest)
        self.checkout_btn = retro.button(right, "판매 완료  (Enter / F12)", self.checkout, bg="#FFD24D",
                                         font="button", pady=6)
        self.checkout_btn.pack(side="bottom", fill="x", padx=6, pady=(4, 6))

        chg = tk.Frame(right, bg=retro.BLACK, relief="sunken", bd=3)
        chg.pack(side="bottom", fill="x", padx=6, pady=2)
        tk.Label(chg, text="거스름돈", bg=retro.BLACK, fg=retro.AMBER, font=retro.F["bold"]).pack(side="left", padx=6)
        self.change_lbl = retro.digital(chg, font="change", fg=retro.GREEN, text="-")
        self.change_lbl.pack(side="right", fill="x", expand=True)

        quick = tk.Frame(right, bg=retro.PANEL)
        quick.pack(side="bottom", fill="x", padx=6, pady=2)
        self.cash_widgets = []
        for amt in QUICK_CASH:
            b = retro.button(quick, f"{amt:,}", lambda a=amt: self.add_received(a), font="small", padx=1)
            b.pack(side="left", fill="x", expand=True, padx=1)
            self.cash_widgets.append(b)
        b = retro.button(quick, "딱 맞게", self.exact_received, font="small", bg="#CFF2C2", padx=1)
        b.pack(side="left", fill="x", expand=True, padx=1)
        self.cash_widgets.append(b)
        b = retro.button(quick, "C", lambda: self.received.set(""), font="small", padx=2)
        b.pack(side="left", padx=1)
        self.cash_widgets.append(b)

        rec = tk.Frame(right, bg=retro.PANEL)
        rec.pack(side="bottom", fill="x", padx=6, pady=2)
        retro.label(rec, "받은 돈", font="bold").pack(side="left")
        self.received = tk.StringVar()
        self.received.trace_add("write", lambda *_: self.update_totals())
        self.received_entry = retro.entry(rec, width=12, var=self.received, justify="right", font="num_bold")
        self.received_entry.pack(side="left", fill="x", expand=True, padx=6)
        retro.label(rec, "원", font="bold").pack(side="left")
        self.cash_widgets.append(self.received_entry)

        pay = tk.Frame(right, bg=retro.PANEL)
        pay.pack(side="bottom", fill="x", padx=6, pady=2)
        retro.label(pay, "결제", font="bold").pack(side="left", padx=(0, 4))
        self.pay = tk.StringVar(value="현금")
        for m in models.PAY_METHODS:
            tk.Radiobutton(pay, text=m, value=m, variable=self.pay, indicatoron=0, bd=3,
                           font=retro.F["bold"], bg=retro.PANEL, selectcolor="#9FC5FF",
                           activebackground=retro.darker(retro.PANEL), padx=8, pady=2,
                           command=self.update_totals).pack(side="left", fill="x", expand=True, padx=1)

        ctl = tk.Frame(right, bg=retro.PANEL)
        ctl.pack(side="bottom", fill="x", padx=6, pady=(4, 2))
        retro.button(ctl, "+", self.inc, width=3).pack(side="left", padx=1)
        retro.button(ctl, "−", self.dec, width=3).pack(side="left", padx=1)
        retro.button(ctl, "삭제", self.remove).pack(side="left", padx=1)
        retro.button(ctl, "수량 F8", self.ask_qty).pack(side="left", padx=1)
        retro.button(ctl, "전체 지우기 Esc", self.clear, bg="#FFC8C8").pack(side="right", padx=1)

        fr, self.tv = retro.tree(right, ("name", "qty", "price", "amount"),
                                 ("상품", "수량", "단가", "금액"), (150, 44, 76, 86),
                                 ("w", "e", "e", "e"), height=8)
        fr.pack(side="top", fill="both", expand=True, padx=6, pady=2)
        self.tv.bind("<<TreeviewSelect>>", self._on_select)

        # ---- left: category filter + button grid + pager
        left = retro.panel(self.frame, relief="sunken")
        left.pack(side="left", fill="both", expand=True, padx=(4, 2), pady=4)
        self.catbar = tk.Frame(left, bg=retro.PANEL)
        self.catbar.pack(side="top", fill="x", padx=4, pady=4)
        pager = tk.Frame(left, bg=retro.PANEL)
        pager.pack(side="bottom", fill="x", padx=4, pady=(0, 4))
        self.prev_btn = retro.button(pager, "◀ 앞 쪽", lambda: self.turn(-1), font="normal")
        self.prev_btn.pack(side="left")
        self.page_lbl = retro.label(pager, "", font="bold")
        self.page_lbl.pack(side="left", expand=True)
        self.next_btn = retro.button(pager, "다음 쪽 ▶", lambda: self.turn(1), font="normal")
        self.next_btn.pack(side="right")
        self.grid = tk.Frame(left, bg=retro.PANEL)
        self.grid.pack(side="top", fill="both", expand=True, padx=4)
        self.grid.bind("<Configure>", self._on_grid_resize)
        self.empty_lbl = retro.label(self.grid, "아직 상품이 없어요.\nF2 상품 화면에서 상품을 추가해 주세요.",
                                     font="title", fg=retro.GREY_TEXT)

        # ---- keys (work only while this tab is shown, never inside dialogs)
        root = self.app.root
        for n in range(1, 10):
            root.bind_all(str(n), lambda e, n=n: self._digit(e, n), add="+")
        root.bind_all("<Return>", self._enter, add="+")
        root.bind_all("<KP_Enter>", self._enter, add="+")
        root.bind_all("<Escape>", self._escape, add="+")
        self.update_totals()

    # ------------------------------------------------------------ products
    def reload(self):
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
            b = tk.Button(self.grid, text=text, bg=color, activebackground=retro.darker(color),
                          relief="raised", bd=3, font=retro.F["button"], wraplength=BTN_W - 16)
            b.configure(command=lambda pid=pid, b=b: self.add(pid, b))
            self.buttons.append((pid, cat, b, text))
        self._menu = [[p["name"], p["price"], p["is_set"]] for p in quick][:20]
        self._shop = models.shop_name(self.conn)
        self._build_catbar()
        self._cols = 0
        self.layout()
        self.render_cart()
        if removed:
            self.app.flash_status("장바구니에서 숨긴 상품을 뺐어요: " + ", ".join(removed), 6000)

    def _build_catbar(self):
        for b in self.cat_buttons.values():
            b.destroy()
        self.cat_buttons = {}
        cats = ["전체"] + list(dict.fromkeys(c for _, c, _, _ in self.buttons))
        if self.filter not in cats:
            self.filter = "전체"
        for c in cats:
            color = retro.PANEL if c == "전체" else retro.category_color(c)
            b = tk.Button(self.catbar, text=c, bg=color, activebackground=retro.darker(color),
                          bd=3, font=retro.F["bold"], padx=8, command=lambda c=c: self.set_filter(c))
            b.pack(side="left", padx=1)
            self.cat_buttons[c] = b
        self._mark_filter()

    def _mark_filter(self):
        for c, b in self.cat_buttons.items():
            b.configure(relief="sunken" if c == self.filter else "raised")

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
            try:
                idx = self.cart.add(pid, choices=choices or None)
            except models.UserError as e:
                dialogs.warn(str(e), self.app.root)
                return
            self.render_cart(select=idx)
            return
        choices = None
        p = models.get_product(self.conn, pid)
        if p is not None and p["is_set"] and models.set_has_choice(self.conn, pid):
            choices = self.pick_set_menu(p, button)
            if choices is None:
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
        # the numbers the items show on screen right now (1. 에그마요, 3. 망고주스 ...)
        shown = getattr(self, "_shown", [])[:9]
        keys = {pid: i + 1 for i, (pid, *_rest) in enumerate(shown) if pid != GROUP}
        return dialogs.choose_set_group(self.app.root, sets, keys, below=button)

    def selected_index(self):
        sel = self.tv.selection()
        if not sel:
            return None
        iid = sel[0]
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
        if select is not None and 0 <= select < len(self.cart.lines):
            tv.selection_set(f"L{select}")
            tv.see(f"L{select}")
        self.update_totals()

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
        self._with_selected(lambda i: (self.cart.inc(i), self.render_cart(select=i)))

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
    def add_received(self, amount):
        try:
            cur = models.parse_price(self.received.get()) if self.received.get().strip() else 0
        except ValueError:
            cur = 0
        self.received.set(f"{cur + amount:,}")

    def exact_received(self):
        self.received.set(f"{self.cart.total:,}")

    def update_totals(self):
        try:
            self._update_totals()
        finally:
            self.push_display()

    def display_state(self, done=None) -> dict:
        """What the customer screen shows (plain data, sent over the network)."""
        total = self.cart.total
        received = change = None
        if self.pay.get() == "현금" and self.received.get().strip():
            change = cart_mod.calc_change(total, self.received.get())
            if change is not None:
                received = total + change
        return {
            "shop": getattr(self, "_shop", None) or models.shop_name(self.conn),
            "lines": [[("[세트] " if ln.is_set else "") + ln.name, ln.qty, ln.amount,
                       [n for n, _ in ln.parts][:4] if ln.is_set else []]
                      for ln in self.cart.lines],
            "total": total, "pay": self.pay.get(), "received": received, "change": change,
            "menu": getattr(self, "_menu", []), "done": done,
        }

    def push_display(self, done=None):
        if getattr(self.app, "link", None) is not None:
            self.app.push_display(self.display_state(done))

    def _update_totals(self):
        total = self.cart.total
        self.total_lbl.configure(text=retro.won(total))
        cash = self.pay.get() == "현금"
        for w in self.cash_widgets:
            w.configure(state="normal" if cash else "disabled")
        if not cash or not self.received.get().strip():
            self.change_lbl.configure(text="-", fg=retro.GREEN)
            self.total_lbl.configure(fg=retro.GREEN)
            return
        change = cart_mod.calc_change(total, self.received.get())
        if change is None:
            self.change_lbl.configure(text="숫자만", fg=retro.RED)
            self.total_lbl.configure(fg=retro.GREEN)
        elif change < 0:
            self.change_lbl.configure(text=f"{-change:,}원 모자람", fg=retro.RED)
            self.total_lbl.configure(fg=retro.RED)
        else:
            self.change_lbl.configure(text=retro.won(change), fg=retro.GREEN)
            self.total_lbl.configure(fg=retro.GREEN)

    def checkout(self):
        if self.cart.is_empty():
            self.app.flash_status("장바구니가 비어 있어요.")
            return
        pay = self.pay.get()
        change = None
        if pay == "현금" and self.received.get().strip():
            change = cart_mod.calc_change(self.cart.total, self.received.get())
            if change is None:
                dialogs.warn("받은 돈에는 숫자만 넣어 주세요. (예: 10000)", self.app.root)
                return
            if change < 0:
                dialogs.warn(f"받은 돈이 {(-change):,}원 모자라요.", self.app.root)
                return
        slip_id, slip_no, total = self.cart.checkout(pay)
        self.received.set("")
        self.pay.set("현금")
        self.render_cart()
        self.app.mark_changed("slips")
        self.push_display(done={"no": slip_no, "total": total, "change": change})
        msg = f"판매 완료! 전표번호 {slip_no}\n합계 {retro.won(total)}"
        if change is not None:
            msg += f"\n거스름돈 {retro.won(change)}"
        dialogs.info(msg, self.app.root)

    # ---------------------------------------------------------------- keys
    def _active(self, event) -> bool:
        return self.app.current == "sell" and _is_root_event(self.app, event)

    def _digit(self, event, n):
        if not self._active(event) or isinstance(event.widget, (tk.Entry,)):
            return
        shown = getattr(self, "_shown", [])
        if n <= len(shown):
            self.add(shown[n - 1][0], shown[n - 1][2])

    def _enter(self, event):
        if self._active(event) and not isinstance(event.widget, tk.Button):
            self.checkout()

    def _escape(self, event):
        if self._active(event):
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
