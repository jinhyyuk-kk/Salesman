"""수험용 잠금 화면: when the 체험판 hears the 관리자 PC (practice.AdminWatch),
the whole screen turns white with blue writing and the 체험판 cannot be used.
Only the admin opens it again: [전환] → this PC's admin password → the
screen goes away and Windows and the 체험판 are back.

How it stays in front (no change to Windows itself):
  * one full-screen, always-on-top window on the main monitor (it also covers
    the taskbar); the X and Alt+F4 do nothing;
  * every half second it is put on top again and takes the focus back if
    another program took it.
Ctrl+Alt+Del (Windows' own screen) can never be blocked by a program, and that
is on purpose: the PC itself is never locked for good.
"""
from __future__ import annotations

import logging
import time
import tkinter as tk

from .. import models
from . import retro

log = logging.getLogger("salesslip")

WHITE = "#FFFFFF"
BLUE = "#1B64DA"
SOFT = "#E8F3FF"
RED = "#E42939"
LINES = (
    "본 PC는 관리자 PC가 연결되어 수험용 프로그램으로 전환되었습니다.",
    "본인이 배우고 싶은 경우 주기적으로 저장하여 개인 메모리 장치로 가져가시기 바랍니다.",
    "PC를 파손 및 분실 시 수험자 책임입니다.",
    "시험 잘 치세요.",
)
KEEP_MS = 500              # how often the screen is put on top again
MAX_TRIES = 5              # wrong passwords in a row before a short wait
WAIT_SECS = 30
WRONG = "비밀번호가 맞지 않아요."
NO_PW = "이 PC에는 관리자 비밀번호가 없어요. [확인]을 누르면 열려요."


def _no_all(widget):
    tags = tuple(t for t in widget.bindtags() if t != "all")
    widget.bindtags(tags)
    for c in widget.winfo_children():
        _no_all(c)


class ExamLock:
    """The lock screen over ``root``. ``pw_hash``: this PC's admin password
    (models.hash_password form; '' = none set). ``on_open`` runs after [전환]."""

    def __init__(self, root, pw_hash: str, on_open=None):
        self.root = root
        self.pw_hash = pw_hash or ""
        self.on_open = on_open
        self.bad = 0
        self.wait_until = 0.0
        self._job = None
        self.closed = False
        w = self.win = tk.Toplevel(root, bg=WHITE)
        w.title("수험용 프로그램")
        w.protocol("WM_DELETE_WINDOW", lambda: None)
        for key in ("<Alt-F4>", "<Escape>"):
            w.bind(key, lambda e: "break")
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"{sw}x{sh}+0+0")
        for attr in ("-fullscreen", "-topmost"):
            try:
                w.attributes(attr, True)
            except tk.TclError:
                pass

        mid = tk.Frame(w, bg=WHITE)
        mid.place(relx=0.5, rely=0.42, anchor="center")
        wrap = max(400, int(sw * 0.8))
        for text in LINES:
            tk.Label(mid, text="* " + text, bg=WHITE, fg=BLUE, font=retro.F["c_mid"], justify="left",
                     anchor="w", wraplength=wrap).pack(anchor="w", pady=10)

        # [전환] (bottom right) → the password row
        low = tk.Frame(w, bg=WHITE)
        low.place(relx=1.0, rely=1.0, anchor="se", x=-24, y=-24)
        self.form = tk.Frame(low, bg=WHITE)
        tk.Label(self.form, text="관리자 비밀번호", bg=WHITE, fg=BLUE, font=retro.F["bold"]).pack(side="left", padx=(0, 8))
        self.pw = tk.StringVar()
        self.entry = tk.Entry(self.form, textvariable=self.pw, show="*", width=14, font=retro.F["num"],
                              relief="solid", bd=1, highlightthickness=2, highlightcolor=BLUE,
                              highlightbackground=SOFT)
        self.entry.pack(side="left", ipady=4)
        self.entry.bind("<Return>", lambda e: self.check())
        self.entry.bind("<Escape>", lambda e: self.hide_form() or "break")
        self._btn(self.form, "확인", self.check, solid=True).pack(side="left", padx=(8, 0))
        self._btn(self.form, "취소", self.hide_form).pack(side="left", padx=(6, 0))
        self.msg = tk.Label(low, text="", bg=WHITE, fg=RED, font=retro.F["normal"])
        self.switch = self._btn(low, "전환", self.show_form)
        self.switch.pack(side="right")
        _no_all(w)        # keys typed here never reach the 체험판's own shortcuts (bind_all)
        self._keep()

    def _btn(self, parent, text, cmd, solid=False):
        bg, fg = (BLUE, WHITE) if solid else (WHITE, BLUE)
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=SOFT if not solid else BLUE,
                         activeforeground=fg, relief="solid", bd=1, highlightthickness=0, font=retro.F["bold"],
                         padx=16, pady=6, cursor="hand2")

    # ------------------------------------------------------------ password
    def show_form(self):
        self.switch.pack_forget()
        self.msg.configure(text="" if self.pw_hash else NO_PW)
        self.msg.pack(side="top", anchor="e", pady=(0, 6))
        self.form.pack(side="top", anchor="e")
        self.pw.set("")
        self.entry.focus_set()

    def hide_form(self):
        self.form.pack_forget()
        self.msg.pack_forget()
        self.pw.set("")
        self.switch.pack(side="right")
        self.win.focus_set()

    def check(self) -> bool:
        """[확인]: the right password opens the screen. Returns True if it opened."""
        now = time.monotonic()
        if now < self.wait_until:
            self.msg.configure(text=f"{int(self.wait_until - now) + 1}초 뒤에 다시 해 보세요.")
            return False
        pw = self.pw.get()
        self.pw.set("")
        if self.pw_hash and not models.verify_password_hash(pw, self.pw_hash):
            self.bad += 1
            if self.bad >= MAX_TRIES:
                self.bad = 0
                self.wait_until = now + WAIT_SECS
                self.msg.configure(text=f"{WRONG} {WAIT_SECS}초 뒤에 다시 해 보세요.")
            else:
                self.msg.configure(text=WRONG)
            self.entry.focus_set()
            return False
        self.open()
        return True

    def open(self):
        """Take the lock screen away: Windows and the 체험판 are back."""
        if self.closed:
            return
        self.closed = True
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except tk.TclError:
                pass
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        log.info("practice: exam lock opened by the admin password")
        if self.on_open is not None:
            self.on_open()

    # ------------------------------------------------------- stay in front
    def _keep(self):
        if self.closed:
            return
        try:
            if not self.win.winfo_exists():
                return
            self.win.lift()
            self.win.attributes("-topmost", True)
            try:
                f = self.win.focus_get()
            except (KeyError, tk.TclError):
                f = None
            if f is None or not str(f).startswith(str(self.win)):   # another program (or the 체험판) has it
                (self.entry if self.form.winfo_ismapped() else self.win).focus_force()
        except tk.TclError:
            return
        self._job = self.root.after(KEEP_MS, self._keep)
