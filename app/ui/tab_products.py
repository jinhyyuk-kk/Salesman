"""② 상품 관리 — normal products, set menus (F9) and Excel import."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, ttk

from .. import importer, models
from . import dialogs, retro
from .main_window import Tab


def _form_row(parent, r, text, widget):
    retro.label(parent, text, font="bold").grid(row=r, column=0, sticky="w", padx=(8, 4), pady=3)
    widget.grid(row=r, column=1, sticky="ew", padx=(0, 8), pady=3)


class ProductsTab(Tab):
    def build(self):
        top = retro.panel(self.frame)
        top.pack(side="top", fill="x", padx=4, pady=(4, 2))
        self.page_btns = {}
        for key, text in (("normal", "일반 상품"), ("set", "세트 메뉴 (F9)")):
            b = retro.button(top, text, lambda k=key: self.show_page(k), padx=10)
            b.pack(side="left", padx=2, pady=3)
            self.page_btns[key] = b
        self.template_btn = retro.button(top, "빈 양식 받기", self.save_template, font="normal")
        self.template_btn.pack(side="right", padx=2)
        self.import_btn = retro.button(top, "엑셀로 상품 넣기", self.import_excel, bg="#CFF2C2")
        self.import_btn.pack(side="right", padx=2)

        self.pages = {"normal": tk.Frame(self.frame, bg=retro.BG), "set": tk.Frame(self.frame, bg=retro.BG)}
        self._build_normal(self.pages["normal"])
        self._build_set(self.pages["set"])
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
            b.configure(relief="sunken" if k == key else "raised",
                        bg="#9FC5FF" if k == key else retro.PANEL)

    def reload(self):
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
        self.p_cat_box = ttk.Combobox(grid, textvariable=self.p_cat, font=retro.F["normal"])
        _form_row(grid, 2, "분류", self.p_cat_box)
        tk.Checkbutton(grid, text="판매 화면에 버튼으로 보이기", variable=self.p_quick, bg=retro.PANEL,
                       font=retro.F["normal"]).grid(row=3, column=0, columnspan=2, sticky="w", padx=6, pady=4)
        retro.label(form, "예) 이름: 콜라 / 가격: 1500 / 분류: 음료", font="small",
                    fg=retro.GREY_TEXT).pack(anchor="w", padx=8)

        btns = tk.Frame(form, bg=retro.PANEL)
        btns.pack(fill="x", padx=6, pady=8)
        for i, (text, fn, bg) in enumerate((("새 상품 추가", self.add_product, "#CFF2C2"),
                                            ("고치기", self.edit_product, retro.PANEL),
                                            ("숨기기", self.hide_product, "#FFC8C8"),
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
        self.p_cat_box.configure(values=models.categories(self.conn) or ["음료", "과자", "음식", "기타"])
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
        self.p_cat.set("")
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
        sets = models.sets_containing(self.conn, pid)
        if sets:
            names = ", ".join(f"'{s['name']}'" for s in sets)
            msg = f"이 상품은 {names}에 들어 있어요. 그래도 숨길까요?\n(그 세트도 함께 숨겨져요.)"
        else:
            msg = f"'{p['name']}' 상품을 숨길까요?\n(판매 화면에서 안 보여요. 지난 전표는 그대로예요.)"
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
        _form_row(grid, 2, "분류", retro.entry(grid, var=self.s_cat))
        tk.Checkbutton(grid, text="판매 화면에 버튼으로 보이기", variable=self.s_quick, bg=retro.PANEL,
                       font=retro.F["normal"]).grid(row=3, column=0, columnspan=2, sticky="w", padx=6)
        self.s_price.trace_add("write", lambda *_: self.update_discount())

        retro.label(form, "구성품", font="bold").pack(anchor="w", padx=8, pady=(4, 0))
        pick = tk.Frame(form, bg=retro.PANEL)
        pick.pack(fill="x", padx=8, pady=2)
        self.comp_pick = tk.StringVar()
        self.comp_box = ttk.Combobox(pick, textvariable=self.comp_pick, state="readonly", font=retro.F["normal"])
        self.comp_box.pack(side="left", fill="x", expand=True)
        retro.button(pick, "구성품 추가", self.add_component, bg="#CFF2C2", font="normal").pack(side="left", padx=(4, 0))
        fr2, self.ctv = retro.tree(form, ("name", "qty", "price"), ("상품", "수량", "정가"),
                                   (190, 60, 90), ("w", "e", "e"), height=5)
        fr2.pack(fill="both", expand=True, padx=8, pady=2)
        cb = tk.Frame(form, bg=retro.PANEL)
        cb.pack(fill="x", padx=8)
        retro.button(cb, "+", lambda: self.comp_qty(1), width=3).pack(side="left", padx=1)
        retro.button(cb, "−", lambda: self.comp_qty(-1), width=3).pack(side="left", padx=1)
        retro.button(cb, "빼기", self.remove_component).pack(side="left", padx=1)
        self.discount_lbl = tk.Label(form, text="", bg=retro.PANEL, font=retro.F["bold"], anchor="w",
                                     justify="left", wraplength=400, relief="sunken", bd=1)
        self.discount_lbl.pack(fill="x", padx=8, pady=4)

        btns = tk.Frame(form, bg=retro.PANEL)
        btns.pack(fill="x", padx=6, pady=(0, 6))
        for i, (text, fn, bg) in enumerate((("새 세트로 저장", self.add_set, "#CFF2C2"),
                                            ("고치기", self.edit_set, retro.PANEL),
                                            ("숨기기", self.hide_set, "#FFC8C8"),
                                            ("다시 보이기", self.show_set, retro.PANEL),
                                            ("새로 만들기 (비우기)", self.clear_set_form, retro.PANEL))):
            retro.button(btns, text, fn, bg=bg).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        btns.columnconfigure(0, weight=1)
        btns.columnconfigure(1, weight=1)
        self.s_selected = None
        self.comps: list[list[int]] = []   # [[product_id, qty]]
        self._s_snapshot = self._set_form()

    def load_sets(self):
        rows = models.list_products(self.conn, include_hidden=self.show_hidden_sets.get(), kind="set")
        self._srow_ids = [r["id"] for r in rows]
        values, tags = [], []
        for r in rows:
            comps = [(c["product_id"], c["qty"]) for c in models.get_set_items(self.conn, r["id"])]
            values.append((r["name"], f"{r['price']:,}", f"{models.regular_total(self.conn, comps):,}",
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
        self.comps = [[c["product_id"], c["qty"]] for c in models.get_set_items(self.conn, sid)]
        self.render_components()
        self._s_snapshot = self._set_form()

    def _set_form(self):
        return (self.s_name.get().strip(), self.s_price.get().strip(), self.s_cat.get().strip(),
                self.s_quick.get(), tuple(tuple(c) for c in self.comps))

    def _set_dirty(self):
        return self._set_form() != self._s_snapshot

    def render_components(self):
        rows = []
        for pid, qty in self.comps:
            p = models.get_product(self.conn, pid)
            rows.append((p["name"] if p else "?", qty, f"{(p['price'] if p else 0) * qty:,}"))
        sel = self.ctv.selection()
        retro.fill_tree(self.ctv, rows)
        if sel and sel[0] in self.ctv.get_children():
            self.ctv.selection_set(sel[0])
        self.update_discount()

    def update_discount(self):
        regular = models.regular_total(self.conn, self.comps)
        try:
            price = models.parse_price(self.s_price.get())
        except ValueError:
            self.discount_lbl.configure(text=f"정가 합계 {retro.won(regular)} → 세트 가격을 넣어 주세요.",
                                        bg=retro.PANEL)
            return
        units = sum(q for _, q in self.comps)
        text = models.set_discount_text(regular, price)
        if units < 2:
            text += "\n세트에는 상품이 2개 이상 들어가야 해요."
        self.discount_lbl.configure(text=text, bg=retro.WARN_BG if price > regular or units < 2 else "#E8FFE0")

    def add_component(self):
        i = self.comp_box.current()
        if i < 0:
            dialogs.info("먼저 넣을 상품을 골라 주세요.", self.app.root)
            return
        pid = self._pick_ids[i]
        for c in self.comps:
            if c[0] == pid:
                c[1] += 1
                break
        else:
            self.comps.append([pid, 1])
        self.render_components()

    def _sel_comp(self):
        sel = self.ctv.selection()
        if not sel:
            if len(self.comps) == 1:
                return 0
            dialogs.info("먼저 구성품을 골라 주세요.", self.app.root)
            return None
        return int(sel[0])

    def comp_qty(self, step):
        i = self._sel_comp()
        if i is None:
            return
        self.comps[i][1] += step
        if self.comps[i][1] <= 0:
            del self.comps[i]
        self.render_components()

    def remove_component(self):
        i = self._sel_comp()
        if i is None:
            return
        del self.comps[i]
        self.render_components()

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
            sid = models.create_set(self.conn, name, price, list(comps), cat or models.SET_CATEGORY, quick)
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
            models.update_set(self.conn, self.s_selected, name, price, list(comps), cat or models.SET_CATEGORY, quick)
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

    # =============================================================== import
    def save_template(self):
        path = filedialog.asksaveasfilename(parent=self.app.root, title="빈 양식 저장",
                                            initialfile="상품_양식.xlsx", defaultextension=".xlsx",
                                            filetypes=[("엑셀 파일", "*.xlsx")])
        if not path:
            return
        self.app.run_job(lambda c: importer.make_template(path), button=self.template_btn,
                         status="양식 만드는 중…", name="template",
                         on_done=lambda p: dialogs.info(f"빈 양식을 저장했어요.\n{p}", self.app.root))

    def import_excel(self):
        path = filedialog.askopenfilename(parent=self.app.root, title="상품 엑셀 파일 고르기",
                                          filetypes=[("엑셀 파일", "*.xlsx")])
        if not path:
            return
        self.app.run_job(lambda c: importer.read_file(path, c), button=self.import_btn,
                         status="엑셀 읽는 중…", name="import-read",
                         on_done=lambda plan: ImportPreview(self, plan, os.path.basename(path)))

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
        self.tab, self.plan = tab, plan
        self.title("엑셀로 상품 넣기 - 미리 보기")
        self.configure(bg=retro.PANEL)
        self.geometry("760x520")
        self.transient(tab.app.root)
        retro.label(self, f"파일: {filename}", font="bold").pack(anchor="w", padx=10, pady=(8, 2))
        self.summary = retro.label(self, plan.summary_text(), font="title")
        self.summary.pack(anchor="w", padx=10)

        bottom = tk.Frame(self, bg=retro.PANEL)
        bottom.pack(side="bottom", fill="x", padx=10, pady=8)
        opt = tk.Frame(self, bg=retro.PANEL)
        opt.pack(side="bottom", fill="x", padx=10)
        self.update_existing = tk.BooleanVar(value=False)
        for val, text in ((False, "이미 있는 상품은 건너뛰기"), (True, "이미 있는 상품은 새 가격으로 바꾸기")):
            tk.Radiobutton(opt, text=text, value=val, variable=self.update_existing, bg=retro.PANEL,
                           font=retro.F["normal"]).pack(side="left", padx=(0, 12))

        fr, tv = retro.tree(self, ("row", "kind", "name", "price", "status", "note"),
                            ("줄", "종류", "이름", "가격", "상태", "설명"),
                            (44, 50, 150, 80, 80, 320), ("e", "center", "w", "e", "center", "w"))
        fr.pack(fill="both", expand=True, padx=10, pady=6)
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
            note = s.message or ", ".join(f"{n}×{q}" for n, q in s.components)
            rows.append((s.row, "세트", s.name, f"{s.price:,}" if s.price is not None else "",
                         importer.STATUS_TEXT[s.status], note))
            tags.append(("error",) if s.status == "error" else ())
        retro.fill_tree(tv, rows, tags)

        has_ok = any(x.status in ("new", "changed") for x in plan.products + plan.sets)
        if plan.problem_count:
            self.go_btn = retro.button(bottom, "문제 있는 줄 빼고 넣기", self.confirm, bg="#FFD24D")
        else:
            self.go_btn = retro.button(bottom, "넣기", self.confirm, bg="#CFF2C2", width=10)
        self.go_btn.pack(side="left")
        if not has_ok:
            self.go_btn.configure(state="disabled")
        retro.button(bottom, "취소", self.destroy, width=8).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())

    def confirm(self):
        upd = self.update_existing.get()
        msg = "상품을 넣을까요? 넣기 전에 자동으로 백업을 만들어요."
        if upd and self.plan.count("changed"):
            msg = (f"이미 있는 상품 {self.plan.count('changed')}개의 가격이 바뀌어요.\n" + msg)
        if not dialogs.yesno(msg, self):
            return
        self.tab.apply_import(self.plan, upd, self.go_btn)
        self.destroy()
