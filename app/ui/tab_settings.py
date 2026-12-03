"""⑤ 설정 — shop name, password, backup / restore."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog

from .. import cart as cart_mod, db, models, paths
from . import dialogs, retro
from .main_window import Tab


class SettingsTab(Tab):
    def build(self):
        wrap = tk.Frame(self.frame, bg=retro.BG)
        wrap.pack(fill="both", expand=True, padx=8, pady=6)

        # shop name
        box = retro.panel(wrap)
        box.pack(fill="x", pady=4)
        retro.label(box, "가게 / 행사 이름", font="title").grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(6, 2))
        retro.label(box, "보고서 맨 위에 들어가는 이름이에요.", font="small", fg=retro.GREY_TEXT).grid(
            row=1, column=0, columnspan=3, sticky="w", padx=8)
        self.shop = tk.StringVar()
        retro.entry(box, width=30, var=self.shop).grid(row=2, column=0, sticky="w", padx=8, pady=6)
        retro.button(box, "이름 저장", self.save_shop).grid(row=2, column=1, padx=4)

        # password
        box = retro.panel(wrap)
        box.pack(fill="x", pady=4)
        retro.label(box, "관리자 비밀번호 바꾸기", font="title").grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(6, 2))
        self.pw_old, self.pw_new, self.pw_new2 = tk.StringVar(), tk.StringVar(), tk.StringVar()
        for r, (text, var) in enumerate((("지금 비밀번호", self.pw_old), ("새 비밀번호", self.pw_new),
                                        ("새 비밀번호 한 번 더", self.pw_new2)), start=1):
            retro.label(box, text, font="bold").grid(row=r, column=0, sticky="w", padx=8, pady=2)
            retro.entry(box, width=20, var=var, show="*").grid(row=r, column=1, sticky="w", pady=2)
        retro.button(box, "비밀번호 바꾸기", self.change_password).grid(row=4, column=1, sticky="w", pady=6)

        # backup
        box = retro.panel(wrap)
        box.pack(fill="x", pady=4)
        retro.label(box, "백업 (안전하게 복사해 두기)", font="title").pack(anchor="w", padx=8, pady=(6, 2))
        row = tk.Frame(box, bg=retro.PANEL)
        row.pack(fill="x", padx=8, pady=4)
        self.backup_btn = retro.button(row, "데이터 백업", self.backup, bg="#CFF2C2")
        self.backup_btn.pack(side="left", padx=2)
        self.restore_btn = retro.button(row, "백업 불러오기", self.restore, bg="#FFC8C8")
        self.restore_btn.pack(side="left", padx=2)
        self.backup_info = retro.label(box, "", font="small", justify="left")
        self.backup_info.pack(anchor="w", padx=8, pady=(0, 2))
        retro.label(box, "자동 저장: 켜짐", font="bold", fg="#006000").pack(anchor="w", padx=8)
        retro.label(box, "· 판매하는 동안 장바구니는 누를 때마다 바로 저장돼요.\n"
                         "· 프로그램을 끌 때와 30분마다 자동으로 백업해요. (최근 10개만 남겨요)",
                    font="small", justify="left").pack(anchor="w", padx=8, pady=(0, 8))
        self._snapshot = ""

    def reload(self):
        self.shop.set(models.shop_name(self.conn))
        self._snapshot = self.shop.get()
        files = db.list_backups()
        latest = os.path.basename(files[0]) if files else "없음"
        self.backup_info.configure(text=f"저장 위치: {paths.backup_dir()}\n백업 파일 {len(files)}개 · 가장 최근: {latest}")

    def has_unsaved(self) -> bool:
        return (self.shop.get().strip() != self._snapshot.strip()) or bool(self.pw_new.get())

    def save_shop(self):
        name = " ".join(self.shop.get().split())
        if not name:
            dialogs.warn("이름을 넣어 주세요.", self.app.root)
            return
        if len(name) > 40:
            dialogs.warn("이름이 너무 길어요. 40글자까지 쓸 수 있어요.", self.app.root)
            return
        models.set_setting(self.conn, "shop_name", name)
        self._snapshot = name
        self.app.mark_changed("settings")
        self.app.flash_status("이름을 저장했어요.")

    def change_password(self):
        if not models.check_password(self.conn, self.pw_old.get()):
            dialogs.warn("지금 비밀번호가 맞지 않아요.", self.app.root)
            return
        if self.pw_new.get() != self.pw_new2.get():
            dialogs.warn("새 비밀번호 두 개가 서로 달라요.", self.app.root)
            return
        try:
            models.set_password(self.conn, self.pw_new.get())
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        for v in (self.pw_old, self.pw_new, self.pw_new2):
            v.set("")
        dialogs.info("비밀번호를 바꿨어요.", self.app.root)

    def backup(self):
        def done(path):
            self.reload()
            dialogs.info(f"백업을 만들었어요!\n{os.path.basename(path)}", self.app.root)
        self.app.run_job(lambda c: db.make_backup(c, "sales"), button=self.backup_btn,
                         status="백업하는 중…", write=True, name="backup", on_done=done)

    def restore(self):
        path = filedialog.askopenfilename(parent=self.app.root, title="불러올 백업 고르기",
                                          initialdir=paths.backup_dir(),
                                          filetypes=[("백업 파일", "*.db")])
        if not path:
            return
        if not dialogs.yesno("백업을 불러오면 지금 데이터가 백업 때 내용으로 바뀌어요.\n계속할까요?", self.app.root):
            return
        if not dialogs.yesno("정말 불러올까요? 지금 데이터는 먼저 따로 백업해 둘게요.", self.app.root):
            return

        def job(c):
            db.make_backup(c, "before_restore", keep=10)
            try:
                db.restore_from(path, c)
            except ValueError:
                raise models.UserError("이 파일은 매출 전표기 백업이 아니에요.") from None

        def done(_):
            self.app.cart.lines = []
            rec = cart_mod.load_draft(self.conn)
            if rec.lines:
                cart_mod.restore(self.app.cart, rec)
            self.app.mark_changed("products", "slips", "settings")
            self.app.tabs["sell"].render_cart()
            dialogs.info("백업을 불러왔어요!", self.app.root)
        self.app.run_job(job, button=self.restore_btn, status="백업 불러오는 중…", write=True,
                         name="restore", on_done=done)
