"""The cashier's second monitor (계산원 투모니터): the table floor plan and how
busy the shop is, so the cashier can see the tables while selling and act
(free a table, suggest take-out…).

Opens full size on the second monitor when one is connected; with only one
monitor it opens as a normal window that can be dragged. Read from the
cashier's own database (no network). Refreshed when a table changes and every
5 seconds (for the minutes counters)."""
from __future__ import annotations

import tkinter as tk

from . import retro
from .table_ui import FloorBoard, PicCache, ask_tap, from_wire

REFRESH_MS = 5000
LEVEL_COLORS = {"여유": "PRIMARY", "보통": "AMBER", "혼잡": "ERROR_FG", "꽉 참": "ERROR_FG"}


class SecondScreen(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("테이블 현황 - 매출 전표기")
        self.configure(bg=retro.BG)
        self._pics: dict[str, bytes] = {}
        mons = retro.monitors(app.root)
        self.on_second = len(mons) > 1
        if self.on_second:
            l, t, r, b = mons[1]
            try:
                self.overrideredirect(True)
            except tk.TclError:
                pass
            self.geometry(f"{r - l}x{b - t}+{l}+{t}")
        else:
            self.geometry("900x620+40+40")
        self.protocol("WM_DELETE_WINDOW", self.close)
        bar = tk.Frame(self, bg=retro.NAVY)
        bar.pack(fill="x")
        tk.Label(bar, text="테이블 현황", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["c_mid"],
                 padx=14, pady=8).pack(side="left")
        tk.Button(bar, text="닫기", command=self.close, bg=retro.BAR_LINE, fg=retro.WHITE, relief="flat", bd=0,
                  font=retro.F["bold"], padx=14, pady=8).pack(side="right", padx=4, pady=6)
        self.clock = tk.Label(bar, text="", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["bold"])
        self.clock.pack(side="right", padx=10)
        tk.Frame(self, bg=retro.ACCENT, height=5).pack(fill="x")
        head = tk.Frame(self, bg=retro.BG)
        head.pack(fill="x", padx=12, pady=(8, 0))
        self.level = tk.Label(head, text="", bg=retro.BG, font=retro.F["c_big"])
        self.level.pack(side="left")
        info = tk.Frame(head, bg=retro.BG)
        info.pack(side="left", padx=16)
        self.counts = tk.Label(info, text="", bg=retro.BG, fg=retro.BLACK, font=retro.F["c_label"], anchor="w")
        self.counts.pack(anchor="w")
        self.advice = tk.Label(info, text="", bg=retro.BG, fg=retro.GREY_TEXT, font=retro.F["bold"], anchor="w")
        self.advice.pack(anchor="w")
        self.board = FloorBoard(self, self.tap, PicCache(self._pics.get), big=True, bg=retro.BG)
        self.board.pack(fill="both", expand=True, padx=8, pady=8)
        self._job = None
        self.refresh()

    def refresh(self):
        from .. import table_chars, tables
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if self._job is not None:
            self.after_cancel(self._job)
        conn = self.app.conn
        ids, pics = table_chars.wire_pics(conn)
        self._pics.clear()
        self._pics.update(pics)
        self.board.show(from_wire(tables.wire(conn, ids, table_chars.wire_names(conn))))
        c = tables.congestion(conn)
        self.level.configure(text=c["level"], fg=getattr(retro, LEVEL_COLORS[c["level"]]))
        text = f"사용 중 {c['busy']} / {c['count']} · 빈 곳 {c['free']} · 최근 10분 주문 {c['recent']}건"
        if c["oldest_no"]:
            text += f" · 가장 오래: {c['oldest_no']}번 {c['oldest']}분"
        self.counts.configure(text=text)
        self.advice.configure(text=c["advice"])
        import datetime as _dt
        self.clock.configure(text=_dt.datetime.now().strftime("%H:%M"))
        self._job = self.after(REFRESH_MS, self.refresh)

    def tap(self, t):
        from .. import tables
        want = ask_tap(self, t)
        if want == "free":
            tables.free(self.app.conn, t["no"])
        elif want == "busy":
            tables.mark_busy(self.app.conn, t["no"])
        if want:
            self.app.tables_changed()

    def close(self):
        self.app.second_screen = None
        try:
            self.destroy()
        except tk.TclError:
            pass
