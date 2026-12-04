"""The app's own window for choosing a file to open or a place to save
(instead of the Windows file window), in the retro look.

    ask_open(parent, title, exts, kind="엑셀 파일", initialdir=None, multiple=False)
    ask_save(parent, title, initialfile, ext, kind="엑셀 파일", initialdir=None)

Return a path ("" when canceled); ask_open(multiple=True) returns a tuple.
Folders are listed with os.scandir only (fast, no extra libraries). A folder
that can't be read shows a short Korean note instead of an error.
"""
from __future__ import annotations

import datetime as _dt
import os
import string
import sys
import tkinter as tk

from . import dialogs, retro

MAX_ROWS = 2000                 # never put more rows than this in the list at once (§13)
_last_dir: str | None = None    # remembered while the program is open


def _home(*parts):
    return os.path.join(os.path.expanduser("~"), *parts)


def places() -> list[tuple[str, str]]:
    """Quick buttons on the left: (label, folder) that exist on this PC."""
    from .. import paths
    out = []
    for label, path in (("바탕 화면", _home("Desktop")), ("문서", _home("Documents")),
                        ("다운로드", _home("Downloads")), ("사진", _home("Pictures")),
                        ("프로그램 폴더", paths.app_dir())):
        if path and os.path.isdir(path):
            out.append((label, path))
    if sys.platform == "win32":
        for letter in string.ascii_uppercase:
            d = f"{letter}:\\"
            if os.path.exists(d):
                out.append((f"{letter}: 드라이브", d))
    else:
        out.append(("맨 위 (/)", "/"))
    return out


def list_folder(folder: str, exts) -> tuple[list, list, str]:
    """(folders, files, note). folders/files: [(name, size, mtime)], sorted by name."""
    exts = tuple(e.lower() for e in exts)
    dirs, files = [], []
    try:
        with os.scandir(folder) as it:
            for e in it:
                if e.name.startswith((".", "$")):
                    continue
                try:
                    if e.is_dir():
                        dirs.append((e.name, 0, 0))
                    elif not exts or e.name.lower().endswith(exts):
                        st = e.stat()
                        files.append((e.name, st.st_size, st.st_mtime))
                except OSError:
                    continue
    except OSError:
        return [], [], "이 폴더는 열 수 없어요."
    key = lambda t: t[0].lower()
    dirs.sort(key=key)
    files.sort(key=key)
    note = ""
    if len(dirs) + len(files) > MAX_ROWS:
        note = f"너무 많아서 앞의 {MAX_ROWS}개만 보여요."
        dirs = dirs[:MAX_ROWS]
        files = files[:max(0, MAX_ROWS - len(dirs))]
    return dirs, files, note


def _size(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.1f}MB"
    return f"{max(1, n // 1024):,}KB"


class FilePicker(dialogs._Modal):
    def __init__(self, parent, title, mode, exts, kind, initialdir=None, initialfile="",
                 multiple=False):
        super().__init__(parent, title)
        self.mode = mode                      # "open" or "save"
        self.exts = tuple(exts)
        self.multiple = multiple and mode == "open"
        self.result = () if self.multiple else ""
        start = initialdir or _last_dir or _home("Desktop")
        if not os.path.isdir(start):
            start = _home() if os.path.isdir(_home()) else os.getcwd()
        self.folder = os.path.abspath(start)

        tk.Label(self, text=" " + title, bg=retro.NAVY, fg=retro.WHITE, font=retro.F["bold"],
                 anchor="w").pack(fill="x")
        top = tk.Frame(self, bg=retro.PANEL)
        top.pack(fill="x", padx=8, pady=(6, 2))
        retro.button(top, "▲ 위로", self.go_up, font="normal").pack(side="left")
        self.path_lbl = tk.Label(top, text="", bg=retro.WHITE, relief="flat", bd=2, anchor="w",
                                 font=retro.F["normal"], width=52)
        self.path_lbl.pack(side="left", fill="x", expand=True, padx=6)

        mid = tk.Frame(self, bg=retro.PANEL)
        mid.pack(fill="both", expand=True, padx=8, pady=2)
        side = tk.Frame(mid, bg=retro.PANEL)
        side.pack(side="left", fill="y", padx=(0, 6))
        for label, path in places():
            retro.button(side, label, lambda p=path: self.open_folder(p), font="normal", width=12,
                         anchor="w").pack(fill="x", pady=1)
        fr, self.tv = retro.tree(mid, ("name", "size", "date"), ("이름", "크기", "바뀐 날짜"),
                                 (300, 70, 120), ("w", "e", "center"), height=14)
        fr.pack(side="left", fill="both", expand=True)
        self.tv.configure(selectmode="extended" if self.multiple else "browse")
        self.tv.tag_configure("dir", foreground=retro.NAVY)
        self.tv.bind("<Double-1>", self._double)
        self.tv.bind("<Return>", self._double)
        self.tv.bind("<<TreeviewSelect>>", self._selected)

        bottom = tk.Frame(self, bg=retro.PANEL)
        bottom.pack(fill="x", padx=8, pady=(4, 2))
        retro.label(bottom, "파일 이름", font="bold").pack(side="left")
        self.name = tk.StringVar(value=initialfile)
        self.name_entry = retro.entry(bottom, width=40, var=self.name)
        self.name_entry.pack(side="left", fill="x", expand=True, padx=6)
        what = " · ".join("*" + e for e in self.exts) if self.exts else "모든 파일"
        retro.label(bottom, f"{kind} ({what})", font="small", fg=retro.GREY_TEXT).pack(side="left")
        self.note = retro.label(self, "", font="small", fg=retro.ERROR_FG)
        self.note.pack(anchor="w", padx=10)
        row = tk.Frame(self, bg=retro.PANEL)
        row.pack(pady=(2, 10))
        retro.button(row, "저장" if mode == "save" else "열기", self.ok, width=10, bg=retro.PRIMARY,
                     font="button").pack(side="left", padx=6)
        retro.button(row, "취소", self.cancel, width=10, font="button").pack(side="left", padx=6)
        self.name_entry.bind("<Return>", lambda e: self.ok())
        self.open_folder(self.folder)
        if mode == "save":
            self.first_focus = self.name_entry
            base = os.path.splitext(initialfile)[0]
            self.name_entry.selection_range(0, len(base))
        else:
            self.first_focus = self.tv

    def cancel(self):
        self.result = () if self.multiple else ""
        self.destroy()

    # ------------------------------------------------------------- folders
    def open_folder(self, folder):
        dirs, files, note = list_folder(folder, self.exts)
        if note == "이 폴더는 열 수 없어요.":
            self.note.configure(text=note)
            return
        self.folder = os.path.abspath(folder)
        self.path_lbl.configure(text=self.folder)
        self.note.configure(text=note)
        self.tv.delete(*self.tv.get_children())
        rows = []
        for name, _, _ in dirs:
            rows.append((("[폴더] " + name, "", ""), ("dir",), "d:" + name))
        for name, size, mtime in files:
            date = _dt.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
            rows.append(((name, _size(size), date), ("file",), "f:" + name))
        for i, (values, tags, iid) in enumerate(rows):
            self.tv.insert("", "end", iid=iid, values=values, tags=tags + (retro.stripe(i),))
        if not rows:
            self.note.configure(text="여기에는 고를 수 있는 파일이 없어요.")

    def go_up(self):
        parent = os.path.dirname(self.folder.rstrip("\\/")) or self.folder
        if sys.platform == "win32" and len(parent) == 2 and parent.endswith(":"):
            parent += "\\"
        if parent != self.folder:
            self.open_folder(parent)

    def _double(self, event=None):
        sel = self.tv.selection()
        if not sel:
            return
        iid = sel[0]
        if iid.startswith("d:"):
            self.open_folder(os.path.join(self.folder, iid[2:]))
        else:
            self.ok()

    def _selected(self, event=None):
        files = [i[2:] for i in self.tv.selection() if i.startswith("f:")]
        if files:
            self.name.set(files[0] if len(files) == 1 else f"사진 {len(files)}개")

    # ------------------------------------------------------------------ ok
    def ok(self):
        global _last_dir
        if self.multiple:
            files = [os.path.join(self.folder, i[2:]) for i in self.tv.selection() if i.startswith("f:")]
            typed = self.name.get().strip()
            if not files and typed and os.path.isfile(os.path.join(self.folder, typed)):
                files = [os.path.join(self.folder, typed)]
            if not files:
                self.note.configure(text="파일을 골라 주세요. (Ctrl을 누르고 여러 개 고를 수 있어요)")
                return
            _last_dir = self.folder
            self.result = tuple(files)
            self.destroy()
            return
        name = self.name.get().strip()
        if not name:
            self.note.configure(text="파일 이름을 넣어 주세요.")
            return
        if any(ch in name for ch in '\\/:*?"<>|'):
            self.note.configure(text='파일 이름에는 \\ / : * ? " < > | 를 쓸 수 없어요.')
            return
        path = os.path.join(self.folder, name)
        if self.mode == "save":
            ext = self.exts[0] if self.exts else ""
            if ext and not path.lower().endswith(ext.lower()):
                path += ext
            if os.path.exists(path) and not dialogs.yesno(
                    f"'{os.path.basename(path)}' 파일이 이미 있어요.\n새로 저장한 것으로 바꿀까요?", self):
                return
        elif not os.path.isfile(path):
            self.note.configure(text="그 파일을 찾을 수 없어요. 목록에서 골라 주세요.")
            return
        _last_dir = self.folder
        self.result = path
        self.destroy()


def ask_open(parent, title, exts, kind="파일", initialdir=None, multiple=False):
    return FilePicker(parent, title, "open", exts, kind, initialdir, multiple=multiple).run()


def ask_save(parent, title, initialfile, ext, kind="파일", initialdir=None):
    return FilePicker(parent, title, "save", (ext,), kind, initialdir, initialfile=initialfile).run()
