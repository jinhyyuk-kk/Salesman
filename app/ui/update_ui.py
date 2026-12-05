"""프로그램 업데이트 window (설정 → [업데이트], the top bar's "새 버전 있어요", the login screen).

Network work runs in a background thread; results come back through a queue
that the window polls with after() (tkinter is touched only here, on the main
thread)."""
from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk

from .. import models, updater
from . import dialogs, retro

log = logging.getLogger("salesslip")


def run_bg(widget, fn, done, failed):
    """fn() in a thread; done(result) / failed(exc) on the main thread."""
    q: queue.Queue = queue.Queue()

    def work():
        try:
            q.put((True, fn()))
        except Exception as e:          # noqa: BLE001 - shown as a simple message
            q.put((False, e))

    def poll():
        try:
            ok, val = q.get_nowait()
        except queue.Empty:
            try:
                widget.after(100, poll)
            except tk.TclError:
                pass                    # window closed meanwhile
            return
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return
        (done if ok else failed)(val)
    threading.Thread(target=work, daemon=True, name="update").start()
    widget.after(100, poll)


def error_text(e: Exception) -> str:
    if isinstance(e, updater.UpdateError):
        return str(e)
    log.error("update failed: %r", e)
    return updater.FAILED


class UpdateDialog(dialogs._Modal):
    """conn: the open database (settings, password, backup).
    on_exit(): close the program (after the installer was started)."""

    def __init__(self, parent, conn, on_exit, found: dict | None = None):
        super().__init__(parent, "프로그램 업데이트")
        self.conn = conn
        self.on_exit = on_exit
        self.res: dict | None = None
        self.busy = False
        self.cancel_flag = False
        self.mode = updater.mode()
        self.branch = updater.saved_branch(conn) or updater.build_info().get("branch", "")

        body = tk.Frame(self, bg=retro.PANEL)
        body.pack(padx=18, pady=(12, 4), fill="x")
        retro.label(body, "지금 버전", font="bold").grid(row=0, column=0, sticky="w", pady=2)
        retro.label(body, updater.version_text(), font="normal").grid(row=0, column=1, sticky="w", padx=8)
        retro.label(body, "받을 곳", font="bold").grid(row=1, column=0, sticky="w", pady=2)
        self.branch_lbl = retro.label(body, "", font="normal")
        self.branch_lbl.grid(row=1, column=1, sticky="w", padx=8)
        self.branch_btn = retro.button(body, "브랜치 바꾸기", self.pick_branch, font="small")
        self.branch_btn.grid(row=1, column=2, padx=4)
        self.state = retro.label(self, "", font="button", fg=retro.PRIMARY, bg=retro.PANEL,
                                 justify="left", wraplength=480)
        self.state.pack(padx=18, pady=(8, 2), anchor="w")
        self.bar = tk.Canvas(self, width=440, height=18, bg=retro.WHITE, highlightthickness=1,
                             highlightbackground=retro.GREY_TEXT)
        self.bar_fill = self.bar.create_rectangle(0, 0, 0, 18, fill=retro.PRIMARY, width=0)
        self.note = retro.label(self, "업데이트해도 팔던 내용과 매출은 그대로 남아요. (미리 백업도 해요)",
                                font="small", fg=retro.GREY_TEXT, bg=retro.PANEL)
        self.note.pack(padx=18, pady=(2, 4), anchor="w")
        self.auto = tk.IntVar(value=1 if updater.auto_on(conn) else 0)
        tk.Checkbutton(self, text="프로그램을 켤 때 새 버전이 있는지 알아보기 (인터넷이 될 때만)",
                       variable=self.auto, command=self.toggle_auto, bg=retro.PANEL,
                       activebackground=retro.PANEL, font=retro.F["small"]).pack(padx=14, anchor="w")
        row = tk.Frame(self, bg=retro.PANEL)
        row.pack(pady=(8, 14))
        self.check_btn = retro.button(row, "새 버전 확인", self.check, font="button", width=10)
        self.check_btn.pack(side="left", padx=4)
        self.go_btn = retro.button(row, "업데이트 하기", self.go, bg=retro.PRIMARY, font="button", width=10,
                                   state="disabled")
        self.go_btn.pack(side="left", padx=4)
        retro.button(row, "닫기", self.cancel, font="button", width=6).pack(side="left", padx=4)
        self._show_branch()
        if self.mode == "dev":
            self.state.configure(text="개발용으로 켠 프로그램이라 업데이트는 확인만 할 수 있어요.")
        if found:
            self._checked(found)
        else:
            self.after(50, self.check)

    # ------------------------------------------------------------ branch
    def _show_branch(self):
        self.branch_lbl.configure(text=f"GitHub · {self.branch}" if self.branch else "GitHub · (기본 브랜치)")

    def pick_branch(self):
        if self.busy:
            return
        self._busy(True, "브랜치 목록을 받는 중…")

        def done(names):
            self._busy(False, "")
            if not names:
                self.state.configure(text="브랜치를 찾지 못했어요.")
                return
            key = choose_branch(self, names, self.branch)
            if key and key != self.branch:
                self.branch = key
                updater.set_branch(self.conn, key)
                self._show_branch()
                self.check()
        run_bg(self, updater.branches, done, self._failed)

    # ------------------------------------------------------------- check
    def check(self):
        if self.busy:
            return
        self.res = None
        self.go_btn.configure(state="disabled")
        self._busy(True, "새 버전이 있는지 알아보는 중…")
        branch = self.branch

        def job():
            b = branch or updater.default_branch()
            return updater.check(b)
        run_bg(self, job, self._checked, self._failed)

    def _checked(self, res):
        self._busy(False, updater.describe(res))
        if not self.branch:
            self.branch = res["branch"]
            self._show_branch()
        self.res = res
        ok = res.get("available") and self.mode != "dev"
        self.go_btn.configure(state="normal" if ok else "disabled")
        self.state.configure(fg=retro.PRIMARY if ok else retro.BLACK)

    def _failed(self, e):
        self._busy(False, error_text(e))
        self.state.configure(fg=retro.ERROR_FG)

    def _busy(self, on: bool, text: str):
        self.busy = on
        self.state.configure(text=text, fg=retro.PRIMARY)
        for b in (self.check_btn, self.branch_btn):
            b.configure(state="disabled" if on else "normal")

    def toggle_auto(self):
        updater.set_auto(self.conn, bool(self.auto.get()))

    # ------------------------------------------------------------ update
    def go(self):
        res = self.res
        if not res or self.busy:
            return
        if not dialogs.yesno("업데이트하면 프로그램이 잠깐 꺼졌다가 새 버전으로 다시 켜져요.\n"
                             "장바구니와 매출은 그대로 남아요. 할까요?", self):
            return
        pw = dialogs.ask_text(self, "업데이트하려면 관리자 비밀번호를 넣어 주세요.", show="*")
        if pw is None:
            return
        if not models.check_password(self.conn, pw):
            dialogs.warn("비밀번호가 맞지 않아요.", self)
            return
        self.go_btn.configure(state="disabled")
        self._busy(True, "새 버전을 받는 중… 0%")
        self.bar.pack(before=self.note, padx=18, pady=(2, 2))
        self.cancel_flag = False
        prog = {"done": 0, "total": res["size"]}

        def progress(done, total):
            prog["done"], prog["total"] = done, total     # read by tick() on the main thread

        def tick():
            if not self.busy:
                return
            t = max(1, prog["total"])
            pct = min(100, prog["done"] * 100 // t)
            self.bar.coords(self.bar_fill, 0, 0, 440 * pct // 100, 18)
            mb = prog["done"] / 1048576
            self.state.configure(text=f"새 버전을 받는 중… {pct}%  ({mb:.1f} / {t / 1048576:.1f} MB)")
            self.after(200, tick)
        self.after(200, tick)
        run_bg(self, lambda: updater.download(res, progress=progress, cancel=lambda: self.cancel_flag),
               self._downloaded, self._dl_failed)

    def _dl_failed(self, e):
        self.bar.pack_forget()
        self._failed(e)
        self.go_btn.configure(state="normal" if self.res else "disabled")

    def _downloaded(self, path):
        self.busy = False
        self.state.configure(text="다 받았어요! 백업하고 새 버전을 설치할게요…")
        self.update_idletasks()
        from .. import db
        try:
            db.make_backup(self.conn, "before_update", keep=10)
        except Exception:
            log.exception("backup before update failed")
            if not dialogs.yesno("백업을 만들지 못했어요. 그래도 업데이트할까요?", self):
                return
        try:
            updater.apply(path, self.mode)
        except Exception as e:          # noqa: BLE001
            self._failed(e if isinstance(e, updater.UpdateError) else
                         updater.UpdateError("새 버전을 설치하지 못했어요. 다시 해 주세요."))
            return
        log.info("update started: %s -> %s (%s)", updater.build_info().get("sha", "")[:7],
                 self.res.get("src"), self.mode)
        self.destroy()
        self.on_exit()

    def cancel(self):
        self.cancel_flag = True            # stops a download
        super().cancel()


def choose_branch(parent, names: list[str], current: str) -> str | None:
    """A list of branch names (there can be many)."""
    d = dialogs._Modal(parent, "브랜치 고르기")
    retro.label(d, "어느 브랜치의 프로그램으로 업데이트할까요?", font="bold", bg=retro.PANEL).pack(
        padx=16, pady=(12, 6))
    frame = tk.Frame(d, bg=retro.PANEL)
    frame.pack(padx=16, pady=4)
    lb = tk.Listbox(frame, width=40, height=min(10, max(3, len(names))), font=retro.F["button"],
                    activestyle="none", selectbackground=retro.NAVY, selectforeground=retro.WHITE,
                    exportselection=False)
    sb = tk.Scrollbar(frame, orient="vertical", command=lb.yview, width=24)
    lb.configure(yscrollcommand=sb.set)
    lb.pack(side="left")
    if len(names) > 10:
        sb.pack(side="left", fill="y")
    for n in names:
        lb.insert("end", n)
    if current in names:
        i = names.index(current)
        lb.selection_set(i)
        lb.see(i)

    def ok(_=None):
        sel = lb.curselection()
        d.result = names[sel[0]] if sel else None
        d.destroy()
    lb.bind("<Double-Button-1>", ok)
    lb.bind("<Return>", ok)
    row = tk.Frame(d, bg=retro.PANEL)
    row.pack(pady=(8, 12))
    retro.button(row, "고르기", ok, bg=retro.PRIMARY, width=8).pack(side="left", padx=4)
    retro.button(row, "취소", d.cancel, width=8).pack(side="left", padx=4)
    d.list = lb
    d.first_focus = lb
    return d.run()


def open_dialog(parent, conn, on_exit, found=None):
    return UpdateDialog(parent, conn, on_exit, found).run()


class AutoCheck:
    """On start (admin laptop): look for a new version in the background once.
    on_found(res) is called on the main thread; no internet -> nothing happens."""

    DELAY_MS = 8000

    def __init__(self, root, conn, on_found):
        self.root = root
        self.on_found = on_found
        self.started = False
        if updater.mode() == "dev" or not updater.auto_on(conn):
            return
        branch = updater.saved_branch(conn)
        self.started = True

        def job():
            return updater.check(branch or updater.default_branch())

        def done(res):
            if res.get("available") and res.get("state") == "newer":
                on_found(res)

        def failed(e):
            log.info("update auto check: %s", e)
        root.after(self.DELAY_MS, lambda: run_bg(root, job, done, failed))
