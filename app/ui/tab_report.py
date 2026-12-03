"""④ 매출 정리 — period, summary cards, views, set toggle, exports.

All aggregation runs in a background thread (own connection); the UI shows
"정리하는 중…" and stays clickable.
"""
from __future__ import annotations

import datetime as _dt
import tkinter as tk
from tkinter import filedialog

from .. import export_excel, models, report
from . import dialogs, retro
from .main_window import Tab, WEEKDAYS
from .tab_slips import parse_date

VIEWS = (("date", "날짜별"), ("product", "상품별"), ("category", "분류별"),
         ("payment", "결제방법별"), ("hour", "시간대별"), ("set", "세트별"))


def compute(conn, start, end) -> dict:
    """Everything the tab can show, both set views (runs in the worker)."""
    return {
        "summary": report.summary(conn, start, end),
        "date": report.by_date(conn, start, end),
        "product:set": report.by_product(conn, start, end, "set"),
        "product:unpack": report.by_product(conn, start, end, "unpack"),
        "category:set": report.by_category(conn, start, end, "set"),
        "category:unpack": report.by_category(conn, start, end, "unpack"),
        "payment": report.by_payment(conn, start, end),
        "hour": report.by_hour(conn, start, end),
        "set": report.by_set(conn, start, end),
    }


class ReportTab(Tab):
    def build(self):
        self.start, self.end = report.today()
        self.data = None
        self.view = tk.StringVar(value="product")
        self.setmode = tk.StringVar(value="set")
        self._job_seq = 0

        bar = retro.panel(self.frame)
        bar.pack(side="top", fill="x", padx=4, pady=(4, 2))
        for text, fn in (("오늘", report.today), ("이번 주", report.this_week), ("이번 달", report.this_month)):
            retro.button(bar, text, lambda fn=fn: self.set_period(*fn())).pack(side="left", padx=2, pady=3)
        retro.label(bar, "  기간:", font="bold").pack(side="left")
        self.start_var, self.end_var = tk.StringVar(), tk.StringVar()
        e1 = retro.entry(bar, width=11, var=self.start_var, justify="center", font="num")
        e1.pack(side="left", padx=2)
        retro.label(bar, "~", font="bold").pack(side="left")
        e2 = retro.entry(bar, width=11, var=self.end_var, justify="center", font="num")
        e2.pack(side="left", padx=2)
        for e in (e1, e2):
            e.bind("<Return>", lambda ev: self.go_typed())
        self.go_btn = retro.button(bar, "보기", self.go_typed)
        self.go_btn.pack(side="left", padx=4)
        self.period_lbl = retro.label(bar, "", font="bold")
        self.period_lbl.pack(side="right", padx=6)

        cards = tk.Frame(self.frame, bg=retro.BG)
        cards.pack(side="top", fill="x", padx=4, pady=2)
        self.cards = {}
        for i, (key, title) in enumerate((("total", "총 매출"), ("count", "판매 건수"),
                                          ("avg", "평균 판매액"), ("best", "가장 많이 팔린 상품"))):
            c = retro.panel(cards, relief="sunken", bd=3, bg=retro.BLACK)
            c.grid(row=0, column=i, sticky="nsew", padx=2)
            cards.columnconfigure(i, weight=1, uniform="card")
            tk.Label(c, text=title, bg=retro.BLACK, fg=retro.AMBER, font=retro.F["bold"]).pack(anchor="w", padx=6)
            v = tk.Label(c, text="-", bg=retro.BLACK, fg=retro.GREEN, font=retro.F["card"], anchor="e")
            v.pack(fill="x", padx=6, pady=(0, 4))
            self.cards[key] = v

        tog = retro.panel(self.frame)
        tog.pack(side="top", fill="x", padx=4, pady=2)
        for key, text in VIEWS:
            tk.Radiobutton(tog, text=text, value=key, variable=self.view, indicatoron=0, bd=3, padx=8, pady=2,
                           font=retro.F["bold"], bg=retro.PANEL, selectcolor="#9FC5FF",
                           command=self.render).pack(side="left", padx=1, pady=3)
        self.set_toggle = tk.Frame(tog, bg=retro.PANEL)
        self.set_toggle.pack(side="right", padx=4)
        for key, text in (("set", "세트 그대로"), ("unpack", "구성품으로 풀기")):
            tk.Radiobutton(self.set_toggle, text=text, value=key, variable=self.setmode, indicatoron=0, bd=3,
                           padx=6, pady=2, font=retro.F["normal"], bg=retro.PANEL, selectcolor="#FFC8DC",
                           command=self.render).pack(side="left", padx=1)

        exp = retro.panel(self.frame)
        exp.pack(side="bottom", fill="x", padx=4, pady=(2, 4))
        self.exp_btns = {}
        for kind, text, bg in (("xlsx", "엑셀로 저장", "#CFF2C2"), ("hwpx", "한글로 저장", "#BFE3FF"),
                               ("pdf", "PDF로 저장", "#FFC8C8")):
            b = retro.button(exp, text, lambda k=kind: self.export(k), bg=bg)
            b.pack(side="left", padx=2, pady=3)
            self.exp_btns[kind] = b
        self.note_lbl = retro.label(exp, "취소한 전표는 모든 합계에서 빠져요.", font="small", fg=retro.GREY_TEXT)
        self.note_lbl.pack(side="right", padx=6)

        fr, self.tv = retro.tree(self.frame, ("a",), ("",), (100,))
        fr.pack(fill="both", expand=True, padx=4, pady=2)

    # -------------------------------------------------------------- period
    def set_period(self, start, end):
        if end < start:
            start, end = end, start
        self.start, self.end = start, end
        self.reload()

    def go_typed(self):
        a, b = parse_date(self.start_var.get()), parse_date(self.end_var.get() or self.start_var.get())
        if a is None or b is None:
            dialogs.warn("날짜는 2026-12-03 처럼 넣어 주세요.", self.app.root)
            return
        self.set_period(a, b)

    def reload(self):
        self.start_var.set(f"{self.start:%Y-%m-%d}")
        self.end_var.set(f"{self.end:%Y-%m-%d}")
        self.period_lbl.configure(text=report.period_text(self.start, self.end))
        self._job_seq += 1
        seq = self._job_seq
        start, end = self.start, self.end

        def done(data):
            if seq == self._job_seq:   # ignore results of an older request
                self.data = data
                self.render()
        self.app.run_job(lambda c: compute(c, start, end), on_done=done, button=self.go_btn,
                         status="정리하는 중…", name="report")

    # -------------------------------------------------------------- render
    def render(self):
        view = self.view.get()
        state = "normal" if view in ("product", "category") else "disabled"
        for w in self.set_toggle.winfo_children():
            w.configure(state=state)
        if self.data is None:
            return
        s = self.data["summary"]
        self.cards["total"].configure(text=retro.won(s["total"]))
        self.cards["count"].configure(text=f"{s['count']:,}건")
        self.cards["avg"].configure(text=retro.won(s["avg"]))
        self.cards["best"].configure(text=s["best"] if s["count"] else "-")

        mode = self.setmode.get()
        W = lambda n: f"{n:,}"  # noqa: E731
        P = lambda x: f"{x['share']:.1f}%"  # noqa: E731
        if view == "date":
            cols = (("날짜", 160, "w"), ("판매 건수", 100, "e"), ("매출", 140, "e"), ("비율", 80, "e"))
            rows = []
            for x in self.data["date"]:
                d = _dt.date.fromisoformat(x["day"])
                rows.append((f"{x['day']}({WEEKDAYS[d.weekday()]})", W(x["count"]), W(x["amount"]), P(x)))
            items = self.data["date"]
        elif view == "product":
            items = self.data[f"product:{mode}"]
            cols = (("상품", 220, "w"), ("분류", 90, "center"), ("판매 수량", 90, "e"),
                    ("매출" if mode == "set" else "배분 매출", 130, "e"), ("비율", 80, "e"))
            rows = [(x["name"], x["category"], W(x["qty"]), W(x["amount"]), P(x)) for x in items]
        elif view == "category":
            items = self.data[f"category:{mode}"]
            cols = (("분류", 200, "w"), ("판매 수량", 100, "e"), ("매출", 140, "e"), ("비율", 80, "e"))
            rows = [(x["name"], W(x["qty"]), W(x["amount"]), P(x)) for x in items]
        elif view == "payment":
            items = self.data["payment"]
            cols = (("결제 방법", 160, "w"), ("판매 건수", 100, "e"), ("매출", 140, "e"), ("비율", 80, "e"))
            rows = [(x["name"], W(x["count"]), W(x["amount"]), P(x)) for x in items]
        elif view == "hour":
            items = self.data["hour"]
            cols = (("시간대", 160, "w"), ("판매 건수", 100, "e"), ("매출", 140, "e"), ("비율", 80, "e"))
            rows = [(f"{x['hour']:02d}시 ~ {x['hour'] + 1:02d}시", W(x["count"]), W(x["amount"]), P(x)) for x in items]
        else:
            items = self.data["set"]
            cols = (("세트 이름", 220, "w"), ("판매 수량", 100, "e"), ("매출", 140, "e"), ("비율", 80, "e"))
            rows = [(x["name"], W(x["qty"]), W(x["amount"]), P(x)) for x in items]

        ids = tuple(f"c{i}" for i in range(len(cols)))
        retro.configure_columns(self.tv, ids, [c[0] for c in cols], [c[1] for c in cols], [c[2] for c in cols])
        total_amount = sum(x["amount"] for x in items)
        total_row = ["합계"] + [""] * (len(cols) - 1)
        amount_col = next(i for i, c in enumerate(cols) if "매출" in c[0])
        total_row[amount_col] = W(total_amount)
        if items:
            total_row[-1] = "100.0%"
        if not rows:
            rows = [("이 기간에는 판매가 없어요.",) + ("",) * (len(cols) - 1)]
        retro.fill_tree(self.tv, rows + [tuple(total_row)],
                        [()] * len(rows) + [("total",)])

    # -------------------------------------------------------------- export
    def export(self, kind):
        names = {"xlsx": "엑셀 파일", "hwpx": "한글 파일", "pdf": "PDF 파일"}
        shop = models.shop_name(self.conn)
        path = filedialog.asksaveasfilename(
            parent=self.app.root, title="매출 보고서 저장", defaultextension=f".{kind}",
            initialfile=export_excel.default_filename(shop, "매출보고서", kind),
            filetypes=[(names[kind], f"*.{kind}")])
        if not path:
            return
        start, end = self.start, self.end

        def job(c):
            rep = report.build_report(c, start, end, shop, with_detail=(kind == "xlsx"))
            if kind == "xlsx":
                return export_excel.export_report(rep, path)
            if kind == "hwpx":
                from .. import export_hwpx
                return export_hwpx.export_report(rep, path)
            from .. import export_pdf
            return export_pdf.export_report(rep, path)
        status = {"xlsx": "엑셀 만드는 중…", "hwpx": "한글 파일 만드는 중…", "pdf": "PDF 만드는 중…"}[kind]
        self.app.run_job(job, button=self.exp_btns[kind], status=status, name=f"export-{kind}",
                         on_done=lambda p: dialogs.info(f"저장했어요!\n{p}", self.app.root))
