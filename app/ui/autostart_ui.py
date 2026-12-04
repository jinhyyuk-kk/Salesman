"""Windows for the festival-day start (logic in app/autostart.py):

* ScheduleDialog — choose the days and whether this laptop is the cashier or
  the customer screen. Opened from 설정 (cashier) and the customer setup page.
* FestivalNotice — on a festival day at log-in: "10초 뒤에 다른 프로그램을
  모두 닫고 매출 전표기만 켜요" with [지금 시작] / [오늘은 안 켜기].
"""
from __future__ import annotations

import sys
import tkinter as tk

from .. import autostart
from . import dialogs, retro

NOTICE_SECONDS = 10


def summary(sched: dict) -> str:
    """One line for the settings page."""
    if not sched.get("on"):
        return "꺼져 있어요"
    days = autostart.upcoming(sched)
    if not days:
        return "켜져 있지만 남은 날짜가 없어요"
    who = "계산대로" if sched.get("mode") == "cashier" else "손님 화면으로"
    more = f" 외 {len(days) - 1}일" if len(days) > 1 else ""
    return f"켜짐 · {days[0]}{more} · {who} 켜기"


class ScheduleDialog(dialogs._Modal):
    def __init__(self, parent, default_mode="cashier"):
        super().__init__(parent, "행사 날 자동 켜기")
        sched = autostart.load()
        if not sched["on"] and not sched["days"]:
            sched["mode"] = default_mode
        self.saved = None
        tk.Label(self, text=" 행사 날 자동 켜기", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["title"],
                 anchor="w").pack(fill="x")
        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(padx=16, pady=10)
        retro.label(body, "정한 날에 컴퓨터를 켜면 다른 프로그램을 모두 닫고\n"
                          "매출 전표기만 전체 화면으로 켜져요.", font="bold", justify="left").pack(anchor="w")
        self.on = tk.IntVar(value=1 if sched["on"] else 0)
        tk.Checkbutton(body, text="행사 날 자동 켜기 사용", variable=self.on, bg=retro.PANEL,
                       activebackground=retro.PANEL, font=retro.F["button"]).pack(anchor="w", pady=(8, 2))
        row = tk.Frame(body, bg=retro.PANEL)
        row.pack(fill="x", pady=2)
        retro.label(row, "날짜", font="bold").pack(side="left")
        self.days = tk.StringVar(value=", ".join(sched["days"]))
        self.days_entry = retro.entry(row, width=34, var=self.days)
        self.days_entry.pack(side="left", padx=6)
        retro.label(body, "예: 2026-12-20, 12-21  (여러 날은 쉼표로)", font="small",
                    fg=retro.GREY_TEXT).pack(anchor="w")
        self.mode = tk.StringVar(value=sched["mode"])
        mrow = tk.Frame(body, bg=retro.PANEL)
        mrow.pack(fill="x", pady=(8, 2))
        retro.label(mrow, "이 노트북은", font="bold").pack(side="left")
        for value, text in (("cashier", "계산대"), ("customer", "손님 화면")):
            tk.Radiobutton(mrow, text=text, value=value, variable=self.mode, indicatoron=0, bd=0,
                           font=retro.F["bold"], bg=retro.BTN, selectcolor=retro.SELECT, padx=10,
                           activebackground=retro.darker(retro.BTN, 0.9)).pack(side="left", padx=2)
        retro.label(body, "· 켜질 때 10초 동안 [오늘은 안 켜기]를 누를 수 있어요.\n"
                          "· 다른 프로그램은 X를 누른 것처럼 닫아요. (저장 안 한 내용이 있으면 그 프로그램이 물어봐요)\n"
                          "· 끝내기: 계산대는 Alt+F4, 손님 화면은 Ctrl+Q",
                    font="small", justify="left").pack(anchor="w", pady=(8, 0))
        self.note = retro.label(body, "", font="bold", fg=retro.ERROR_FG)
        self.note.pack(anchor="w", pady=(4, 0))
        btns = tk.Frame(self, bg=retro.PANEL)
        btns.pack(pady=(0, 12))
        retro.button(btns, "저장", self.ok, width=10, bg=retro.PRIMARY, font="button").pack(side="left", padx=6)
        retro.button(btns, "취소", self.cancel, width=10, font="button").pack(side="left", padx=6)
        self.days_entry.bind("<Return>", lambda e: self.ok())
        self.first_focus = self.days_entry

    def ok(self):
        days, bad = autostart.parse_days(self.days.get())
        if bad:
            self.note.configure(text=f"날짜를 알아볼 수 없어요: {', '.join(bad)}  (예: 2026-12-20)")
            return
        on = bool(self.on.get())
        sched = {"on": on, "days": days, "mode": self.mode.get()}
        if on and not days:
            self.note.configure(text="날짜를 하나 이상 넣어 주세요.")
            return
        if on and not autostart.upcoming(sched):
            self.note.configure(text="지난 날짜만 있어요. 오늘이나 앞으로의 날짜를 넣어 주세요.")
            return
        try:
            registered = autostart.apply(sched)
        except OSError:
            self.note.configure(text="저장하지 못했어요. 프로그램 폴더에 쓸 수 있는지 확인해 주세요.")
            return
        self.saved = sched
        self.destroy()
        if on and not registered:
            msg = ("날짜는 저장했어요. 자동 켜기는 Windows에서만 돼요." if sys.platform != "win32"
                   else "날짜는 저장했지만 자동 켜기를 등록하지 못했어요.")
            dialogs.warn(msg, self.master)


def edit_schedule(parent, default_mode="cashier"):
    """Open the dialog; returns the saved schedule or None."""
    d = ScheduleDialog(parent, default_mode)
    d.run()
    return d.saved


class FestivalNotice(tk.Frame):
    """Full-window countdown shown on a festival day before anything else."""

    def __init__(self, root, on_go, on_cancel, seconds=NOTICE_SECONDS):
        super().__init__(root, bg=retro.NAVY)
        self.on_go, self.on_cancel = on_go, on_cancel
        self.left = seconds
        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        box = tk.Frame(self, bg=retro.NAVY)
        box.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(box, text="오늘은 행사 날이에요!", bg=retro.NAVY, fg=retro.AMBER,
                 font=retro.F["c_big"]).pack(pady=(0, 16))
        self.msg = tk.Label(box, text="", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["c_row"], justify="center")
        self.msg.pack(pady=4)
        row = tk.Frame(box, bg=retro.NAVY)
        row.pack(pady=24)
        retro.button(row, "지금 시작", self.go, bg=retro.PRIMARY, font="big", padx=16).pack(side="left", padx=8)
        retro.button(row, "오늘은 안 켜기", self.cancel, font="big", padx=16).pack(side="left", padx=8)
        root.bind("<Return>", lambda e: self.go())
        root.bind("<Escape>", lambda e: self.cancel())
        self._job = None
        self._tick()

    def _tick(self):
        self.msg.configure(text=f"{self.left}초 뒤에 다른 프로그램을 모두 닫고\n매출 전표기만 켜요.")
        if self.left <= 0:
            self.go()
            return
        self.left -= 1
        self._job = self.after(1000, self._tick)

    def _finish(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None
        root = self.winfo_toplevel()
        root.unbind("<Return>")
        root.unbind("<Escape>")
        self.destroy()

    def go(self):
        if not self.winfo_exists():
            return
        self._finish()
        self.on_go()

    def cancel(self):
        if not self.winfo_exists():
            return
        self._finish()
        self.on_cancel()
