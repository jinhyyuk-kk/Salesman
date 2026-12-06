"""Start-up password screen (first run: create a password)."""
from __future__ import annotations

import tkinter as tk

from .. import models
from . import retro
from .touchpad import TouchPad


class LoginFrame(tk.Frame):
    def __init__(self, root, conn, on_success, on_customer=None, on_tables=None, on_device=None):
        super().__init__(root, bg=retro.BG)
        self.conn = conn
        self.on_success = on_success
        self.first_run = not models.has_password(conn)
        self.pack(fill="both", expand=True)

        box = retro.panel(self, bd=3)
        box.place(relx=0.5, rely=0.45, anchor="center")
        title_bar = tk.Frame(box, bg=retro.NAVY)
        title_bar.pack(fill="x")
        tk.Label(title_bar, text="관리자 확인" if not self.first_run else "처음 설정",
                 bg=retro.NAVY, fg=retro.WHITE, font=retro.F["title"], anchor="w", padx=12).pack(fill="x", pady=6)
        tk.Frame(box, bg=retro.ACCENT, height=4).pack(fill="x")
        wrap = tk.Frame(box, bg=retro.PANEL)
        wrap.pack()
        inner = tk.Frame(wrap, bg=retro.PANEL)
        inner.pack(side="left", padx=(30, 14), pady=16)
        side = tk.Frame(wrap, bg=retro.PANEL)              # touch keys: type the password with a finger
        side.pack(side="left", fill="y", padx=(0, 22), pady=16)
        retro.label(side, "손가락으로 누르기", font="small", fg=retro.GREY_TEXT).pack(pady=(0, 4))
        self.pad = TouchPad(side, on_enter=self.enter, enter_text="들어가기" if not self.first_run else "확인")
        self.pad.pack()
        retro.mascot(inner, "mascot.png", sub=2).pack(pady=(0, 4))      # 전표콩
        retro.label(inner, "매출 전표기", font="big").pack()
        self.pw = tk.StringVar()
        self.pw2 = tk.StringVar()
        self.shop = tk.StringVar(value=models.get_setting(conn, "shop_name") or "")
        form = tk.Frame(inner, bg=retro.PANEL)
        form.pack(pady=(12, 4))
        if self.first_run:
            retro.label(inner, "처음 오셨네요! 관리자 비밀번호를 만들어 주세요.\n(4글자 이상, 꼭 기억해 두세요)",
                        font="normal", justify="center").pack(before=form, pady=(6, 0))
            if not self.shop.get():
                from ..presets import FESTIVAL_SHOP
                self.shop.set(FESTIVAL_SHOP)
            rows = (("가게 / 행사 이름", self.shop, ""), ("새 비밀번호", self.pw, "*"),
                    ("비밀번호 한 번 더", self.pw2, "*"))
            btn_text = "만들고 시작하기"
        else:
            retro.label(inner, "비밀번호를 넣고 Enter 를 눌러 주세요.\n(오른쪽 버튼을 눌러도 돼요)", font="normal").pack(before=form, pady=(6, 0))
            rows = (("비밀번호", self.pw, "*"),)
            btn_text = "들어가기"
        first_entry = None
        self.entries: list[tk.Entry] = []
        for r, (text, var, show) in enumerate(rows):
            retro.label(form, text, font="bold").grid(row=r, column=0, sticky="e", padx=4, pady=3)
            e = retro.entry(form, width=20, var=var, show=show, font="num")
            e.grid(row=r, column=1, pady=3)
            e.bind("<Return>", lambda ev, w=e: self.enter(w))
            self.pad.attach(e)
            self.entries.append(e)
            if first_entry is None and (show or not self.first_run):
                first_entry = e
        self.msg = retro.label(inner, "", font="bold", fg=retro.ERROR_FG)
        self.msg.pack(pady=(2, 2))
        retro.button(inner, btn_text, self.submit, bg=retro.PRIMARY, font="button", padx=16).pack(pady=(4, 0))
        if on_customer is not None:
            tk.Frame(inner, bg=retro.GREY_TEXT, height=1).pack(fill="x", pady=(14, 6))
            retro.label(inner, "이 노트북은 계산대가 아닌 다른 노트북인가요?", font="small",
                        fg=retro.GREY_TEXT).pack()
            other = tk.Frame(inner, bg=retro.PANEL)
            other.pack(pady=(4, 0))
            retro.button(other, "손님 화면으로 쓰기",
                         lambda: (self.destroy(), on_customer()), bg=retro.INFO_BG).pack(side="left", padx=3)
            if on_tables is not None:
                retro.button(other, "테이블 관리로 쓰기",
                             lambda: (self.destroy(), on_tables()), bg=retro.OK_BG).pack(side="left", padx=3)
            if on_device is not None:
                retro.button(inner, "연결 기기로 쓰기 (관리자가 권한 주기)",
                             lambda: (self.destroy(), on_device()), bg=retro.WARN_BG).pack(pady=(6, 0))
        if not self.first_run:
            retro.button(side, "프로그램 업데이트", self.open_update, font="small").pack(side="bottom", pady=(8, 0))
        else:       # a shop's menu, prices and ads from its data zip (e.g. 지혜's 22)
            self.owner_btn = retro.button(side, "데이터 불러오기 (zip)", self.owner_data, font="small",
                                          bg=retro.INFO_BG)
            self.owner_btn.pack(side="bottom", pady=(8, 0))
        self.first_entry = first_entry
        if first_entry is not None:
            first_entry.focus_set()
            self.pad.target = first_entry      # the keys type the password first

    def owner_data(self):
        """[데이터 불러오기 (zip)]: the shop's data file → menu, prices, ads… all at once."""
        from . import owner_ui

        def status(text, error):
            self.msg.configure(text=text, fg=retro.ERROR_FG if error else retro.PRIMARY)
            self.owner_btn.configure(state="normal" if error or not text else "disabled")

        def done(res):
            self.owner_btn.configure(state="normal")
            if res.get("shop"):
                self.shop.set(res["shop"])
            self.msg.configure(text=owner_ui.done_text(res) + "\n이제 관리자 비밀번호를 만들어 주세요.",
                               fg=retro.PRIMARY)
            if self.first_entry is not None:
                self.first_entry.focus_set()
        owner_ui.ask_file(self.winfo_toplevel(), self.conn, status, done)

    def open_update(self):
        from .update_ui import open_dialog

        def close():
            try:
                self.conn.close()
            except Exception:
                pass
            self.winfo_toplevel().destroy()
        open_dialog(self.winfo_toplevel(), self.conn, close)

    def _go_to(self, e: tk.Entry) -> None:
        e.focus_set()
        e.select_range(0, "end")
        e.icursor("end")
        self.pad.target = e

    def enter(self, e: tk.Entry | None = None) -> None:
        """Enter key / [확인]: first run moves to the next box (password → 한 번 더);
        only the last box (or the button) makes the password."""
        e = e or self.pad.target
        if self.first_run and e in self.entries[:-1]:
            self.msg.configure(text="")
            self._go_to(self.entries[self.entries.index(e) + 1])
            return
        self.submit()

    def submit(self):
        if self.first_run:
            pw_box, again_box = self.entries[-2], self.entries[-1]
            if not self.pw.get():
                self.msg.configure(text="새 비밀번호를 넣어 주세요.")
                self._go_to(pw_box)
                return
            if not self.pw2.get():
                self.msg.configure(text="비밀번호를 한 번 더 넣어 주세요.")
                self._go_to(again_box)
                return
            if self.pw.get() != self.pw2.get():
                self.msg.configure(text="두 비밀번호가 서로 달라요. 한 번 더 넣어 주세요.")
                self.pw2.set("")
                self._go_to(again_box)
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
