"""The cashier's second monitor (계산원 투모니터): the table floor plan and how
busy the shop is, so the cashier can see the tables while selling and act
(free a table, suggest take-out…).

Two ways to get it:
  * SecondScreen — a monitor plugged into the cashier's laptop. Opens full size
    on the second monitor (or as a normal window with only one monitor). Read
    from the cashier's own database.
  * RemoteSecondScreen — another laptop over Wi-Fi, given the role
    "두 번째 화면" in [연결된 기기 관리]. Tables come from the cashier like the
    테이블 관리 laptop gets them; the busy level comes with the leaderboard data.

When either opens it first shows "화면 비율을 조정하고 있습니다..." until the
window has its final size on that screen, then "완료", then the tables
(the floor plan is laid out in fractions of the window, so it fits any ratio)."""
from __future__ import annotations

import datetime as _dt
import tkinter as tk

from . import dialogs, retro
from .table_ui import FloorBoard, PicCache, ask_tap, from_wire

REFRESH_MS = 5000
LEVEL_COLORS = {"여유": "PRIMARY", "보통": "AMBER", "혼잡": "ERROR_FG", "꽉 참": "ERROR_FG"}
ADJUST_TEXT = "화면 비율을 조정하고 있습니다..."
DONE_TEXT = "완료"
ADJUST_STEP_MS = 150      # how often the window size is checked
ADJUST_MIN_MS = 1000      # the message stays at least this long
ADJUST_MAX_MS = 4000      # …and at most this long, even if the size keeps moving
ADJUST_STABLE = 3         # the same size this many checks in a row = settled
DONE_MS = 700             # "완료" shows this long


def counts_text(c: dict) -> str:
    text = f"사용 중 {c['busy']} / {c['count']} · 빈 곳 {c['free']} · 최근 10분 주문 {c['recent']}건"
    if c.get("oldest_no"):
        text += f" · 가장 오래: {c['oldest_no']}번 {c['oldest']}분"
    return text


class RatioAdjust:
    """Covers ``win`` with "화면 비율을 조정하고 있습니다..." until the window size
    stops changing, then shows "완료" and calls ``on_done(width, height)``."""

    def __init__(self, win, on_done=None):
        self.win = win
        self.on_done = on_done
        self.done = False
        self.size = None
        self._same = 0
        self._waited = 0
        self.cover = tk.Frame(win, bg=retro.NAVY)
        self.cover.place(x=0, y=0, relwidth=1, relheight=1)
        self.label = tk.Label(self.cover, text=ADJUST_TEXT, bg=retro.NAVY, fg=retro.WHITE, font=retro.F["c_big"])
        self.label.place(relx=0.5, rely=0.45, anchor="center")
        self.sub = tk.Label(self.cover, text="잠깐만 기다려 주세요", bg=retro.NAVY, fg=retro.AMBER,
                            font=retro.F["c_label"])
        self.sub.place(relx=0.5, rely=0.58, anchor="center")
        self.cover.lift()
        self._job = win.after(ADJUST_STEP_MS, self._check)

    def _check(self):
        self._job = None
        try:
            top = self.win.winfo_toplevel()
            top.update_idletasks()
            size = (top.winfo_width(), top.winfo_height())
        except tk.TclError:
            return
        self._waited += ADJUST_STEP_MS
        if size == self.size and size[0] > 1:
            self._same += 1
        else:
            self.size, self._same = size, 0
        if (self._same >= ADJUST_STABLE and self._waited >= ADJUST_MIN_MS) or self._waited >= ADJUST_MAX_MS:
            self.label.configure(text=DONE_TEXT, fg=retro.GREEN_ON_DARK)
            self.sub.configure(text=f"{size[0]} × {size[1]}")
            self._job = self.win.after(DONE_MS, self._finish)
        else:
            self._job = self.win.after(ADJUST_STEP_MS, self._check)

    def _finish(self):
        self._job = None
        self.done = True
        try:
            self.cover.destroy()
        except tk.TclError:
            pass
        if self.on_done:
            self.on_done(*(self.size or (0, 0)))

    def cancel(self):
        if self._job is not None:
            try:
                self.win.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None


class CongestionPanel(tk.Frame):
    """The busy level, counts, advice and the tappable floor plan."""

    def __init__(self, parent, on_tap, pics: PicCache):
        super().__init__(parent, bg=retro.BG)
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
        self.board = FloorBoard(self, on_tap, pics, big=True, bg=retro.BG)
        self.board.pack(fill="both", expand=True, padx=8, pady=8)

    def show(self, tables: list[dict], cong: dict | None, pending: dict | None = None) -> None:
        self.board.show(tables, pending)
        if cong and cong.get("level") in LEVEL_COLORS:
            self.level.configure(text=cong["level"], fg=getattr(retro, LEVEL_COLORS[cong["level"]]))
            self.counts.configure(text=counts_text(cong))
            self.advice.configure(text=str(cong.get("advice") or ""))

    def message(self, level: str, text: str = "") -> None:
        self.level.configure(text=level, fg=retro.GREY_TEXT)
        self.counts.configure(text=text)
        self.advice.configure(text="")


def _title_bar(parent, title, close_text, on_close):
    bar = tk.Frame(parent, bg=retro.NAVY)
    bar.pack(fill="x")
    tk.Label(bar, text=title, bg=retro.NAVY, fg=retro.WHITE, font=retro.F["c_mid"],
             padx=14, pady=8).pack(side="left")
    tk.Button(bar, text=close_text, command=on_close, bg=retro.BAR_LINE, fg=retro.WHITE, relief="flat", bd=0,
              font=retro.F["bold"], padx=14, pady=8).pack(side="right", padx=4, pady=6)
    clock = tk.Label(bar, text="", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["bold"])
    clock.pack(side="right", padx=10)
    tk.Frame(parent, bg=retro.ACCENT, height=5).pack(fill="x")
    return clock


class SecondScreen(tk.Toplevel):
    """A monitor plugged into the cashier's laptop."""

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
        self.clock = _title_bar(self, "테이블 현황", "닫기", self.close)
        self.panel = CongestionPanel(self, self.tap, PicCache(self._pics.get))
        self.panel.pack(fill="both", expand=True)
        self._job = None
        self.adjust = RatioAdjust(self)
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
        self.panel.show(from_wire(tables.wire(conn, ids, table_chars.wire_names(conn))), tables.congestion(conn))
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
        self.adjust.cancel()
        try:
            self.destroy()
        except tk.TclError:
            pass


class RemoteSecondScreen:
    """Another laptop over Wi-Fi with the role "두 번째 화면" (full screen).
    ``link`` is a TableLink (tables + taps); show_board() gets the busy level."""

    def __init__(self, win, link, on_quit=None):
        self.win = win
        self.link = link
        self.on_quit = on_quit
        self.closed = False
        self.cong = None
        self._shown = None
        self.frame = tk.Frame(win, bg=retro.BG)
        self.frame.pack(fill="both", expand=True)
        self.clock = _title_bar(self.frame, "두 번째 화면 · 테이블 현황", "끝내기", self.quit)
        self.status = tk.Label(self.clock.master, text="", bg=retro.NAVY, fg=retro.AMBER, font=retro.F["bold"])
        self.status.pack(side="right", padx=10)
        self.panel = CongestionPanel(self.frame, self.tap, PicCache(link.picture))
        self.panel.pack(fill="both", expand=True)
        self.panel.message("연결 기다리는 중", "계산대(관리자 노트북)를 찾고 있어요…")
        top = win.winfo_toplevel()
        top.bind("<F11>", lambda e: self.set_full(not self._is_full()))
        top.bind("<Escape>", lambda e: self.set_full(False))
        self.set_full(True)
        self.adjust = RatioAdjust(self.frame)
        self._poll()

    def _is_full(self) -> bool:
        try:
            return bool(self.win.winfo_toplevel().attributes("-fullscreen"))
        except tk.TclError:
            return False

    def set_full(self, on: bool):
        try:
            self.win.winfo_toplevel().attributes("-fullscreen", bool(on))
        except tk.TclError:
            pass

    def show_board(self, b, connected=True):
        """Called by DeviceRunner with the admin's leaderboard data (has "cong")."""
        if isinstance(b, dict) and isinstance(b.get("cong"), dict):
            self.cong = b["cong"]

    def tap(self, t):
        if not self.link.connected():
            dialogs.warn("계산대와 연결이 안 됐어요.\n와이파이를 확인해 주세요.", self.win)
            return
        want = ask_tap(self.win, t)
        if want:
            self.link.request(t["no"], want, t.get("slip", ""))
            self._render()

    def _render(self):
        self.clock.configure(text=_dt.datetime.now().strftime("%H:%M"))
        got = self.link.latest()
        if got is None:
            self.status.configure(text="○ 계산대를 찾는 중…", fg=retro.AMBER)
            return
        if self.link.connected():
            self.status.configure(text="● 계산대와 연결됨", fg=retro.GREEN_ON_DARK)
        else:
            self.status.configure(text="✖ 계산대와 연결이 끊겼어요", fg=retro.RED)
        tables = from_wire(got[1])
        if not tables:
            self.panel.message("테이블 꺼짐", "계산대에서 [테이블 번호 쓰기]가 꺼져 있어요.")
            return
        pending = self.link.pending()
        key = (got[0], repr(self.cong), repr(pending))
        if key == self._shown:
            return
        self._shown = key
        self.panel.show(tables, self.cong, pending)

    def _poll(self):
        if self.closed:
            return
        try:
            self._render()
        finally:
            self.win.after(300, self._poll)

    def quit(self):
        if dialogs.yesno("프로그램을 끌까요?", self.win):
            self.close()
            if self.on_quit:
                self.on_quit()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.adjust.cancel()
        self.link.stop()
