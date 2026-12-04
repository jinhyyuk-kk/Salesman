"""② 상품 관리 — normal products, set menus (F9) and Excel import."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

from .. import importer, models
from . import dialogs, filepick, retro
from .main_window import Tab


def _form_row(parent, r, text, widget):
    retro.label(parent, text, font="bold").grid(row=r, column=0, sticky="w", padx=(8, 4), pady=3)
    widget.grid(row=r, column=1, sticky="ew", padx=(0, 8), pady=3)


class ProductsTab(Tab):
    def build(self):
        top = retro.panel(self.frame)
        top.pack(side="top", fill="x", padx=4, pady=(4, 2))
        self.page_btns = {}
        for key, text in (("normal", "일반 상품"), ("set", "세트 메뉴 (F9)"), ("cat", "분류 관리")):
            b = retro.button(top, text, lambda k=key: self.show_page(k), padx=10)
            b.pack(side="left", padx=2, pady=3)
            self.page_btns[key] = b
        self.template_btn = retro.button(top, "빈 양식 받기", self.save_template, font="normal")
        self.template_btn.pack(side="right", padx=2)
        self.import_btn = retro.button(top, "엑셀로 상품 넣기", self.import_excel, bg=retro.OK_BG)
        self.import_btn.pack(side="right", padx=2)

        self.pages = {k: tk.Frame(self.frame, bg=retro.BG) for k in ("normal", "set", "cat")}
        self._build_normal(self.pages["normal"])
        self._build_set(self.pages["set"])
        self._build_cat(self.pages["cat"])
        self.page = None
        self.show_page("normal")

    def show_page(self, key):
        if self.page == key:
            return
        if self.page:
            self.pages[self.page].pack_forget()
        self.page = key
        self.pages[key].pack(fill="both", expand=True)
        for k, b in self.page_btns.items():
            retro.mark(b, k == key)

    def reload(self):
        self.load_categories()
        self.load_normal()
        self.load_sets()

    def has_unsaved(self) -> bool:
        return self._normal_dirty() or self._set_dirty()

    # ================================================================ normal
    def _build_normal(self, page):
        form = retro.panel(page, width=300)
        form.pack(side="right", fill="y", padx=(2, 4), pady=2)
        form.pack_propagate(False)
        left = tk.Frame(page, bg=retro.BG)
        left.pack(side="left", fill="both", expand=True, padx=(4, 2), pady=2)

        bar = tk.Frame(left, bg=retro.BG)
        bar.pack(side="top", fill="x")
        self.show_hidden = tk.BooleanVar(value=False)
        tk.Checkbutton(bar, text="숨긴 상품도 보기", variable=self.show_hidden, bg=retro.BG,
                       font=retro.F["normal"], command=self.load_normal).pack(side="left")
        retro.button(bar, "▼ 버튼 뒤로", lambda: self.move(1), font="normal").pack(side="right", padx=1)
        retro.button(bar, "▲ 버튼 앞으로", lambda: self.move(-1), font="normal").pack(side="right", padx=1)
        fr, self.ptv = retro.tree(left, ("name", "price", "cat", "quick", "state"),
                                  ("상품 이름", "가격", "분류", "빠른 버튼", "상태"),
                                  (200, 90, 90, 80, 70), ("w", "e", "center", "center", "center"))
        fr.pack(fill="both", expand=True, pady=2)
        self.ptv.bind("<<TreeviewSelect>>", self._on_product_select)

        retro.label(form, "상품 정보", font="title").pack(anchor="w", padx=8, pady=(8, 4))
        grid = tk.Frame(form, bg=retro.PANEL)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        self.p_name, self.p_price, self.p_cat = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.p_quick = tk.BooleanVar(value=True)
        _form_row(grid, 0, "이름", retro.entry(grid, var=self.p_name))
        _form_row(grid, 1, "가격(원)", retro.entry(grid, var=self.p_price, justify="right", font="num"))
        catrow = tk.Frame(grid, bg=retro.PANEL)
        self.p_cat_box = ttk.Combobox(catrow, textvariable=self.p_cat, state="readonly", width=10,
                                      font=retro.F["normal"])
        self.p_cat_box.pack(side="left", fill="x", expand=True)
        retro.button(catrow, "+ 새 분류", lambda: self.new_category(self.p_cat), font="small",
                     padx=2).pack(side="left", padx=(3, 0))
        _form_row(grid, 2, "분류", catrow)
        tk.Checkbutton(grid, text="판매 화면에 버튼으로 보이기", variable=self.p_quick, bg=retro.PANEL,
                       font=retro.F["normal"]).grid(row=3, column=0, columnspan=2, sticky="w", padx=6, pady=4)
        retro.label(form, "예) 이름: 콜라 / 가격: 1500 / 분류: 음료", font="small",
                    fg=retro.GREY_TEXT).pack(anchor="w", padx=8)

        btns = tk.Frame(form, bg=retro.PANEL)
        btns.pack(fill="x", padx=6, pady=8)
        for i, (text, fn, bg) in enumerate((("새 상품 추가", self.add_product, retro.OK_BG),
                                            ("고치기", self.edit_product, retro.PANEL),
                                            ("숨기기", self.hide_product, retro.DANGER_BG),
                                            ("다시 보이기", self.show_product, retro.PANEL),
                                            ("입력 비우기", self.clear_normal_form, retro.PANEL))):
            retro.button(btns, text, fn, bg=bg).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        btns.columnconfigure(0, weight=1)
        btns.columnconfigure(1, weight=1)
        self.p_selected = None
        self._p_snapshot = ("", "", "", True)

    def load_normal(self):
        rows = models.list_products(self.conn, include_hidden=self.show_hidden.get(), kind="normal")
        self._prow_ids = [r["id"] for r in rows]
        values, tags = [], []
        for r in rows:
            values.append((r["name"], f"{r['price']:,}", r["category"], "O" if r["is_quick"] else "X",
                           "보임" if r["active"] else "숨김"))
            tags.append(() if r["active"] else ("hidden",))
        retro.fill_tree(self.ptv, values, tags)
        if self.p_selected in self._prow_ids:
            iid = str(self._prow_ids.index(self.p_selected))
            self.ptv.selection_set(iid)
            self.ptv.see(iid)

    def _on_product_select(self, _=None):
        sel = self.ptv.selection()
        if not sel:
            return
        pid = self._prow_ids[int(sel[0])]
        if pid == self.p_selected:
            return
        p = models.get_product(self.conn, pid)
        self.p_selected = pid
        self.p_name.set(p["name"])
        self.p_price.set(str(p["price"]))
        self.p_cat.set(p["category"])
        self.p_quick.set(bool(p["is_quick"]))
        self._p_snapshot = self._normal_form()

    def _normal_form(self):
        return (self.p_name.get().strip(), self.p_price.get().strip(), self.p_cat.get().strip(), self.p_quick.get())

    def _normal_dirty(self):
        return self._normal_form() != self._p_snapshot

    def clear_normal_form(self):
        self.p_selected = None
        self.p_name.set("")
        self.p_price.set("")
        self.p_cat.set(models.DEFAULT_CATEGORY)
        self.p_quick.set(True)
        self._p_snapshot = self._normal_form()
        self.ptv.selection_remove(*self.ptv.selection())

    def add_product(self):
        name, price, cat, quick = self._normal_form()
        try:
            pid = models.add_product(self.conn, name, price, cat or models.DEFAULT_CATEGORY, quick)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self.p_selected = pid
        self._p_snapshot = self._normal_form()
        self.app.mark_changed("products")
        self.app.flash_status(f"'{models.get_product(self.conn, pid)['name']}' 상품을 추가했어요.")

    def _need_selection(self):
        if self.p_selected is None:
            dialogs.info("먼저 왼쪽 목록에서 상품을 골라 주세요.", self.app.root)
            return None
        return self.p_selected

    def edit_product(self):
        pid = self._need_selection()
        if pid is None:
            return
        name, price, cat, quick = self._normal_form()
        try:
            models.update_product(self.conn, pid, name, price, cat or models.DEFAULT_CATEGORY, quick)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self._p_snapshot = self._normal_form()
        self.app.mark_changed("products")
        self.app.flash_status("상품 정보를 고쳤어요.")

    def hide_product(self):
        pid = self._need_selection()
        if pid is None:
            return
        p = models.get_product(self.conn, pid)
        broken = models.sets_broken_by_hiding(self.conn, pid)
        broken_ids = {s["id"] for s in broken}
        choice_only = [s for s in models.sets_containing(self.conn, pid) if s["id"] not in broken_ids]
        if broken:
            names = ", ".join(f"'{s['name']}'" for s in broken)
            msg = f"이 상품은 {names}에 들어 있어요. 그래도 숨길까요?\n(그 세트도 함께 숨겨져요.)"
        else:
            msg = f"'{p['name']}' 상품을 숨길까요?\n(판매 화면에서 안 보여요. 지난 전표는 그대로예요.)"
        if choice_only:
            names = ", ".join(f"'{s['name']}'" for s in choice_only)
            msg += f"\n{names}에서는 고르는 메뉴에서만 빠져요."
        if not dialogs.yesno(msg, self.app.root):
            return
        models.hide_product(self.conn, pid)
        self.app.mark_changed("products")

    def show_product(self):
        pid = self._need_selection()
        if pid is None:
            return
        try:
            models.show_product(self.conn, pid)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self.app.mark_changed("products")

    def move(self, direction):
        pid = self.s_selected if self.page == "set" else self.p_selected
        if pid is None:
            dialogs.info("먼저 상품을 골라 주세요.", self.app.root)
            return
        if not models.move_quick(self.conn, pid, direction):
            self.app.flash_status("더 옮길 수 없어요. (빠른 버튼으로 보이는 상품만 옮길 수 있어요.)")
            return
        self.app.mark_changed("products")

    # ================================================================== set
    def _build_set(self, page):
        form = retro.panel(page, width=420)
        form.pack(side="right", fill="y", padx=(2, 4), pady=2)
        form.pack_propagate(False)
        left = tk.Frame(page, bg=retro.BG)
        left.pack(side="left", fill="both", expand=True, padx=(4, 2), pady=2)
        bar = tk.Frame(left, bg=retro.BG)
        bar.pack(side="top", fill="x")
        self.show_hidden_sets = tk.BooleanVar(value=False)
        tk.Checkbutton(bar, text="숨긴 세트도 보기", variable=self.show_hidden_sets, bg=retro.BG,
                       font=retro.F["normal"], command=self.load_sets).pack(side="left")
        retro.button(bar, "▼", lambda: self.move(1), font="normal").pack(side="right", padx=1)
        retro.button(bar, "▲", lambda: self.move(-1), font="normal").pack(side="right", padx=1)
        fr, self.stv = retro.tree(left, ("name", "price", "regular", "state"),
                                  ("세트 이름", "세트 가격", "정가 합계", "상태"),
                                  (170, 85, 85, 60), ("w", "e", "e", "center"))
        fr.pack(fill="both", expand=True, pady=2)
        self.stv.bind("<<TreeviewSelect>>", self._on_set_select)

        retro.label(form, "세트 정보", font="title").pack(anchor="w", padx=8, pady=(6, 2))
        grid = tk.Frame(form, bg=retro.PANEL)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        self.s_name, self.s_price = tk.StringVar(), tk.StringVar()
        self.s_cat = tk.StringVar(value=models.SET_CATEGORY)
        self.s_quick = tk.BooleanVar(value=True)
        _form_row(grid, 0, "세트 이름", retro.entry(grid, var=self.s_name))
        _form_row(grid, 1, "세트 가격(원)", retro.entry(grid, var=self.s_price, justify="right", font="num"))
        scat = tk.Frame(grid, bg=retro.PANEL)
        self.s_cat_box = ttk.Combobox(scat, textvariable=self.s_cat, state="readonly", width=10,
                                      font=retro.F["normal"])
        self.s_cat_box.pack(side="left", fill="x", expand=True)
        retro.button(scat, "+ 새 분류", lambda: self.new_category(self.s_cat), font="small",
                     padx=2).pack(side="left", padx=(3, 0))
        _form_row(grid, 2, "분류", scat)
        tk.Checkbutton(grid, text="판매 화면에 버튼으로 보이기", variable=self.s_quick, bg=retro.PANEL,
                       font=retro.F["normal"]).grid(row=3, column=0, columnspan=2, sticky="w", padx=6)
        self.s_price.trace_add("write", lambda *_: self.update_discount())

        retro.label(form, "구성품", font="bold").pack(anchor="w", padx=8, pady=(4, 0))
        pick = tk.Frame(form, bg=retro.PANEL)
        pick.pack(fill="x", padx=8, pady=2)
        self.comp_pick = tk.StringVar()
        self.comp_box = ttk.Combobox(pick, textvariable=self.comp_pick, state="readonly", font=retro.F["normal"])
        self.comp_box.pack(side="top", fill="x")
        pb = tk.Frame(pick, bg=retro.PANEL)
        pb.pack(side="top", fill="x", pady=(2, 0))
        retro.button(pb, "구성품 추가", self.add_component, bg=retro.OK_BG, font="normal").pack(
            side="left", fill="x", expand=True, padx=(0, 2))
        retro.button(pb, "고르는 메뉴로 추가", self.add_choice, bg=retro.INFO_BG, font="normal").pack(
            side="left", fill="x", expand=True)
        fr2, self.ctv = retro.tree(form, ("name", "qty", "price"), ("상품", "수량", "정가"),
                                   (210, 40, 110), ("w", "e", "e"), height=5)
        fr2.pack(fill="both", expand=True, padx=8, pady=2)
        cb = tk.Frame(form, bg=retro.PANEL)
        cb.pack(fill="x", padx=8)
        retro.button(cb, "+", lambda: self.comp_qty(1), width=3).pack(side="left", padx=1)
        retro.button(cb, "−", lambda: self.comp_qty(-1), width=3).pack(side="left", padx=1)
        retro.button(cb, "빼기", self.remove_component).pack(side="left", padx=1)
        retro.label(form, "손님이 고르는 메뉴(예: 콜라/사이다): 아래 줄을 누르고 → 위에서 상품 고르고 "
                    "→ [고르는 메뉴로 추가]", font="small", fg=retro.GREY_TEXT, justify="left",
                    wraplength=400).pack(anchor="w", padx=8)
        self.discount_lbl = tk.Label(form, text="", bg=retro.PANEL, font=retro.F["bold"], anchor="w",
                                     justify="left", wraplength=400, relief="flat", bd=1)
        self.discount_lbl.pack(fill="x", padx=8, pady=4)

        btns = tk.Frame(form, bg=retro.PANEL)
        btns.pack(fill="x", padx=6, pady=(0, 6))
        for i, (text, fn, bg) in enumerate((("새 세트로 저장", self.add_set, retro.OK_BG),
                                            ("고치기", self.edit_set, retro.PANEL),
                                            ("숨기기", self.hide_set, retro.DANGER_BG),
                                            ("다시 보이기", self.show_set, retro.PANEL),
                                            ("새로 만들기 (비우기)", self.clear_set_form, retro.PANEL))):
            retro.button(btns, text, fn, bg=bg).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        btns.columnconfigure(0, weight=1)
        btns.columnconfigure(1, weight=1)
        self.s_selected = None
        # one entry per slot: [[option product ids], qty]. One id = fixed part,
        # several = the customer picks one of them when the set is sold.
        self.comps: list[list] = []
        self._s_snapshot = self._set_form()

    def load_sets(self):
        rows = models.list_products(self.conn, include_hidden=self.show_hidden_sets.get(), kind="set")
        self._srow_ids = [r["id"] for r in rows]
        values, tags = [], []
        for r in rows:
            lo, hi = models.regular_range(self.conn, models.set_components(self.conn, r["id"]))
            values.append((r["name"], f"{r['price']:,}", f"{lo:,}" if lo == hi else f"{lo:,}~{hi:,}",
                           "보임" if r["active"] else "숨김"))
            tags.append(() if r["active"] else ("hidden",))
        retro.fill_tree(self.stv, values, tags)
        normals = models.list_products(self.conn, kind="normal")
        self._pick_ids = [p["id"] for p in normals]
        self.comp_box.configure(values=[f"{p['name']} ({p['price']:,}원)" for p in normals])
        if self.s_selected in self._srow_ids:
            self.stv.selection_set(str(self._srow_ids.index(self.s_selected)))
        self.render_components()

    def _on_set_select(self, _=None):
        sel = self.stv.selection()
        if not sel:
            return
        sid = self._srow_ids[int(sel[0])]
        if sid == self.s_selected:
            return
        p = models.get_product(self.conn, sid)
        self.s_selected = sid
        self.s_name.set(p["name"])
        self.s_price.set(str(p["price"]))
        self.s_cat.set(p["category"])
        self.s_quick.set(bool(p["is_quick"]))
        self.comps = [[[o["product_id"] for o in s["options"]], s["qty"]]
                      for s in models.get_set_slots(self.conn, sid)]
        self.render_components()
        self._s_snapshot = self._set_form()

    def _set_form(self):
        return (self.s_name.get().strip(), self.s_price.get().strip(), self.s_cat.get().strip(),
                self.s_quick.get(), tuple((tuple(o), q) for o, q in self.comps))

    def _set_dirty(self):
        return self._set_form() != self._s_snapshot

    def _components_arg(self):
        """self.comps in the form models.create_set takes."""
        return [(o[0], q) if len(o) == 1 else (list(o), q) for o, q in self.comps]

    def render_components(self, select=None):
        tv = self.ctv
        old = tv.selection()
        tv.delete(*tv.get_children())
        for i, (opts, qty) in enumerate(self.comps):
            ps = [models.get_product(self.conn, pid) for pid in opts]
            names = [p["name"] if p else "?" for p in ps]
            prices = [p["price"] if p else 0 for p in ps]
            if len(opts) == 1:
                tv.insert("", "end", iid=f"s{i}", values=(names[0], qty, f"{prices[0] * qty:,}"),
                          tags=(retro.stripe(i),))
                continue
            lo, hi = min(prices) * qty, max(prices) * qty
            tv.insert("", "end", iid=f"s{i}", open=True,
                      values=(f"[고르기] {' / '.join(names)}", qty, f"{lo:,}" if lo == hi else f"{lo:,}~{hi:,}"),
                      tags=(retro.stripe(i),))
            for j, (n, pr) in enumerate(zip(names, prices)):
                tv.insert(f"s{i}", "end", iid=f"s{i}o{j}", values=(f"    └ {n}", "", f"{pr:,}"),
                          tags=(retro.stripe(i), "part"))
        want = select if select is not None else (old[0] if old else None)
        if want and tv.exists(want):
            tv.selection_set(want)
            tv.see(want)
        self.update_discount()

    def update_discount(self):
        comps = self._components_arg()
        regular = models.regular_range(self.conn, comps)
        try:
            price = models.parse_price(self.s_price.get())
        except ValueError:
            lo, hi = regular
            reg = retro.won(lo) if lo == hi else f"{lo:,}~{retro.won(hi)}"
            self.discount_lbl.configure(text=f"정가 합계 {reg} → 세트 가격을 넣어 주세요.", bg=retro.PANEL)
            return
        units = sum(q for _, q in self.comps)
        text = models.set_discount_text(regular, price)
        if units < 2:
            text += "\n세트에는 상품이 2개 이상 들어가야 해요."
        self.discount_lbl.configure(text=text, bg=retro.WARN_BG if price > regular[1] or units < 2 else retro.OK_BG)

    def _picked(self):
        i = self.comp_box.current()
        if i < 0:
            dialogs.info("먼저 위 칸에서 넣을 상품을 골라 주세요.", self.app.root)
            return None
        return self._pick_ids[i]

    def add_component(self):
        """Add a fixed part (the same product again = qty + 1)."""
        pid = self._picked()
        if pid is None:
            return
        for i, c in enumerate(self.comps):
            if c[0] == [pid]:
                c[1] += 1
                self.render_components(select=f"s{i}")
                return
        self.comps.append([[pid], 1])
        self.render_components(select=f"s{len(self.comps) - 1}")

    def add_choice(self):
        """Add the picked product as another menu the customer can choose in
        the selected row (e.g. 콜라 row + 사이다 → 콜라 / 사이다 중 고르기)."""
        pid = self._picked()
        if pid is None:
            return
        i = self._sel_slot(quiet=True)
        if i is None:
            dialogs.info("먼저 아래 목록에서 메뉴를 더할 줄을 골라 주세요.\n"
                         "(예: '콜라' 줄을 고르고 '사이다'를 더하면 둘 중 하나를 골라요.)", self.app.root)
            return
        opts = self.comps[i][0]
        if pid in opts:
            dialogs.info("그 상품은 이미 이 줄에 있어요.", self.app.root)
            return
        opts.append(pid)
        self.render_components(select=f"s{i}")

    def _sel_slot(self, quiet=False):
        sel = self.ctv.selection()
        if not sel:
            if len(self.comps) == 1:
                return 0
            if not quiet:
                dialogs.info("먼저 구성품을 골라 주세요.", self.app.root)
            return None
        return int(sel[0][1:].split("o")[0])

    def comp_qty(self, step):
        i = self._sel_slot()
        if i is None:
            return
        self.comps[i][1] += step
        if self.comps[i][1] <= 0:
            del self.comps[i]
            self.render_components(select="")
            return
        self.render_components(select=f"s{i}")

    def remove_component(self):
        sel = self.ctv.selection()
        if sel and "o" in sel[0]:              # one menu of a choice row
            i, j = (int(x) for x in sel[0][1:].split("o"))
            del self.comps[i][0][j]
            self.render_components(select=f"s{i}")
            return
        i = self._sel_slot()
        if i is None:
            return
        del self.comps[i]
        self.render_components(select="")

    def clear_set_form(self):
        self.s_selected = None
        self.s_name.set("")
        self.s_price.set("")
        self.s_cat.set(models.SET_CATEGORY)
        self.s_quick.set(True)
        self.comps = []
        self.render_components()
        self._s_snapshot = self._set_form()
        self.stv.selection_remove(*self.stv.selection())

    def add_set(self):
        name, price, cat, quick, comps = self._set_form()
        try:
            sid = models.create_set(self.conn, name, price, self._components_arg(), cat or models.SET_CATEGORY,
                                    quick)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self.s_selected = sid
        self._s_snapshot = self._set_form()
        self.app.mark_changed("products")
        self.app.flash_status("새 세트를 저장했어요.")

    def edit_set(self):
        if self.s_selected is None:
            dialogs.info("먼저 왼쪽 목록에서 세트를 골라 주세요.", self.app.root)
            return
        name, price, cat, quick, comps = self._set_form()
        try:
            models.update_set(self.conn, self.s_selected, name, price, self._components_arg(),
                              cat or models.SET_CATEGORY, quick)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self._s_snapshot = self._set_form()
        self.app.mark_changed("products")
        self.app.flash_status("세트를 고쳤어요. 지난 전표는 그대로예요.")

    def hide_set(self):
        if self.s_selected is None:
            dialogs.info("먼저 왼쪽 목록에서 세트를 골라 주세요.", self.app.root)
            return
        if dialogs.yesno("이 세트를 숨길까요? (판매 화면에서 안 보여요.)", self.app.root):
            models.hide_product(self.conn, self.s_selected)
            self.app.mark_changed("products")

    def show_set(self):
        if self.s_selected is None:
            dialogs.info("먼저 왼쪽 목록에서 세트를 골라 주세요.", self.app.root)
            return
        try:
            models.show_product(self.conn, self.s_selected)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self.app.mark_changed("products")

    # ============================================================ categories
    def _build_cat(self, page):
        form = retro.panel(page, width=320)
        form.pack(side="right", fill="y", padx=(2, 4), pady=2)
        form.pack_propagate(False)
        left = tk.Frame(page, bg=retro.BG)
        left.pack(side="left", fill="both", expand=True, padx=(4, 2), pady=2)
        bar = tk.Frame(left, bg=retro.BG)
        bar.pack(side="top", fill="x")
        retro.label(bar, "판매 화면의 분류 버튼이 이 순서로 나와요.", bg=retro.BG).pack(side="left")
        retro.button(bar, "▼ 뒤로", lambda: self.move_category(1), font="normal").pack(side="right", padx=1)
        retro.button(bar, "▲ 앞으로", lambda: self.move_category(-1), font="normal").pack(side="right", padx=1)
        fr, self.cattv = retro.tree(left, ("name", "count"), ("분류 이름", "상품 수"), (220, 90), ("w", "e"))
        fr.pack(fill="both", expand=True, pady=2)
        self.cattv.bind("<<TreeviewSelect>>", self._on_cat_select)

        retro.label(form, "분류", font="title").pack(anchor="w", padx=8, pady=(8, 4))
        row = tk.Frame(form, bg=retro.PANEL)
        row.pack(fill="x", padx=8)
        retro.label(row, "이름", font="bold").pack(side="left")
        self.cat_name = tk.StringVar()
        e = retro.entry(row, var=self.cat_name)
        e.pack(side="left", fill="x", expand=True, padx=(6, 0))
        e.bind("<Return>", lambda _: self.add_category())
        retro.label(form, "예) 아이스크림, 문구, 체험", font="small", fg=retro.GREY_TEXT).pack(anchor="w", padx=8)
        btns = tk.Frame(form, bg=retro.PANEL)
        btns.pack(fill="x", padx=6, pady=8)
        for i, (text, fn, bg) in enumerate((("분류 추가", self.add_category, retro.OK_BG),
                                            ("이름 바꾸기", self.rename_category, retro.PANEL),
                                            ("지우기", self.delete_category, retro.DANGER_BG))):
            retro.button(btns, text, fn, bg=bg).grid(row=0, column=i, sticky="ew", padx=2)
            btns.columnconfigure(i, weight=1)
        retro.label(form, "'기타'와 '세트'는 바꾸거나 지울 수 없어요.\n분류를 지우면 그 분류의 상품은 '기타'로 가요.",
                    font="small", fg=retro.GREY_TEXT, justify="left").pack(anchor="w", padx=8)
        self.cat_selected = None

    def load_categories(self):
        rows = models.list_categories(self.conn)
        self._cat_names = [r["name"] for r in rows]
        retro.fill_tree(self.cattv, [(r["name"], f"{r['n']}개") for r in rows])
        if self.cat_selected in self._cat_names:
            iid = str(self._cat_names.index(self.cat_selected))
            self.cattv.selection_set(iid)
            self.cattv.see(iid)
        normal = [n for n in self._cat_names if n != models.SET_CATEGORY]
        self.p_cat_box.configure(values=normal)
        self.s_cat_box.configure(values=self._cat_names)
        if not self.p_cat.get():
            self.p_cat.set(models.DEFAULT_CATEGORY)

    def _on_cat_select(self, _=None):
        sel = self.cattv.selection()
        if sel:
            self.cat_selected = self._cat_names[int(sel[0])]
            self.cat_name.set(self.cat_selected)

    def _cats_changed(self, select=None):
        if select is not None:
            self.cat_selected = select
        self.app.mark_changed("products")
        self.load_categories()

    def add_category(self):
        try:
            name = models.add_category(self.conn, self.cat_name.get())
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self._cats_changed(name)
        self.app.flash_status(f"'{name}' 분류를 만들었어요.")

    def new_category(self, var):
        """'+ 새 분류' next to a product/set form: make it and pick it."""
        text = dialogs.ask_text(self.app.root, "새 분류 이름을 넣어 주세요. (예: 아이스크림)", width=16)
        if text is None:
            return
        try:
            name = models.add_category(self.conn, text)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self._cats_changed()
        var.set(name)

    def rename_category(self):
        if self.cat_selected is None:
            dialogs.info("먼저 왼쪽 목록에서 분류를 골라 주세요.", self.app.root)
            return
        try:
            name = models.rename_category(self.conn, self.cat_selected, self.cat_name.get())
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self._cats_changed(name)
        self.app.flash_status("분류 이름을 바꿨어요.")

    def delete_category(self):
        name = self.cat_selected
        if name is None:
            dialogs.info("먼저 왼쪽 목록에서 분류를 골라 주세요.", self.app.root)
            return
        if name in models.FIXED_CATEGORIES:
            dialogs.warn(f"'{name}' 분류는 지울 수 없어요.", self.app.root)
            return
        n = next((r["n"] for r in models.list_categories(self.conn) if r["name"] == name), 0)
        msg = f"'{name}' 분류를 지울까요?"
        if n:
            msg += f"\n이 분류의 상품 {n}개는 '기타'로 옮겨져요."
        if not dialogs.yesno(msg, self.app.root):
            return
        try:
            models.delete_category(self.conn, name)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self.cat_name.set("")
        self.cat_selected = None
        self._cats_changed()

    def move_category(self, direction):
        if self.cat_selected is None:
            dialogs.info("먼저 왼쪽 목록에서 분류를 골라 주세요.", self.app.root)
            return
        if models.move_category(self.conn, self.cat_selected, direction):
            self._cats_changed()

    # =============================================================== import
    def save_template(self):
        path = filepick.ask_save(self.app.root, "빈 양식 저장", "상품_양식.xlsx", ".xlsx", "엑셀 파일")
        if not path:
            return
        self.app.run_job(lambda c: importer.make_template(path), button=self.template_btn,
                         status="양식 만드는 중…", name="template",
                         on_done=lambda p: dialogs.info(f"빈 양식을 저장했어요.\n{p}", self.app.root))

    def import_excel(self):
        path = filepick.ask_open(self.app.root, "상품 엑셀 파일 고르기", (".xlsx",), "엑셀 파일")
        if not path:
            return
        self.app.run_job(lambda c: importer.read_file(path, c), button=self.import_btn,
                         status="엑셀 읽는 중…", name="import-read",
                         on_done=lambda plan: ImportPreview(self, plan, os.path.basename(path)).show_first_problem())

    def apply_import(self, plan, update_existing, button):
        def done(res):
            self.app.mark_changed("products")
            dialogs.info(importer.result_text(res), self.app.root)
        self.app.run_job(lambda c: importer.apply_plan(c, plan, update_existing), button=button,
                         status="상품 넣는 중…", write=True, name="import-apply", on_done=done)


class ImportPreview(tk.Toplevel):
    """Preview of an Excel import: status per row, duplicate option, confirm."""

    def __init__(self, tab: ProductsTab, plan: importer.ImportPlan, filename: str):
        super().__init__(tab.app.root)
        self.withdraw()            # shown once placed (Windows: a frameless window else opens at 0,0)
        self.tab, self.plan = tab, plan
        self.title("엑셀로 상품 넣기 - 미리 보기")
        self.configure(bg=retro.PANEL)
        retro.titlebar(self, "엑셀로 상품 넣기 - 미리 보기", self.destroy)
        root = tab.app.root
        w, h = min(900, root.winfo_screenwidth()), min(560, root.winfo_screenheight() - 40)
        x = root.winfo_rootx() + (root.winfo_width() - w) // 2
        y = root.winfo_rooty() + (root.winfo_height() - h) // 3
        h = min(h, retro.work_area(root, x + w // 2, y)[3] - retro.work_area(root, x + w // 2, y)[1] - 8)
        x, y = retro.fit_inside(root, x, y, w, h)        # never under the taskbar
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.transient(root)
        retro.label(self, f"파일: {filename}", font="bold").pack(anchor="w", padx=10, pady=(8, 2))
        self.summary = retro.label(self, plan.summary_text(), font="title")
        self.summary.pack(anchor="w", padx=10)

        bottom = tk.Frame(self, bg=retro.PANEL)
        bottom.pack(side="bottom", fill="x", padx=10, pady=8)
        opt = tk.Frame(self, bg=retro.PANEL)
        opt.pack(side="bottom", fill="x", padx=10)
        self.update_existing = tk.BooleanVar(value=False)
        for val, text in ((False, "이미 있는 상품은 건너뛰기"), (True, "이미 있는 상품은 새 가격으로 바꾸기")):
            retro.radio(opt, text, val, self.update_existing, font="bold").pack(side="left", padx=(0, 8))

        # full text of the selected row's note (long messages do not fit the column)
        self.detail = tk.Label(self, text="", bg=retro.WHITE, fg=retro.ERROR_FG, font=retro.F["bold"],
                               anchor="w", justify="left", wraplength=860, relief="flat", bd=2,
                               height=2, padx=6)
        self.detail.pack(side="bottom", fill="x", padx=10, pady=(0, 4))
        fr, tv = retro.tree(self, ("row", "kind", "name", "price", "status", "note"),
                            ("줄", "종류", "이름", "가격", "상태", "설명"),
                            (40, 46, 130, 70, 76, 480), ("e", "center", "w", "e", "center", "w"))
        fr.pack(fill="both", expand=True, padx=10, pady=6)
        self.tv = tv
        tv.bind("<<TreeviewSelect>>", self._on_select)
        rows, tags = [], []
        for msg in plan.errors:
            rows.append(("", "", "", "", "문제 있음", msg))
            tags.append(("error",))
        for p in plan.products:
            note = p.message
            if p.status == "changed":
                note = f"{p.old_price:,}원 → {p.price:,}원"
            rows.append((p.row, "상품", p.name, f"{p.price:,}" if p.price is not None else "",
                         importer.STATUS_TEXT[p.status], note))
            tags.append(("error",) if p.status == "error" else ())
        for s in plan.sets:
            note = s.message or importer.components_text(s.components)
            rows.append((s.row, "세트", s.name, f"{s.price:,}" if s.price is not None else "",
                         importer.STATUS_TEXT[s.status], note))
            tags.append(("error",) if s.status == "error" else ())
        retro.fill_tree(tv, rows, tags)
        self._rows, self._tags = rows, tags

        has_ok = any(x.status in ("new", "changed") for x in plan.products + plan.sets)
        if plan.problem_count:
            self.go_btn = retro.button(bottom, "문제 있는 줄 빼고 넣기", self.confirm, bg=retro.PRIMARY)
        else:
            self.go_btn = retro.button(bottom, "넣기", self.confirm, bg=retro.OK_BG, width=10)
        self.go_btn.pack(side="left")
        if not has_ok:
            self.go_btn.configure(state="disabled")
        retro.button(bottom, "취소", self.destroy, width=8).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())
        self.deiconify()
        self.lift()
        try:
            self.attributes("-topmost", True)    # never hidden behind the main window
        except tk.TclError:
            pass
        retro.force_focus(self)

    def _on_select(self, _=None):
        sel = self.tv.selection()
        if not sel:
            return
        i = int(sel[0])
        note = self._rows[i][5]
        err = "error" in self._tags[i]
        self.detail.configure(text=note, fg=retro.ERROR_FG if err else retro.BLACK)

    def select_row(self, name):
        for i, row in enumerate(self._rows):
            if row[2] == name:
                self.tv.selection_set(str(i))
                self.tv.see(str(i))
                self._on_select()
                return

    def show_first_problem(self):
        """Select the first row with a problem so its full message is shown."""
        for i, tg in enumerate(self._tags):
            if "error" in tg:
                self.tv.selection_set(str(i))
                self.tv.see(str(i))
                self._on_select()
                return

    def confirm(self):
        upd = self.update_existing.get()
        msg = "상품을 넣을까요? 넣기 전에 자동으로 백업을 만들어요."
        if upd and self.plan.count("changed"):
            msg = (f"이미 있는 상품 {self.plan.count('changed')}개의 가격이 바뀌어요.\n" + msg)
        if not dialogs.yesno(msg, self):
            return
        self.tab.apply_import(self.plan, upd, self.go_btn)
        self.destroy()
