"""카운팅 스타 밤하늘에 펄 window (F10): type a name or number with the
on-screen keys (or a keyboard) → [입장] / [나감]. The list shows who came in,
when (몇 시 몇 분), and how many times they came back in (재입장).

Works on its own (not linked to selling or table numbers). Every tap is saved
at once (app/counting.py)."""
from __future__ import annotations

import datetime as _dt
import tkinter as tk

from .. import counting
from . import dialogs, retro

TITLE = "카운팅 스타 밤하늘에 펄"


class CountingWindow(dialogs._Modal):
    def __init__(self, app):
        super().__init__(app.root, TITLE)
        self.app = app
        self.conn = app.conn
        self.day = _dt.date.today()
        self.selected_id: int | None = None
        self._build()
        self.refresh()

    # ------------------------------------------------------------- layout
    def _build(self):
        head = tk.Frame(self, bg=retro.PANEL)
        head.pack(fill="x", padx=12, pady=(10, 4))
        retro.label(head, "★ " + TITLE, font="title", fg=retro.PRIMARY, bg=retro.PANEL).pack(side="left")
        nav = tk.Frame(head, bg=retro.PANEL)
        nav.pack(side="right")
        retro.button(nav, "◀", lambda: self.move(-1), font="bold", width=3).pack(side="left")
        self.day_lbl = retro.label(nav, "", font="num_bold", bg=retro.PANEL, width=15)
        self.day_lbl.pack(side="left", padx=4)
        retro.button(nav, "▶", lambda: self.move(1), font="bold", width=3).pack(side="left")
        retro.button(nav, "오늘", self.go_today, font="bold", width=5).pack(side="left", padx=(6, 0))

        cards = tk.Frame(self, bg=retro.PANEL)
        cards.pack(fill="x", padx=12, pady=2)
        self.cards = {}
        for key, text in (("people", "온 사람"), ("entries", "총 입장"), ("reentries", "재입장"),
                          ("inside", "지금 안에")):
            box = tk.Frame(cards, bg=retro.DIGITAL_BG, bd=2, relief="sunken")
            box.pack(side="left", fill="x", expand=True, padx=3)
            tk.Label(box, text=text, bg=retro.DIGITAL_BG, fg=retro.AMBER, font=retro.F["bold"]).pack(
                anchor="w", padx=8)
            lbl = tk.Label(box, text="0", bg=retro.DIGITAL_BG, fg=retro.GREEN, font=retro.F["change"],
                           anchor="e")
            lbl.pack(fill="x", padx=8)
            self.cards[key] = lbl

        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(fill="both", expand=True, padx=12, pady=4)
        left = tk.Frame(body, bg=retro.PANEL)
        left.pack(side="left", fill="y")
        right = tk.Frame(body, bg=retro.PANEL)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))

        # left: name + buttons + keys
        retro.label(left, "이름 또는 번호", font="bold", bg=retro.PANEL).pack(anchor="w")
        row = tk.Frame(left, bg=retro.PANEL)
        row.pack(fill="x", pady=2)
        self.name = tk.StringVar()
        self.entry = retro.entry(row, width=14, var=self.name, font="c_mid")
        self.entry.pack(side="left", fill="x", expand=True)
        self.in_btn = retro.button(row, "입장", self.do_enter, bg=retro.PRIMARY, fg=retro.WHITE,
                                   font="button", width=6)
        self.in_btn.pack(side="left", padx=(6, 0))
        self.out_btn = retro.button(row, "나감", self.do_leave, bg=retro.WARN_BG, font="button", width=5)
        self.out_btn.pack(side="left", padx=(4, 0))
        self.entry.bind("<Return>", lambda e: self.do_enter())
        self.name.trace_add("write", lambda *a: self.show_suggest())
        self.suggest = tk.Frame(left, bg=retro.PANEL, height=34)
        self.suggest.pack(fill="x", pady=(2, 0))
        self.msg = retro.label(left, "이름을 쓰고 [입장]을 누르세요.", font="bold", bg=retro.PANEL,
                               justify="left", wraplength=480, fg=retro.GREY_TEXT)
        self.msg.pack(anchor="w", pady=(4, 4))
        from .touchkb import KeyPanel
        self.keys = KeyPanel(left, self.entry, on_enter=self.do_enter, enter_text="입장")
        self.keys.pack(anchor="w")

        # right: the list + one person's times
        fr, self.tv = retro.tree(right, ("name", "first", "last", "entries", "re", "state"),
                                 ("이름", "처음 입장", "마지막 입장", "입장", "재입장", "지금"),
                                 (110, 86, 86, 50, 60, 50), ("w", "center", "center", "e", "e", "center"),
                                 height=11)
        fr.pack(fill="both", expand=True)
        self.tv.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        self.hist = retro.label(right, "", font="small", bg=retro.PANEL, justify="left", wraplength=470)
        self.hist.pack(anchor="w", pady=(4, 0))

        bottom = tk.Frame(self, bg=retro.PANEL)
        bottom.pack(fill="x", padx=12, pady=(4, 10))
        retro.label(bottom, "누를 때마다 바로 저장돼요. 꺼져도 기록은 남아요.", font="small",
                    fg=retro.GREY_TEXT, bg=retro.PANEL).pack(side="left")
        retro.button(bottom, "닫기", self.cancel, width=8).pack(side="right")
        self.first_focus = self.entry
        self.rows: dict[str, dict] = {}

    # ------------------------------------------------------------- actions
    def say(self, text, kind="ok"):
        fg = {"ok": retro.GREEN, "error": retro.ERROR_FG, "info": retro.PRIMARY}[kind]
        self.msg.configure(text=text, fg=fg)

    def do_enter(self):
        if self.day != _dt.date.today():
            self.go_today()
        try:
            r = counting.enter(self.conn, self.name.get())
        except counting.CountError as e:
            self.say(str(e), "error")
            return
        when = counting.hm(r["at"])
        if r["first"]:
            self.say(f"{r['name']} 님 {when} 첫 입장! 어서 오세요 ★")
        else:
            self.say(f"{r['name']} 님 {when} 재입장 ({r['reentries']}번째 재입장)")
        self.name.set("")
        self.refresh(select=r["name"])

    def do_leave(self):
        if self.day != _dt.date.today():
            self.go_today()
        try:
            r = counting.leave(self.conn, self.name.get())
        except counting.CountError as e:
            self.say(str(e), "error")
            return
        self.say(f"{r['name']} 님 {counting.hm(r['at'])} 나감", "info")
        self.name.set("")
        self.refresh(select=r["name"])

    def move(self, days):
        self.day += _dt.timedelta(days=days)
        if self.day > _dt.date.today():
            self.day = _dt.date.today()
        self.refresh()

    def go_today(self):
        self.day = _dt.date.today()
        self.refresh()

    # ------------------------------------------------------------- display
    def refresh(self, select: str | None = None):
        today = self.day == _dt.date.today()
        wd = "월화수목금토일"[self.day.weekday()]
        self.day_lbl.configure(text=f"{self.day:%Y-%m-%d}({wd})")
        for b in (self.in_btn, self.out_btn):
            b.configure(state="normal" if today else "disabled")
        if not today:
            self.say("지난 날 기록을 보는 중이에요. 입장은 [오늘]에서 해요.", "info")
        day = self.day.isoformat()
        s = counting.summary(self.conn, day)
        self.cards["people"].configure(text=f"{s['people']:,}명")
        self.cards["entries"].configure(text=f"{s['entries']:,}번")
        self.cards["reentries"].configure(text=f"{s['reentries']:,}번")
        self.cards["inside"].configure(text=f"{s['inside']:,}명")
        self.tv.delete(*self.tv.get_children())
        self.rows = {}
        for i, r in enumerate(counting.people(self.conn, day)[:500]):
            iid = str(r["id"])
            self.rows[iid] = r
            self.tv.insert("", "end", iid=iid, tags=(retro.stripe(i),), values=(
                r["name"], counting.hm(r["first_in"]), counting.hm(r["last_in"]), f"{r['entries']}번",
                f"{r['reentries']}번", "안" if r["inside"] else "밖"))
        target = next((iid for iid, r in self.rows.items() if r["name"] == select), None)
        if target:
            self.tv.selection_set(target)
            self.tv.see(target)
            self.on_select()          # now, not later (the select event may not come for the same row)
        else:
            self.hist.configure(text="")
        self.show_suggest()

    def on_select(self):
        sel = self.tv.selection()
        if not sel or sel[0] not in self.rows:
            return
        r = self.rows[sel[0]]
        times = [f"{counting.hm(at)} {'입장' if k == 'in' else '나감'}"
                 for k, at in counting.history(self.conn, r["id"])]
        self.hist.configure(text=f"{r['name']} 님: " + " → ".join(times))

    def show_suggest(self):
        """Names already in today's list that start with what was typed: tap to fill."""
        for w in self.suggest.winfo_children():
            w.destroy()
        typed = " ".join(self.name.get().split())
        if not typed or self.day != _dt.date.today():
            return
        for n in counting.names(self.conn, self.day.isoformat(), typed, limit=5):
            if n != typed:
                retro.button(self.suggest, n, lambda n=n: self.pick(n), font="small",
                             bg=retro.INFO_BG).pack(side="left", padx=(0, 4))

    def pick(self, name):
        self.keys.finish()
        self.name.set(name)
        self.entry.icursor("end")
        self.entry.focus_set()


def open_window(app):
    from .plugin_ui import require
    if not require(app.root, "counting"):
        return None
    w = CountingWindow(app)
    w.run()
    return w
