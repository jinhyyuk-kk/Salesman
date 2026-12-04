"""Table numbers 1~8: the board of tables, the cashier's [F7 테이블] window,
and the table-manager laptop (3rd laptop, for the staff who clear tables).

A tile shows "사용 중" (pink) or "비어 있음" (green). Tapping a busy tile
asks "N번 테이블을 비울까요?" and makes it free again; the cashier then gives
it to a later guest (rotation). Tapping a free tile can mark it busy by hand.
"""
from __future__ import annotations

import json
import logging
import os
import tkinter as tk

from .. import link as link_mod, paths
from . import dialogs, retro

log = logging.getLogger("salesslip")

BUSY_BG = "#FFD3DE"
FREE_BG = "#D4F3E6"
WAIT_BG = "#FFF1C9"


def from_wire(rows) -> list[dict]:
    """[[no, busy, order, 'HH:MM', slip], ...] -> [{no, busy, order, since, slip}]."""
    out = []
    for r in rows or ():
        try:
            out.append({"no": int(r[0]), "busy": bool(r[1]), "order": int(r[2] or 0),
                        "since": str(r[3] or ""), "slip": str(r[4] or "") if len(r) > 4 else ""})
        except (TypeError, ValueError, IndexError):
            continue
    return out


def from_db(states) -> list[dict]:
    return [{"no": t["no"], "busy": t["busy"], "order": t["order"], "since": t["since"][11:16],
             "slip": t["slip_no"]} for t in states]


def ask_tap(parent, t: dict) -> str | None:
    """Confirm a tap on a tile. Returns 'free', 'busy' or None."""
    if t["busy"]:
        if dialogs.yesno(f"{t['no']}번 테이블 손님이 가셨나요?\n'비어 있음'으로 바꿀까요?", parent):
            return "free"
    elif dialogs.yesno(f"{t['no']}번 테이블을 '사용 중'으로 바꿀까요?\n(새로 판매하지 않고 손님이 앉았을 때)", parent):
        return "busy"
    return None


class TableBoard(tk.Frame):
    """4 x 2 tiles. ``on_tap(table_dict)`` is called on a tap."""

    def __init__(self, parent, on_tap, big: bool = False, bg=None, cols: int = 4):
        bg = bg or retro.PANEL
        super().__init__(parent, bg=bg)
        self.on_tap = on_tap
        self.big = big
        self.cols = cols
        self.tiles: dict[int, tuple] = {}
        self.data: dict[int, dict] = {}
        self._shown = None

    def _tile(self, no: int):
        f_no, f_state, f_info = (("c_huge", "c_big", "c_label") if self.big else ("c_big", "big", "small"))
        tile = tk.Frame(self, bg=FREE_BG, highlightthickness=2, highlightbackground=retro.OUTLINE,
                        cursor="hand2")
        inner = tk.Frame(tile, bg=FREE_BG)      # pack(expand) keeps the text in the middle
        inner.pack(expand=True, padx=4, pady=(6, 6))
        n = tk.Label(inner, text=f"{no}번", bg=FREE_BG, fg=retro.BLACK, font=retro.F[f_no])
        s = tk.Label(inner, text="", bg=FREE_BG, fg=retro.BLACK, font=retro.F[f_state])
        i = tk.Label(inner, text="", bg=FREE_BG, fg=retro.GREY_TEXT, font=retro.F[f_info])
        n.pack()
        s.pack()
        i.pack()
        tile.inner = inner
        for w in (tile, inner, n, s, i):
            w.bind("<Button-1>", lambda e, k=no: self._tap(k))
        r, c = divmod(no - 1, self.cols)
        tile.grid(row=r, column=c, sticky="nsew", padx=6, pady=6)
        self.grid_columnconfigure(c, weight=1, uniform="t")
        self.grid_rowconfigure(r, weight=1, uniform="t")
        self.tiles[no] = (tile, n, s, i)
        return self.tiles[no]

    def _tap(self, no):
        t = self.data.get(no)
        if t is not None:
            self.on_tap(dict(t))

    def show(self, tables: list[dict], pending: dict | None = None) -> None:
        pending = pending or {}
        key = json.dumps([tables, sorted(pending.items())], ensure_ascii=False)
        if key == self._shown:
            return
        self._shown = key
        for t in tables:
            no = t["no"]
            self.data[no] = t
            tile, n, s, i = self.tiles.get(no) or self._tile(no)
            want = pending.get(no)
            if want:
                bg, state, info = WAIT_BG, ("비우는 중…" if want == "free" else "바꾸는 중…"), "계산대에 보내는 중"
            elif t["busy"]:
                bg, state = BUSY_BG, "사용 중"
                bits = []
                if t.get("since"):
                    bits.append(f"{t['since']}부터")
                if t.get("order"):
                    bits.append(f"주문 {t['order']:02d}")
                info = " · ".join(bits) or "손님 있음"
            else:
                bg, state, info = FREE_BG, "비어 있음", "누르면 '사용 중'"
            fg = retro.ERROR_FG if t["busy"] and not want else (retro.PRIMARY if not want else retro.BLACK)
            tile.configure(bg=bg, highlightbackground=retro.darker(bg, 0.8))
            tile.inner.configure(bg=bg)
            n.configure(bg=bg)
            s.configure(bg=bg, text=state, fg=fg)
            i.configure(bg=bg, text=info)
        for no in [k for k in self.tiles if k not in {t["no"] for t in tables}]:
            self.tiles.pop(no)[0].destroy()
            self.data.pop(no, None)


# ------------------------------------------------- cashier: F7 테이블 window

class TablesDialog(dialogs._Modal):
    """The cashier's view of the 8 tables (not modal-blocking for the network:
    the app's own after() loop keeps refreshing it)."""

    def __init__(self, app):
        super().__init__(app.root, "테이블")
        self.app = app
        head = tk.Frame(self, bg=retro.PANEL)
        head.pack(fill="x", padx=14, pady=(10, 0))
        self.count_lbl = retro.label(head, "", font="big")
        self.count_lbl.pack(side="left")
        retro.label(self, "손님이 가면 그 테이블을 눌러 '비어 있음'으로 바꿔 주세요. 다음 손님에게 다시 배정돼요.",
                    font="small", fg=retro.GREY_TEXT).pack(anchor="w", padx=14)
        self.board = TableBoard(self, self.tap)
        self.board.pack(fill="both", expand=True, padx=8, pady=6)
        row = tk.Frame(self, bg=retro.PANEL)
        row.pack(pady=(0, 12))
        retro.button(row, "닫기", self.cancel, width=8, font="button", pady=10).pack()
        self.refresh()

    def refresh(self):
        from .. import tables
        st = from_db(tables.states(self.app.conn))
        self.board.show(st)
        free = sum(1 for t in st if not t["busy"])
        self.count_lbl.configure(text=f"빈 테이블 {free} / {len(st)}",
                                 fg=retro.ERROR_FG if free == 0 else retro.PRIMARY)

    def tap(self, t):
        from .. import tables
        want = ask_tap(self, t)
        if want == "free":
            tables.free(self.app.conn, t["no"])
        elif want == "busy":
            tables.mark_busy(self.app.conn, t["no"])
        if want:
            self.app.tables_changed()

    def cancel(self):
        self.app.tables_dialog = None
        super().cancel()


# -------------------------------------------------- table-manager laptop

def _settings_path() -> str:
    return os.path.join(paths.data_dir(), "table_manager.json")


def load_settings() -> dict:
    try:
        with open(_settings_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(**kw) -> None:
    d = load_settings()
    d.update(kw)
    try:
        with open(_settings_path(), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except OSError:
        log.warning("table manager settings not saved")


class ManagerScreen:
    """Full window on the table-manager laptop: 8 big tiles, updated from the cashier."""

    def __init__(self, win, link, on_quit=None):
        self.win = win
        self.link = link
        self.on_quit = on_quit
        self.closed = False
        self._seen_at = None
        self.frame = tk.Frame(win, bg=retro.BG)
        self.frame.pack(fill="both", expand=True)
        bar = tk.Frame(self.frame, bg=retro.NAVY)
        bar.pack(side="top", fill="x")
        tk.Label(bar, text="테이블 관리", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["c_mid"],
                 padx=14, pady=8).pack(side="left")
        for text, fn in (("끝내기", self.quit), ("전체 화면 F11", self.toggle_full)):
            tk.Button(bar, text=text, command=fn, bg=retro.BAR_LINE, fg=retro.WHITE,
                      activebackground=retro.darker(retro.BAR_LINE, 0.8), activeforeground=retro.WHITE,
                      relief="flat", bd=0, font=retro.F["bold"], padx=14, pady=8,
                      cursor="hand2").pack(side="right", padx=3, pady=6)
        self.status_lbl = tk.Label(bar, text="", bg=retro.NAVY, fg=retro.AMBER, font=retro.F["bold"])
        self.status_lbl.pack(side="right", padx=10)
        tk.Frame(self.frame, bg=retro.ACCENT, height=5).pack(side="top", fill="x")
        head = tk.Frame(self.frame, bg=retro.BG)
        head.pack(fill="x", padx=14, pady=(10, 0))
        self.count_lbl = tk.Label(head, text="", bg=retro.BG, fg=retro.PRIMARY, font=retro.F["c_big"])
        self.count_lbl.pack(side="left")
        self.hint_lbl = tk.Label(head, text="손님이 가면 그 테이블을 눌러 '비어 있음'으로 바꿔 주세요.",
                                 bg=retro.BG, fg=retro.GREY_TEXT, font=retro.F["c_label"])
        self.hint_lbl.pack(side="left", padx=16)
        self.board = TableBoard(self.frame, self.tap, big=True, bg=retro.BG)
        self.board.pack(fill="both", expand=True, padx=10, pady=10)
        w = win.winfo_toplevel()
        w.bind("<F11>", lambda e: self.toggle_full())
        w.bind("<Escape>", lambda e: self.set_full(False))
        for seq in ("<Control-q>", "<Control-Q>"):
            w.bind(seq, lambda e: self.quit())
        self.board.show([{"no": n, "busy": False, "order": 0, "since": "", "slip": ""}
                         for n in range(1, 9)])
        self._poll()

    def tap(self, t):
        if not self.link.connected():
            dialogs.warn("계산대와 연결이 안 됐어요.\n와이파이와 연결 번호를 확인해 주세요.", self.win)
            return
        want = ask_tap(self.win, t)
        if want:
            self.link.request(t["no"], want, t.get("slip", ""))
            self._render()

    def _render(self):
        got = self.link.latest()
        connected = self.link.connected()
        if got is None:
            self.status_lbl.configure(text=f"○ 계산대를 찾는 중… ({self.link.code or '번호 없음'})",
                                      fg=retro.AMBER)
            self.count_lbl.configure(text="연결 기다리는 중", fg=retro.GREY_TEXT)
            return
        tables = from_wire(got[1])
        if connected:
            self.status_lbl.configure(text=f"● 계산대와 연결됨 ({self.link.code or '아무 번호'})",
                                      fg=retro.GREEN_ON_DARK)
        else:
            self.status_lbl.configure(text="✖ 계산대와 연결이 끊겼어요", fg=retro.RED)
        if not tables:
            self.count_lbl.configure(text="계산대에서 [테이블 번호 쓰기]가 꺼져 있어요", fg=retro.ERROR_FG)
            return
        self.board.show(tables, self.link.pending())
        free = sum(1 for t in tables if not t["busy"])
        self.count_lbl.configure(text=f"빈 테이블 {free} / {len(tables)}",
                                 fg=retro.ERROR_FG if free == 0 else retro.PRIMARY)

    def _poll(self):
        if self.closed:
            return
        try:
            self._render()
        finally:
            self.win.after(300, self._poll)

    def toggle_full(self):
        try:
            top = self.win.winfo_toplevel()
            self.set_full(not top.attributes("-fullscreen"))
        except tk.TclError:
            pass

    def set_full(self, on: bool):
        try:
            self.win.winfo_toplevel().attributes("-fullscreen", bool(on))
        except tk.TclError:
            pass

    def quit(self):
        self.close()
        if self.on_quit:
            self.on_quit()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.link.stop()


class ManagerSetup(tk.Frame):
    """Ask for the link number (and, rarely, the cashier laptop's address)."""

    def __init__(self, root, on_start, on_back=None):
        super().__init__(root, bg=retro.BG)
        self.on_start = on_start
        self.pack(fill="both", expand=True)
        cfg = load_settings()
        box = retro.panel(self, bd=3)
        box.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(box, text="테이블 관리 준비", bg=retro.NAVY, fg=retro.WHITE, font=retro.F["title"],
                 anchor="w", padx=12, pady=8).pack(fill="x")
        tk.Frame(box, bg=retro.ACCENT, height=4).pack(fill="x")
        inner = tk.Frame(box, bg=retro.PANEL)
        inner.pack(padx=30, pady=16)
        retro.label(inner, "테이블 관리 (담당자용)", font="big").pack()
        retro.label(inner, "계산대 노트북과 같은 와이파이(또는 핫스팟)에 연결해 주세요.\n"
                           "계산대 [F5 설정]에 나온 연결 번호를 넣어 주세요.\n"
                           "계산대에서 [테이블 번호 쓰기]를 켜야 해요.",
                    justify="center").pack(pady=(6, 8))
        form = tk.Frame(inner, bg=retro.PANEL)
        form.pack()
        self.code = tk.StringVar(value=cfg.get("code", ""))
        self.peer = tk.StringVar(value=cfg.get("peer", ""))
        retro.label(form, "연결 번호 (4자리)", font="bold").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        e = retro.entry(form, width=8, var=self.code, font="num_bold", justify="center")
        e.grid(row=0, column=1, sticky="w", pady=3)
        retro.label(form, "계산대 주소 (모르면 비워 두기)", font="small").grid(row=1, column=0, sticky="e", padx=4, pady=3)
        retro.entry(form, width=16, var=self.peer).grid(row=1, column=1, sticky="w", pady=3)
        self.msg = retro.label(inner, "", font="bold", fg=retro.ERROR_FG)
        self.msg.pack(pady=2)
        row = tk.Frame(inner, bg=retro.PANEL)
        row.pack(pady=(4, 0))
        retro.button(row, "테이블 관리 시작", self.submit, bg=retro.PRIMARY, font="button", padx=24, pady=12).pack(
            side="left", padx=4)
        if on_back:
            retro.button(row, "뒤로", lambda: (self.destroy(), on_back()), font="button", pady=12).pack(
                side="left", padx=4)
        retro.label(inner, "'방화벽' 창이 뜨면 [허용]을 눌러 주세요.", font="small",
                    fg=retro.GREY_TEXT).pack(pady=(10, 0))
        e.bind("<Return>", lambda ev: self.submit())
        e.focus_set()

    def submit(self):
        code = link_mod.clean_code(self.code.get())
        if self.code.get().strip() and len(code) != 4:
            self.msg.configure(text="연결 번호는 숫자 4자리예요. (모르면 비워 두기)", fg=retro.ERROR_FG)
            return
        peer = self.peer.get().replace(" ", "")
        if peer:
            bits = peer.split(".")
            if len(bits) != 4 or not all(b.isdigit() and 0 <= int(b) <= 255 for b in bits):
                self.msg.configure(text="주소는 예: 192.168.137.1 처럼 넣어 주세요.", fg=retro.ERROR_FG)
                return
        save_settings(code=code, peer=peer)
        self.destroy()
        self.on_start(code, [peer] if peer else [])


def start(root, on_back=None):
    """Setup page, then the table-manager screen in the same window."""
    def go(code, peers):
        lk = link_mod.TableLink(code, peers, listen_port=link_mod.TABLE_PORT, send_port=link_mod.CASHIER_PORT)
        if not lk.start():
            dialogs.error("테이블 관리를 준비하지 못했어요. 프로그램이 두 번 켜져 있는지 확인해 주세요.", root)
            root.destroy()
            return
        root.title("테이블 관리 - 매출 전표기")
        screen = ManagerScreen(root, lk, on_quit=root.destroy)
        root.protocol("WM_DELETE_WINDOW", screen.quit)
        root._table_screen = screen
    ManagerSetup(root, go, on_back)
