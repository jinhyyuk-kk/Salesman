"""Start-up password screen (first run: create a password)."""
from __future__ import annotations

import tkinter as tk

from .. import models, paths
from . import retro


class LoginFrame(tk.Frame):
    def __init__(self, root, conn, on_success):
        super().__init__(root, bg=retro.BG)
        self.conn = conn
        self.on_success = on_success
        self.first_run = not models.has_password(conn)
        self.pack(fill="both", expand=True)

        box = retro.panel(self, bd=3)
        box.place(relx=0.5, rely=0.45, anchor="center")
        title_bar = tk.Frame(box, bg=retro.NAVY)
        title_bar.pack(fill="x")
        tk.Label(title_bar, text=" 관리자 확인" if not self.first_run else " 처음 설정",
                 bg=retro.NAVY, fg=retro.WHITE, font=retro.F["bold"], anchor="w").pack(fill="x", pady=2)
        inner = tk.Frame(box, bg=retro.PANEL)
        inner.pack(padx=30, pady=16)
        try:
            self._logo = tk.PhotoImage(file=paths.resource_path("assets", "logo_small.png"))
            tk.Label(inner, image=self._logo, bg=retro.PANEL).pack(pady=(0, 4))
        except tk.TclError:
            pass
        retro.label(inner, "매출 전표기", font="big").pack()
        self.pw = tk.StringVar()
        self.pw2 = tk.StringVar()
        self.shop = tk.StringVar(value=models.get_setting(conn, "shop_name") or "")
        form = tk.Frame(inner, bg=retro.PANEL)
        form.pack(pady=(12, 4))
        if self.first_run:
            retro.label(inner, "처음 오셨네요! 관리자 비밀번호를 만들어 주세요.\n(4글자 이상, 꼭 기억해 두세요)",
                        font="normal", justify="center").pack(before=form, pady=(6, 0))
            rows = (("가게 / 행사 이름", self.shop, ""), ("새 비밀번호", self.pw, "*"),
                    ("비밀번호 한 번 더", self.pw2, "*"))
            btn_text = "만들고 시작하기"
        else:
            retro.label(inner, "비밀번호를 넣고 Enter 를 눌러 주세요.", font="normal").pack(before=form, pady=(6, 0))
            rows = (("비밀번호", self.pw, "*"),)
            btn_text = "들어가기"
        first_entry = None
        for r, (text, var, show) in enumerate(rows):
            retro.label(form, text, font="bold").grid(row=r, column=0, sticky="e", padx=4, pady=3)
            e = retro.entry(form, width=20, var=var, show=show, font="num")
            e.grid(row=r, column=1, pady=3)
            e.bind("<Return>", lambda ev: self.submit())
            if first_entry is None and (show or not self.first_run):
                first_entry = e
        self.msg = retro.label(inner, "", font="bold", fg=retro.ERROR_FG)
        self.msg.pack(pady=(2, 2))
        retro.button(inner, btn_text, self.submit, bg="#FFD24D", font="button", padx=16).pack(pady=(4, 0))
        if first_entry is not None:
            first_entry.focus_set()

    def submit(self):
        if self.first_run:
            if self.pw.get() != self.pw2.get():
                self.msg.configure(text="두 비밀번호가 서로 달라요.")
                return
            try:
                models.set_password(self.conn, self.pw.get())
            except models.UserError as e:
                self.msg.configure(text=str(e))
                return
            name = " ".join(self.shop.get().split())[:40]
            if name:
                models.set_setting(self.conn, "shop_name", name)
        elif not models.check_password(self.conn, self.pw.get()):
            self.msg.configure(text="비밀번호가 맞지 않아요.")
            self.pw.set("")
            return
        self.destroy()
        self.on_success()
