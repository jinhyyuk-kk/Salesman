"""포스기 모드 (POS mode): when it is on, starting the program closes every
other program of this Windows user — the taskbar/desktop (explorer.exe) and
programs running in the background too — so only the sales program is left.

What is closed and what is never closed (Windows only; a no-op elsewhere):
  * Only processes in OUR log-in session (ProcessIdToSessionId). Windows
    services (session 0) and other users are never touched.
  * Nothing inside the Windows folder is closed, except explorer.exe. Those are
    parts of Windows itself (log-in, screen, Korean typing (ctfmon /
    TextInputHost), sound…); closing them could break typing or the PC.
  * A few helpers outside it are kept too (touch keyboard, on-screen keyboard,
    screen reader, Task Manager — the emergency way out: Ctrl+Alt+Del).
  * Our own program (the same exe file) is kept.
  * Programs started "as administrator" cannot be closed by a normal program;
    they are skipped (see ``last_report``).
  Order: first every window gets WM_CLOSE (like pressing its X), then after a
  short wait whatever still runs is ended (TerminateProcess). Unsaved work in
  those programs is lost — the settings screen warns before turning it on.

While POS mode is on, a background thread ends explorer.exe again if Windows
restarts it, and closes programs that start later (updaters, chat apps…).
When the program closes normally — or the admin presses [바탕화면 다시 켜기] —
explorer.exe is started again. If the program crashes, a tiny guard copy
(``SalesSlip.exe --shell-guard PID``) that waits for it starts explorer.exe so
the PC never stays without a taskbar. Nothing is changed permanently: after a
restart Windows starts normally.

The on/off switch is kept in data/kiosk.json (known before the database opens;
connected laptops get it from the admin laptop).
No tkinter here.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time

from . import paths

log = logging.getLogger("salesslip")

SHELL = "explorer.exe"
KEEP_NAMES = {
    "ctfmon.exe", "textinputhost.exe", "tabtip.exe", "osk.exe", "narrator.exe", "magnify.exe",
    "taskmgr.exe", "sihost.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "fontdrvhost.exe",
    "securityhealthsystray.exe", "lsass.exe", "smss.exe", "wininit.exe", "services.exe",
}
GRACE_SECS = 3.0           # after WM_CLOSE, wait this long before ending what is left
SHELL_CHECK_SECS = 3.0     # how often explorer.exe is checked while POS mode is on
SWEEP_AT = (20.0, 60.0)    # extra sweeps after the start (programs that start late)
SWEEP_EVERY = 60.0         # then once a minute
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

last_report: dict = {"closed": [], "skipped": []}


# ------------------------------------------------------------------ switch
def _path() -> str:
    return os.path.join(paths.data_dir(), "kiosk.json")


def is_on() -> bool:
    try:
        with open(os.path.join(paths.data_dir(create=False), "kiosk.json"), encoding="utf-8") as f:
            return bool(json.load(f).get("on"))
    except (OSError, ValueError, AttributeError):
        return False


def set_on(on: bool) -> None:
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"on": bool(on)}, f)
    os.replace(tmp, _path())


# ------------------------------------------------------- which to close
def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)) if p else ""


def own_paths() -> set[str]:
    """Files that are 'this program' (never closed): the exe, or python in development."""
    return {_norm(sys.executable)}


def windows_dir() -> str:
    return _norm(os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows")


def should_close(name: str, path: str, *, pid: int, my_pid: int, keep_paths: set[str],
                 windir: str, shell: bool = True) -> bool:
    """Pure rule (tested on every system): close this process?"""
    n = (name or "").lower()
    if pid in (0, 4, my_pid) or n in KEEP_NAMES:
        return False
    p = _norm(path)
    if not p:                     # cannot see where it is from: leave it alone
        return False
    if p in keep_paths:
        return False
    if p.startswith(windir.rstrip("\\/") + os.sep) or p == windir:
        return shell and n == SHELL and os.path.dirname(p) == windir    # only the real explorer.exe
    return True


# ------------------------------------------------------ Windows process list
def _win_processes() -> list[tuple[int, int, str, str]]:
    """[(pid, parent pid, exe name, full path)] of processes in our session (Windows)."""
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                               ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    TH32CS_SNAPPROCESS, PROCESS_QUERY_LIMITED_INFORMATION = 0x2, 0x1000
    INVALID = wintypes.HANDLE(-1).value

    mine = wintypes.DWORD()
    if not k32.ProcessIdToSessionId(os.getpid(), ctypes.byref(mine)):
        return []
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID:
        return []
    out = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            pid = int(e.th32ProcessID)
            sid = wintypes.DWORD()
            if pid > 4 and k32.ProcessIdToSessionId(pid, ctypes.byref(sid)) and sid.value == mine.value:
                path = ""
                h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if h:
                    try:
                        buf = ctypes.create_unicode_buffer(1024)
                        size = wintypes.DWORD(1024)
                        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                            path = buf.value
                    finally:
                        k32.CloseHandle(h)
                out.append((pid, int(e.th32ParentProcessID), e.szExeFile, path))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def _terminate(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    PROCESS_TERMINATE = 0x0001
    h = k32.OpenProcess(PROCESS_TERMINATE, False, int(pid))
    if not h:
        return False                     # e.g. started as administrator
    try:
        return bool(k32.TerminateProcess(h, 0))
    finally:
        k32.CloseHandle(h)


def _close_windows_of(pids: set[int]) -> int:
    """WM_CLOSE to the visible top-level windows of these processes."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    WM_CLOSE = 0x0010
    hits = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            hits.append(hwnd)
        return True
    user32.EnumWindows(each, 0)
    for hwnd in hits:
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    return len(hits)


def targets(procs=None, only_pids: set[int] | None = None, shell: bool = True) -> list[tuple[int, str]]:
    """[(pid, name)] that POS mode would close now. ``only_pids`` limits it (tests)."""
    if procs is None:
        if sys.platform != "win32":
            return []
        procs = _win_processes()
    keep, windir, me = own_paths(), windows_dir(), os.getpid()
    out = []
    for pid, _ppid, name, path in procs:
        if only_pids is not None and pid not in only_pids:
            continue
        if should_close(name, path, pid=pid, my_pid=me, keep_paths=keep, windir=windir, shell=shell):
            out.append((pid, name))
    return out


def sweep(only_pids: set[int] | None = None, grace: float = GRACE_SECS, shell: bool = True) -> dict:
    """Close the other programs now (Windows). Returns {"closed": names, "skipped": names}."""
    report = {"closed": [], "skipped": []}
    if sys.platform != "win32":
        return report
    first = targets(only_pids=only_pids, shell=shell)
    if not first:
        return report
    apps = {pid for pid, name in first if name.lower() != SHELL}
    if apps and grace > 0:
        try:
            if _close_windows_of(apps):
                deadline = time.monotonic() + grace
                while time.monotonic() < deadline:
                    alive = {p for p, _ in targets(only_pids=only_pids, shell=shell)}
                    if not (alive & apps):
                        break
                    time.sleep(0.25)
        except Exception:
            log.exception("kiosk: WM_CLOSE failed")
    for pid, name in targets(only_pids=only_pids, shell=shell):
        (report["closed"] if _terminate(pid) else report["skipped"]).append(name)
    gone = {n for _, n in first} - set(report["closed"]) - set(report["skipped"])
    report["closed"] += sorted(gone)          # closed by WM_CLOSE
    if report["closed"] or report["skipped"]:
        log.info("kiosk: closed %d, skipped %d (%s)", len(report["closed"]), len(report["skipped"]),
                 ", ".join(sorted(set(report["skipped"])))[:300])
    last_report.update(report)
    return report


def shell_running() -> bool:
    if sys.platform != "win32":
        return True
    windir = windows_dir()
    return any(n.lower() == SHELL and os.path.dirname(_norm(p)) == windir for _, _, n, p in _win_processes())


def start_shell() -> bool:
    """Start explorer.exe again (taskbar + desktop) if it is not running."""
    if sys.platform != "win32" or shell_running():
        return False
    try:
        subprocess.Popen([os.path.join(windows_dir(), SHELL)], close_fds=True,
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
        log.info("kiosk: explorer.exe started again")
        return True
    except OSError:
        log.exception("kiosk: explorer.exe could not start")
        return False


# ------------------------------------------------------------- running it
class Kiosk:
    """POS mode for one run of the program (background thread; never touches Tk)."""

    def __init__(self):
        self.active = False
        self._stop = threading.Event()
        self._thread = None
        self._guard = None

    def start(self) -> bool:
        if self.active or sys.platform != "win32":
            return False
        self.active = True
        self._stop.clear()
        self._guard = spawn_guard()
        self._thread = threading.Thread(target=self._run, name="kiosk", daemon=True)
        self._thread.start()
        return True

    def _run(self):
        t0 = time.monotonic()
        try:
            sweep()
        except Exception:
            log.exception("kiosk: first sweep failed")
        extra = list(SWEEP_AT)
        last = time.monotonic()
        while not self._stop.wait(SHELL_CHECK_SECS):
            try:
                now = time.monotonic()
                due = (extra and now - t0 >= extra[0]) or now - last >= SWEEP_EVERY
                if due:
                    if extra and now - t0 >= extra[0]:
                        extra.pop(0)
                    last = now
                    sweep()
                elif shell_running():
                    sweep(grace=0)          # Windows restarted the taskbar: end it again
            except Exception:
                log.exception("kiosk: check failed")

    def stop(self, restore_shell: bool = True) -> None:
        """Leave POS mode (program closing, or [바탕화면 다시 켜기])."""
        if not self.active:
            return
        self.active = False
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        if restore_shell:
            start_shell()
        g, self._guard = self._guard, None
        if g is not None:
            try:
                g.kill()                    # not needed any more (the taskbar is back)
            except OSError:
                pass


def spawn_guard():
    """Start a small copy of this program that brings the taskbar back if we crash."""
    if sys.platform != "win32":
        return None
    try:
        return subprocess.Popen(paths.relaunch_command(["--shell-guard", str(os.getpid())]),
                                close_fds=True, creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP)
    except OSError:
        log.exception("kiosk: guard could not start")
        return None


def run_guard(pid: int) -> int:
    """``--shell-guard PID``: wait until that process ends, then start explorer.exe if missing."""
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    SYNCHRONIZE, INFINITE = 0x00100000, 0xFFFFFFFF
    h = k32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if h:
        k32.WaitForSingleObject(h, INFINITE)
        k32.CloseHandle(h)
    time.sleep(1.0)
    start_shell()
    return 0


current = Kiosk()       # the one used by this run of the program
