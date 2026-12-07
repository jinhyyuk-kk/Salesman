"""Plugin windows (app/plugins.py keeps the list):

  require(parent, id)  — before a plugin feature: True if it may be used,
                         else "이 기능은 플러그인이에요…" with [다운로드].
  download(parent, id) — the warning (plugins.WARNING) → install on this PC.
  PluginDialog         — [설정] → [플러그인]: every plugin with [다운로드] /
                         [지우기] and the warning box.

Downloading needs no internet and no code: it is saved in data/plugins.json
and works at once."""
from __future__ import annotations

import logging
import tkinter as tk

from .. import plugins
from . import dialogs, retro

log = logging.getLogger("salesslip")


def locked_text(pid: str) -> str:
    name = plugins.PLUGINS[pid][0]
    return (f"'{name}' 기능은 플러그인이에요.\n"
            "[다운로드]를 누르면 이 컴퓨터에 바로 깔려서 쓸 수 있어요.")


def warning_text(pid: str) -> str:
    name = plugins.PLUGINS[pid][0]
    return (f"'{name}' 플러그인을 다운로드할까요?\n\n"
            f"[주의]\n{plugins.WARNING}\n\n"
            "[다운로드]를 누르면 위 내용에 동의한 거예요.")


def download(parent, pid: str) -> bool:
    """Show the warning; on [다운로드] install the plugin. True if it is installed now."""
    if plugins.enabled(pid):
        return True
    got = dialogs.message("warn", warning_text(pid), parent,
                          buttons=(("다운로드", "ok"), ("취소", None)), default=None)
    if got != "ok":
        return False
    try:
        plugins.install(pid)
    except OSError:
        log.exception("plugin download failed")
        dialogs.error("플러그인을 저장하지 못했어요.\n프로그램 폴더에 쓸 수 있는지 확인해 주세요.", parent)
        return False
    return plugins.enabled(pid)


def require(parent, pid: str) -> bool:
    """True if plugin ``pid`` may be used (after downloading it here, too)."""
    if plugins.enabled(pid):
        return True
    got = dialogs.message("info", locked_text(pid), parent,
                          buttons=(("다운로드", "dl"), ("닫기", None)), default="dl")
    if got == "dl":
        download(parent, pid)
    return plugins.enabled(pid)


class PluginDialog(dialogs._Modal):
    """Every plugin with its own [다운로드] / [지우기] button, and the warning box."""

    def __init__(self, parent, want: str | None = None, on_change=None):
        super().__init__(parent, "플러그인")
        self.want = want
        self.on_change = on_change          # called after a download / removal
        self.changed: set[str] = set()
        retro.label(self, "기본 판매 기능은 누구나 쓸 수 있어요.\n"
                          "아래 기능은 [다운로드]를 누르면 이 컴퓨터에 바로 깔려요. (인터넷 필요 없음)",
                    font="bold", bg=retro.PANEL, justify="left").pack(padx=16, pady=(14, 6), anchor="w")
        warn = tk.Frame(self, bg=retro.DANGER_BG, bd=1, relief="solid")
        warn.pack(fill="x", padx=16, pady=(0, 8))
        retro.label(warn, "[주의]", font="bold", fg=retro.ERROR_FG, bg=warn.cget("bg")).pack(
            anchor="w", padx=10, pady=(6, 0))
        self.warn_lbl = retro.label(warn, plugins.WARNING, font="bold", fg=retro.ERROR_FG,
                                    bg=warn.cget("bg"), justify="left")
        self.warn_lbl.pack(anchor="w", padx=10, pady=(0, 6))
        self.list = tk.Frame(self, bg=retro.PANEL)
        self.list.pack(fill="x", padx=16)
        self.rows: dict[str, tk.Label] = {}
        self.buttons: dict[str, tk.Button] = {}
        for pid, (name, what) in plugins.PLUGINS.items():
            row = tk.Frame(self.list, bg=retro.WHITE, bd=1, relief="solid")
            row.pack(fill="x", pady=2)
            btn = retro.button(row, "다운로드", lambda p=pid: self.toggle(p), width=8, font="bold")
            btn.pack(side="right", padx=(4, 8), pady=4)
            state = tk.Label(row, width=9, font=retro.F["bold"], bg=retro.WHITE)
            state.pack(side="right")
            retro.label(row, ("[커스텀] " if pid in plugins.CUSTOM else "") + name, font="bold",
                        fg=retro.PRIMARY if pid in plugins.CUSTOM else retro.BLACK,
                        bg=retro.WHITE).pack(anchor="w", padx=8, pady=(4, 0))
            retro.label(row, what, font="small", fg=retro.GREY_TEXT, bg=retro.WHITE, justify="left",
                        wraplength=420).pack(anchor="w", padx=8, pady=(0, 4))
            self.rows[pid] = state
            self.buttons[pid] = btn
        retro.label(self, "기본 플러그인 (다운로드 없이 항상 켜져 있어요)", font="bold",
                    bg=retro.PANEL).pack(anchor="w", padx=16, pady=(8, 0))
        basic = tk.Frame(self, bg=retro.PANEL)
        basic.pack(fill="x", padx=16)
        for pid, (name, what) in plugins.BASIC.items():
            row = tk.Frame(basic, bg=retro.WHITE, bd=1, relief="solid")
            row.pack(fill="x", pady=2)
            tk.Label(row, text="✔ 기본", width=9, font=retro.F["bold"], fg=retro.GREEN,
                     bg=retro.WHITE).pack(side="right", padx=(4, 8))
            retro.label(row, "[기본] " + name, font="bold", bg=retro.WHITE).pack(anchor="w", padx=8, pady=(4, 0))
            retro.label(row, what, font="small", fg=retro.GREY_TEXT, bg=retro.WHITE, justify="left",
                        wraplength=420).pack(anchor="w", padx=8, pady=(0, 4))
        self.msg = retro.label(self, "", font="normal", bg=retro.PANEL, justify="left", wraplength=560)
        self.msg.pack(anchor="w", padx=16, pady=(6, 0))
        retro.button(self, "닫기", self.cancel, width=8).pack(pady=(8, 12))
        self.refresh()

    def refresh(self):
        on = plugins.unlocked()
        mine = plugins.installed()
        for pid, lbl in self.rows.items():
            btn = self.buttons[pid]
            if pid in mine:
                lbl.configure(text="✔ 깔려 있어요", fg=retro.GREEN)
                btn.configure(text="지우기", bg=retro.DANGER_BG, state="normal")
            elif pid in on:                        # unlocked some other way (owner data, code)
                lbl.configure(text="✔ 쓸 수 있어요", fg=retro.GREEN)
                btn.configure(text="다운로드", bg=retro.PANEL, state="disabled")
            else:
                lbl.configure(text="안 깔림", fg=retro.GREY_TEXT)
                btn.configure(text="다운로드", bg=retro.PRIMARY, state="normal")

    def say(self, text, error=False):
        self.msg.configure(text=text, fg=retro.ERROR_FG if error else retro.GREEN)

    def toggle(self, pid: str):
        name = plugins.PLUGINS[pid][0]
        if pid in plugins.installed():
            if not dialogs.yesno(f"'{name}' 플러그인을 지울까요?\n"
                                 "(지금까지 저장된 기록은 그대로 남아요. 다시 다운로드하면 또 쓸 수 있어요)", self):
                return
            try:
                plugins.uninstall(pid)
            except OSError:
                log.exception("plugin remove failed")
                self.say("지우지 못했어요. 프로그램 폴더에 쓸 수 있는지 확인해 주세요.", True)
                return
            self.say(f"'{name}' 플러그인을 지웠어요.")
        else:
            if not download(self, pid):
                return
            self.say(f"'{name}' 플러그인을 다운로드했어요! 바로 쓸 수 있어요.")
        self.changed.add(pid)
        self.refresh()
        if self.on_change:
            self.on_change(pid)
