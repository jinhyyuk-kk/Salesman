"""Plugin windows (app/plugins.py does the checking):

  require(parent, id)  — before a plugin feature: True if it may be used,
                         else "이 기능은 플러그인이에요… 관리자에게 문의해 주세요."
                         with [코드 넣기].
  PluginDialog         — [설정] → [플러그인]: which plugins are unlocked, and the
                         box to type a code from the admin ([등록]).

Registering a code is the only time this uses the internet (background
thread via update_ui.run_bg; widgets only on the main thread)."""
from __future__ import annotations

import logging
import tkinter as tk

from .. import plugins
from . import dialogs, retro
from .update_ui import run_bg

log = logging.getLogger("salesslip")


def locked_text(pid: str) -> str:
    name = plugins.PLUGINS[pid][0]
    return (f"'{name}' 기능은 플러그인이에요.\n{plugins.ASK_ADMIN}\n\n"
            "관리자에게 받은 코드가 있으면 [코드 넣기]를 눌러 주세요.")


def require(parent, pid: str) -> bool:
    """True if plugin ``pid`` is unlocked (after typing a code here, too)."""
    if plugins.enabled(pid):
        return True
    got = dialogs.message("info", locked_text(pid), parent,
                          buttons=(("코드 넣기", "code"), ("닫기", None)), default="code")
    if got == "code":
        PluginDialog(parent, want=pid).run()
    return plugins.enabled(pid)


class PluginDialog(dialogs._Modal):
    """The plugin list + the code box."""

    def __init__(self, parent, want: str | None = None):
        super().__init__(parent, "플러그인")
        self.want = want
        retro.label(self, "기본 판매 기능은 누구나 쓸 수 있어요.\n"
                          "아래 기능은 플러그인이에요. 쓰고 싶으면 관리자에게 문의해 주세요.",
                    font="bold", bg=retro.PANEL, justify="left").pack(padx=16, pady=(14, 8), anchor="w")
        cols = tk.Frame(self, bg=retro.PANEL)          # list on the left, code + keys on the right
        cols.pack(fill="x", padx=16)
        left = tk.Frame(cols, bg=retro.PANEL)
        left.pack(side="left", fill="y", anchor="n")
        right = tk.Frame(cols, bg=retro.PANEL)
        right.pack(side="left", fill="y", anchor="n", padx=(14, 0))
        self.list = tk.Frame(left, bg=retro.PANEL)
        self.list.pack(fill="x")
        self.rows: dict[str, tk.Label] = {}
        for pid, (name, what) in plugins.PLUGINS.items():
            row = tk.Frame(self.list, bg=retro.WHITE, bd=1, relief="solid")
            row.pack(fill="x", pady=2)
            state = tk.Label(row, width=10, font=retro.F["bold"], bg=retro.WHITE)
            state.pack(side="right", padx=8)
            retro.label(row, ("[커스텀] " if pid in plugins.CUSTOM else "") + name, font="bold",
                        fg=retro.PRIMARY if pid in plugins.CUSTOM else retro.BLACK,
                        bg=retro.WHITE).pack(anchor="w", padx=8, pady=(4, 0))
            retro.label(row, what, font="small", fg=retro.GREY_TEXT, bg=retro.WHITE).pack(
                anchor="w", padx=8, pady=(0, 4))
            self.rows[pid] = state
        self.owner_lbl = retro.label(left, "", font="small", fg=retro.GREY_TEXT, bg=retro.PANEL,
                                     wraplength=380, justify="left")
        self.owner_lbl.pack(anchor="w", pady=(4, 0))

        retro.label(right, "관리자에게 받은 플러그인 코드", font="bold", bg=retro.PANEL).pack(
            anchor="w", pady=(0, 2))
        box = tk.Frame(right, bg=retro.PANEL)
        box.pack(fill="x")
        self.code = tk.StringVar()
        self.entry = retro.entry(box, width=18, var=self.code, font="num")
        self.entry.pack(side="left")
        self.add_btn = retro.button(box, "등록", self.register, width=6, bg=retro.PRIMARY)
        self.add_btn.pack(side="left", padx=6)
        self.entry.bind("<Return>", lambda e: self.register())
        retro.label(right, "예: ABCD-EFGH-JKLM  (등록할 때만 인터넷을 써요)", font="small",
                    fg=retro.GREY_TEXT, bg=retro.PANEL).pack(anchor="w", pady=(2, 0))
        from .touchpad import TouchPad
        self.pad = TouchPad(right, on_enter=self.register, page="abc", upper=True, enter_text="등록")
        self.pad.pack(pady=(6, 0))
        self.pad.attach(self.entry)
        self.msg = retro.label(right, "", font="normal", bg=retro.PANEL, justify="left", wraplength=400)
        self.msg.pack(anchor="w", pady=(6, 0))
        retro.button(self, "닫기", self.cancel, width=8).pack(pady=(8, 12))
        self.first_focus = self.entry
        self.busy = False
        self.refresh()

    def refresh(self):
        on = plugins.unlocked()
        for pid, lbl in self.rows.items():
            if pid in on:
                lbl.configure(text="✔ 쓸 수 있어요", fg=retro.GREEN)
            else:
                lbl.configure(text="잠김", fg=retro.GREY_TEXT)
        self.owner_lbl.configure(text="오너 데이터를 받은 기기라서 기본 플러그인이 모두 풀려 있어요.\n"
                                      "([커스텀] 기능은 따로 코드를 넣어야 해요)"
                                 if plugins.is_owner() else "")

    def say(self, text, error=False):
        self.msg.configure(text=text, fg=retro.ERROR_FG if error else retro.GREEN)

    def register(self):
        if self.busy:
            return
        code = plugins.clean_code(self.code.get())
        if not code:
            self.say("코드를 다시 확인해 주세요. (영어와 숫자 12자리, 예: ABCD-EFGH-JKLM)", True)
            self.entry.focus_set()
            return
        self.code.set(code)
        self.busy = True
        self.add_btn.configure(state="disabled")
        self.say("코드를 확인하는 중… (인터넷 사용)")

        def ok(ids):
            self.busy = False
            self.add_btn.configure(state="normal")
            self.refresh()
            self.code.set("")
            self.say(f"플러그인이 풀렸어요! ({plugins.names(ids)})")

        def failed(e):
            self.busy = False
            self.add_btn.configure(state="normal")
            if isinstance(e, plugins.PluginError):
                self.say(str(e), True)
            else:
                log.error("plugin code failed: %r", e)
                self.say(plugins.FAILED, True)
        run_bg(self, lambda: plugins.activate(code), ok, failed)
