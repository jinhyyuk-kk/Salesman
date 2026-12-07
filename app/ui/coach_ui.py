"""[설정] → [체험판 지시하기]: the person running the practice (on any laptop on
the same Wi-Fi) sees each 체험판 window and tells it what happens:
switch it to the 문지기 / 주방 / 계산 practice, seat a guest at table N, or
"N번 손님이 주문서를 주고 나감". Not modal: the real program keeps working.
"""
from __future__ import annotations

import tkinter as tk

from .. import practice
from . import dialogs, retro

SCREENS = {"menu": "처음 화면", "door": "문지기 연습", "kitchen": "주방 연습", "cashier": "계산 연습",
           "serving": "서빙 안내"}


class CoachWindow(tk.Toplevel):
    current = None                       # one coach window at a time

    @classmethod
    def open(cls, parent):
        if cls.current is not None:
            try:
                cls.current.deiconify()
                cls.current.lift()
                return cls.current
            except tk.TclError:
                cls.current = None
        coach = practice.PracticeCoach()
        if not coach.start():
            dialogs.warn("체험판 지시하기를 열지 못했어요.\n이 창이 벌써 열려 있는지 확인해 주세요.", parent)
            return None
        cls.current = cls(parent, coach)
        return cls.current

    def __init__(self, parent, coach):
        super().__init__(parent)
        self.coach = coach
        self.sel = tk.StringVar()
        self.title("체험판 지시하기")
        self.configure(bg=retro.PANEL)
        self.resizable(False, False)
        retro.titlebar(self, "체험판 지시하기", self.close)
        self.protocol("WM_DELETE_WINDOW", self.close)
        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(padx=12, pady=8)
        retro.label(body, "같은 와이파이에서 체험판을 켠 노트북이 아래에 나와요.", font="bold",
                    bg=retro.PANEL).pack(anchor="w")
        self.list_f = tk.Frame(body, bg=retro.PANEL)
        self.list_f.pack(fill="x", pady=(4, 6))
        self.state_lbl = retro.label(body, "", font="normal", bg=retro.PANEL, justify="left", anchor="w")
        self.state_lbl.pack(fill="x", pady=(0, 6))

        row = tk.Frame(body, bg=retro.PANEL)
        row.pack(fill="x", pady=2)
        retro.label(row, "화면 바꾸기", font="bold", bg=retro.PANEL, width=10, anchor="w").pack(side="left")
        self.cmd_buttons = []
        for op, text, bg in (("door", "문지기 연습", retro.OK_BG), ("kitchen", "주방 연습", retro.WARM_BG),
                             ("cashier", "계산 연습", retro.SOFT_PRIMARY), ("menu", "처음 화면", None)):
            b = retro.button(row, text, lambda o=op: self.send(o), bg=bg)
            b.pack(side="left", padx=2)
            self.cmd_buttons.append(b)

        self.seat_btns, self.leave_btns = {}, {}
        for title, op, store in (("손님 앉히기", "seat", self.seat_btns),
                                 ("주문서를 주고 나감", "leave", self.leave_btns)):
            row = tk.Frame(body, bg=retro.PANEL)
            row.pack(fill="x", pady=2)
            retro.label(row, title, font="bold", bg=retro.PANEL, width=16, anchor="w").pack(side="left")
            for no in range(1, practice.TABLES + 1):
                b = retro.button(row, f"{no}번", lambda o=op, n=no: self.send(o, n), width=3)
                b.pack(side="left", padx=1)
                store[no] = b
                self.cmd_buttons.append(b)
        row = tk.Frame(body, bg=retro.PANEL)
        row.pack(fill="x", pady=(6, 2))
        for op, text, bg in (("seat_random", "아무 테이블에 앉히기", retro.SOFT_PRIMARY),
                             ("leave_random", "아무나 주문서 주고 나감", retro.WARM_BG),
                             ("reset", "테이블 처음부터", None)):
            b = retro.button(row, text, lambda o=op: self.send(o), bg=bg)
            b.pack(side="left", padx=2)
            self.cmd_buttons.append(b)
        self.msg = retro.label(body, "", font="bold", fg=retro.PRIMARY, bg=retro.PANEL)
        self.msg.pack(anchor="w", pady=(6, 0))
        retro.button(body, "닫기", self.close, width=8).pack(pady=(8, 2))
        self._shown = None
        self._job = None
        self.update_idletasks()
        x = parent.winfo_rootx() + 40
        y = parent.winfo_rooty() + 40
        self.geometry(f"+{x}+{y}")
        self._tick()

    # -------------------------------------------------------------- data
    def selected(self):
        key = self.sel.get()
        for t in self.coach.trainees():
            if t["key"] == key:
                return t
        return None

    def send(self, op, no=None):
        t = self.selected()
        if t is None:
            self.msg.configure(text="먼저 위에서 체험판 노트북을 골라 주세요.", fg=retro.ERROR_FG)
            return
        self.coach.send(t["key"], op, no)
        what = {"seat": f"{no}번에 손님 앉히기", "leave": f"{no}번 손님이 주문서를 주고 나감",
                "seat_random": "아무 테이블에 손님 앉히기", "leave_random": "아무 손님이 주문서를 주고 나감",
                "reset": "테이블 처음부터"}.get(op, SCREENS.get(op, op) + "으로 바꾸기")
        self.msg.configure(text=f"{t['name']}에 보냈어요: {what}", fg=retro.PRIMARY)

    def _tick(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self.render()
        self._job = self.after(500, self._tick)

    def render(self):
        ts = self.coach.trainees()
        key = [(t["key"], t["ip"], t["name"]) for t in ts]
        if key != self._shown:
            self._shown = key
            for w in self.list_f.winfo_children():
                w.destroy()
            if not ts:
                retro.label(self.list_f, "체험판을 켠 노트북을 찾는 중… (체험판 창을 켜 두세요)",
                            font="normal", fg=retro.GREY_TEXT, bg=retro.PANEL).pack(anchor="w")
            for t in ts:
                retro.radio(self.list_f, f"{t['name']} ({t['ip']})", t["key"], self.sel).pack(anchor="w")
            if ts and self.sel.get() not in {t["key"] for t in ts}:
                self.sel.set(ts[0]["key"])
        t = self.selected()
        if t is None:
            self.state_lbl.configure(text="")
            return
        st = t["state"]
        busy, left = set(st.get("busy") or []), set(st.get("left") or [])
        hand = st.get("hand") or []
        lines = [f"지금 화면: {SCREENS.get(st.get('screen'), '-')}",
                 f"손님 있는 테이블: {', '.join(map(str, sorted(busy - left))) or '없음'}"
                 f"   ·   나간 손님(아직 안 비움): {', '.join(map(str, sorted(left))) or '없음'}",
                 f"맞음 {st.get('ok', 0)} · 틀림 {st.get('bad', 0)}"
                 + (f"   ·   손에 든 주문서: {', '.join(f'{n}번' for n in hand)}" if hand else "")]
        if st.get("note"):
            lines.append(f"체험판에서: {st['note']}")
        waiting = self.coach.waiting(t["key"])
        if waiting:
            lines.append(f"보내는 중… ({waiting}개)")
        self.state_lbl.configure(text="\n".join(lines))
        for no, b in self.seat_btns.items():
            b.configure(bg=retro.BUSY_BG if no in busy else retro.BTN)
        for no, b in self.leave_btns.items():
            b.configure(bg=retro.WARN_BG if no in left else (retro.BTN if no in busy else retro.PANEL))

    def close(self):
        if self._job is not None:
            try:
                self.tk.call("after", "cancel", self._job)
            except tk.TclError:
                pass
        self.coach.stop()
        CoachWindow.current = None
        try:
            self.destroy()
        except tk.TclError:
            pass
