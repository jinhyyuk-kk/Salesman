"""③ 전표 보기 — slips of one day, their items, refund, cancel and print one slip."""
from __future__ import annotations

import datetime as _dt
import tkinter as tk

from .. import export_excel, models
from . import dialogs, filepick, retro
from .main_window import Tab, WEEKDAYS

PAGE = 200


def parse_date(text: str) -> _dt.date | None:
    s = text.strip().replace(".", "-").replace("/", "-")
    try:
        return _dt.date.fromisoformat(s)
    except ValueError:
        if len(s) == 8 and s.isdigit():
            try:
                return _dt.date(int(s[:4]), int(s[4:6]), int(s[6:]))
            except ValueError:
                return None
        return None


class SlipsTab(Tab):
    def build(self):
        self.day = _dt.date.today()
        self.slip_ids: list[int] = []
        bar = retro.panel(self.frame)
        bar.pack(side="top", fill="x", padx=4, pady=(4, 2))
        retro.button(bar, "오늘", lambda: self.set_day(_dt.date.today())).pack(side="left", padx=2, pady=3)
        retro.button(bar, "어제", lambda: self.set_day(_dt.date.today() - _dt.timedelta(days=1))).pack(side="left", padx=2)
        retro.button(bar, "◀", lambda: self.set_day(self.day - _dt.timedelta(days=1)), width=2).pack(side="left", padx=(12, 1))
        self.day_var = tk.StringVar()
        e = retro.entry(bar, width=12, var=self.day_var, justify="center", font="num_bold")
        e.pack(side="left", padx=1)
        e.bind("<Return>", lambda ev: self.go_typed())
        retro.button(bar, "▶", lambda: self.set_day(self.day + _dt.timedelta(days=1)), width=2).pack(side="left", padx=1)
        retro.button(bar, "보기", self.go_typed).pack(side="left", padx=4)
        retro.label(bar, "(예: 2026-12-03)", font="small", fg=retro.GREY_TEXT).pack(side="left")
        self.count_lbl = retro.label(bar, "", font="bold")
        self.count_lbl.pack(side="right", padx=8)

        actions = retro.panel(self.frame)
        actions.pack(side="bottom", fill="x", padx=4, pady=(2, 4))
        retro.button(actions, "환불하기", self.refund_slip, bg=retro.SOFT_PRIMARY).pack(side="left", padx=2, pady=3)
        retro.button(actions, "전표 취소", self.cancel_slip, bg=retro.DANGER_BG).pack(side="left", padx=2, pady=3)
        self.print_btn = retro.button(actions, "이 전표 출력하기", self.print_slip, bg=retro.OK_BG)
        self.print_btn.pack(side="left", padx=2)
        self.more_btn = retro.button(actions, "더 보기", self.load_more)
        self.more_btn.pack(side="right", padx=2)

        pw = tk.PanedWindow(self.frame, orient="vertical", bg=retro.BG, sashwidth=6, sashrelief="flat")
        pw.pack(fill="both", expand=True, padx=4, pady=2)
        top, self.tv = retro.tree(pw, ("no", "time", "pay", "total", "state"),
                                  ("전표번호", "시간", "결제", "합계", "상태"),
                                  (140, 90, 90, 110, 120), ("center", "center", "center", "e", "center"))
        bottom, self.itv = retro.tree(pw, ("name", "price", "qty", "amount"),
                                      ("상품", "단가", "수량", "금액"), (260, 100, 70, 110),
                                      ("w", "e", "e", "e"), height=6)
        pw.add(top, minsize=120, stretch="always")
        pw.add(bottom, minsize=100)
        self.tv.bind("<<TreeviewSelect>>", lambda e: self.show_items())

    def set_day(self, day):
        self.day = day
        self.reload()

    def go_typed(self):
        d = parse_date(self.day_var.get())
        if d is None:
            dialogs.warn("날짜는 2026-12-03 처럼 넣어 주세요.", self.app.root)
            return
        self.set_day(d)

    def reload(self):
        self.day_var.set(f"{self.day:%Y-%m-%d}")
        self.total_count = models.count_slips(self.conn, self.day)
        self.tv.delete(*self.tv.get_children())
        self.itv.delete(*self.itv.get_children())
        self.slip_ids = []
        self.load_more()

    def load_more(self):
        rows = models.list_slips(self.conn, self.day, limit=PAGE, offset=len(self.slip_ids))
        start = len(self.slip_ids)
        for i, r in enumerate(rows, start=start):
            self.tv.insert("", "end", iid=str(i), tags=self._tags(i, r), values=self._values(r))
            self.slip_ids.append(r["id"])
        shown = len(self.slip_ids)
        a, b = models.day_range(self.day)
        live = self.conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(total - refund_amount),0) FROM slips "
            "WHERE created_at >= ? AND created_at < ? AND canceled = 0 AND refunded = 0", (a, b)).fetchone()
        self.count_lbl.configure(
            text=f"{self.day:%Y-%m-%d}({WEEKDAYS[self.day.weekday()]})  전표 {self.total_count}장"
                 f"  (취소·환불 뺀 합계 {retro.won(live[1])})")
        self.more_btn.configure(state="normal" if shown < self.total_count else "disabled",
                                text=f"더 보기 ({shown}/{self.total_count})" if self.total_count > PAGE else "더 보기")

    @staticmethod
    def _values(r):
        state = models.slip_status(r)
        if state == "취소":
            state = "취소됨 ✕"
        elif state == "일부 환불":
            state = f"일부 환불 (−{r['refund_amount']:,})"
        elif state == "환불":
            state = "환불됨 ↩"
        if r["discount"] and not state:
            state = f"할인 {r['discount']:,}원"
        return (r["slip_no"], r["created_at"][11:19], r["pay_method"], f"{r['total']:,}", state)

    @staticmethod
    def _tags(i, r):
        return (retro.stripe(i),) + (("canceled",) if r["canceled"] or r["refunded"] else ())

    def _refresh_row(self, sid):
        """Update one row after a refund / cancel (the list itself stays where it is)."""
        if sid not in self.slip_ids:
            return
        i = self.slip_ids.index(sid)
        r = models.get_slip(self.conn, sid)
        self.tv.item(str(i), values=self._values(r), tags=self._tags(i, r))

    def select_slip(self, sid):
        if sid in self.slip_ids:
            iid = str(self.slip_ids.index(sid))
            self.tv.selection_set(iid)
            self.tv.see(iid)
        self.show_items()

    def selected(self):
        sel = self.tv.selection()
        if not sel:
            return None
        return self.slip_ids[int(sel[0])]

    def show_items(self):
        sid = self.selected()
        self.itv.delete(*self.itv.get_children())
        if sid is None:
            return
        n = 0
        slip = models.get_slip(self.conn, sid)
        for it in models.get_slip_items(self.conn, sid):
            name = ("[세트] " if it["is_set"] else "") + it["product_name"]
            if it["refund_qty"]:
                name += f"  (환불 {it['refund_qty']}개)"
            tags = (retro.stripe(n),) + (("canceled",) if it["refund_qty"] >= it["qty"] else ())
            self.itv.insert("", "end", values=(name, f"{it['unit_price']:,}", it["qty"], f"{it['amount']:,}"),
                            tags=tags)
            for p in it["parts"]:
                self.itv.insert("", "end", values=(f"   └ {p['product_name']} ×{p['qty']}", "", "", ""),
                                tags=(retro.stripe(n), "part"))
            n += 1
        if slip["discount"]:
            self.itv.insert("", "end", values=(f"할인 {slip['discount']:,}원 (금액에 나눠서 뺐어요)", "", "",
                                               f"−{slip['discount']:,}"), tags=(retro.stripe(n), "part"))
            n += 1
        for rf in models.list_refunds(self.conn, sid):
            what = ", ".join(f"{x['product_name']}×{x['qty']}" for x in rf["items"])
            self.itv.insert("", "end", values=(f"↩ 환불 {rf['created_at'][11:16]}  {what}", "", "",
                                               f"−{rf['amount']:,}"), tags=(retro.stripe(n), "error"))
            n += 1

    def refund_slip(self):
        sid = self.selected()
        if sid is None:
            dialogs.info("먼저 환불할 전표를 골라 주세요.", self.app.root)
            return
        slip = models.get_slip(self.conn, sid)
        if slip["canceled"]:
            dialogs.info("취소한 전표는 환불할 수 없어요.", self.app.root)
            return
        if slip["refunded"]:
            dialogs.info("이미 모두 환불한 전표예요.", self.app.root)
            return
        pw = dialogs.ask_text(self.app.root, "환불하려면 관리자 비밀번호를 넣어 주세요.", show="*")
        if pw is None:
            return
        if not models.check_password(self.conn, pw):
            dialogs.warn("비밀번호가 맞지 않아요.", self.app.root)
            return
        from .refund_dialog import ask_refund
        qtys = ask_refund(self.app.root, slip, models.get_slip_items(self.conn, sid))
        if not qtys:
            return
        try:
            amount = models.refund_slip(self.conn, sid, qtys)
        except models.UserError as e:
            dialogs.warn(str(e), self.app.root)
            return
        self.app.mark_changed("slips")          # reloads this list
        self._refresh_row(sid)
        self.select_slip(sid)
        dialogs.info(f"환불했어요!\n손님에게 {retro.won(amount)}을 돌려 주세요.", self.app.root)

    def cancel_slip(self):
        sid = self.selected()
        if sid is None:
            dialogs.info("먼저 취소할 전표를 골라 주세요.", self.app.root)
            return
        slip = models.get_slip(self.conn, sid)
        if slip["canceled"]:
            dialogs.info("이미 취소된 전표예요.", self.app.root)
            return
        pw = dialogs.ask_text(self.app.root, "전표를 취소하려면 관리자 비밀번호를 넣어 주세요.", show="*")
        if pw is None:
            return
        if not models.check_password(self.conn, pw):
            dialogs.warn("비밀번호가 맞지 않아요.", self.app.root)
            return
        if not dialogs.yesno(f"전표 {slip['slip_no']} ({retro.won(slip['total'])})를 취소할까요?\n"
                             "취소한 전표는 매출 합계에서 빠져요.", self.app.root):
            return
        models.cancel_slip(self.conn, sid)
        self.app.mark_changed("slips")
        self.app.flash_status(f"전표 {slip['slip_no']}를 취소했어요.")

    def print_slip(self):
        sid = self.selected()
        if sid is None:
            dialogs.info("먼저 출력할 전표를 골라 주세요.", self.app.root)
            return
        kind = dialogs.choose(self.app.root, "어떤 파일로 저장할까요?",
                              [("xlsx", "엑셀"), ("hwpx", "한글"), ("pdf", "PDF")])
        if not kind:
            return
        slip = models.get_slip(self.conn, sid)
        names = {"xlsx": "엑셀 파일", "hwpx": "한글 파일", "pdf": "PDF 파일"}
        path = filepick.ask_save(
            self.app.root, "전표 저장",
            export_excel.default_filename(models.shop_name(self.conn), f"전표{slip['slip_no']}", kind),
            f".{kind}", names[kind])
        if not path:
            return

        def job(c):
            if kind == "xlsx":
                return export_excel.export_slip(c, sid, path)
            if kind == "hwpx":
                from .. import export_hwpx
                return export_hwpx.export_slip(c, sid, path)
            from .. import export_pdf
            return export_pdf.export_slip(c, sid, path)
        status = {"xlsx": "엑셀 만드는 중…", "hwpx": "한글 파일 만드는 중…", "pdf": "PDF 만드는 중…"}[kind]
        self.app.run_job(job, button=self.print_btn, status=status, name=f"slip-{kind}",
                         on_done=lambda p: dialogs.info(f"저장했어요!\n{p}", self.app.root))
