"""Festival-day start: on the chosen days, when the PC is turned on, close the
other programs and run only SalesSlip.exe (full screen).

How it works (Windows only; on other systems everything here is a no-op):
  * The schedule (days + cashier/customer) is kept in data/schedule.json.
  * While a schedule is on, ``SalesSlip.exe --autostart`` is put in the
    current user's start-up list (HKCU ...\\CurrentVersion\\Run). No admin
    rights needed, nothing is installed.
  * At log-in Windows runs it. On a day that is not in the list it quits at
    once without a window. On a festival day the app shows a 10-second notice
    (can be canceled), then asks the other windows to close (WM_CLOSE, the
    same as pressing their X — programs may still ask to save; nothing is
    killed) and opens full screen.

No tkinter here (the window part is app/ui/autostart_ui.py).
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import re
import sys

from . import paths

log = logging.getLogger("salesslip")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "SalesSlipFestival"
DEVICE_RUN_NAME = "SalesSlipDevice"     # a connected laptop opens by itself and waits for the admin
MODES = ("cashier", "customer")
# window classes of Windows itself (taskbar, desktop, start menu…) — never closed
SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "Button",
                 "Windows.UI.Core.CoreWindow", "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland",
                 "XamlExplorerHostIslandWindow", "ForegroundStaging", "MultitaskingViewFrame",
                 "TaskManagerWindow"}


# ------------------------------------------------------------------ schedule
def _path() -> str:
    return os.path.join(paths.data_dir(), "schedule.json")


def default() -> dict:
    return {"on": False, "days": [], "mode": "cashier"}


def load() -> dict:
    d = default()
    try:
        with open(_path(), encoding="utf-8") as f:
            got = json.load(f)
        if isinstance(got, dict):
            d["on"] = bool(got.get("on", False))
            d["days"] = [x for x in got.get("days", []) if isinstance(x, str) and _valid(x)]
            d["mode"] = got.get("mode") if got.get("mode") in MODES else "cashier"
    except (OSError, ValueError):
        pass
    return d


def save(sched: dict) -> None:
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"on": bool(sched.get("on")), "days": sorted(set(sched.get("days", []))),
                   "mode": sched.get("mode") if sched.get("mode") in MODES else "cashier"},
                  f, ensure_ascii=False)
    os.replace(tmp, _path())


def _valid(day: str) -> bool:
    try:
        _dt.date.fromisoformat(day)
        return True
    except ValueError:
        return False


def parse_days(text: str, today: _dt.date | None = None) -> tuple[list[str], list[str]]:
    """'2026-12-20, 12/21 12.22' -> (['2026-12-20', '2026-12-21', '2026-12-22'], problems).
    Month-day without a year means this year."""
    today = today or _dt.date.today()
    days, bad = [], []
    for part in re.split(r"[,\s]+", text.strip()):
        if not part:
            continue
        nums = re.findall(r"\d+", part)
        try:
            if len(nums) == 3:
                y, m, d = (int(n) for n in nums)
                if y < 100:
                    y += 2000
            elif len(nums) == 2:
                y, (m, d) = today.year, (int(n) for n in nums)
            elif len(nums) == 1 and len(nums[0]) == 8:
                y, m, d = int(nums[0][:4]), int(nums[0][4:6]), int(nums[0][6:])
            else:
                raise ValueError
            days.append(_dt.date(y, m, d).isoformat())
        except ValueError:
            bad.append(part)
    return sorted(set(days)), bad


def is_festival_day(sched: dict, today: _dt.date | None = None) -> bool:
    today = today or _dt.date.today()
    return bool(sched.get("on")) and today.isoformat() in sched.get("days", [])


def upcoming(sched: dict, today: _dt.date | None = None) -> list[str]:
    today = (today or _dt.date.today()).isoformat()
    return [d for d in sorted(sched.get("days", [])) if d >= today]


# ------------------------------------------------------------- start-up list
def command_line(flag: str = "--autostart") -> str:
    """What Windows runs at log-in."""
    if paths.is_frozen():
        cmd = f'"{os.path.abspath(sys.executable)}" {flag}'
    else:
        exe = sys.executable
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        cmd = f'"{w if os.path.exists(w) else exe}" "{os.path.join(paths.PROJECT_ROOT, "main.py")}" {flag}'
    if paths._data_dir_override:
        cmd += f' --data-dir "{paths._data_dir_override}"'
    return cmd


def register_device(on: bool) -> bool:
    """Connected laptop with a role: Windows opens the program at log-in (``--device``)."""
    return register(on, name=DEVICE_RUN_NAME, command=command_line("--device"))


def register(on: bool, name: str = RUN_NAME, command: str | None = None) -> bool:
    """Add / remove the start-up entry. True when the start-up list now matches ``on``."""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, command or command_line())
            else:
                try:
                    winreg.DeleteValue(k, name)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        log.exception("start-up entry not changed")
        return False


def registered_command(name: str = RUN_NAME) -> str | None:
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def apply(sched: dict) -> bool:
    """Save the schedule and make the start-up list match it."""
    save(sched)
    return register(bool(sched.get("on")) and bool(upcoming(sched)))


# ------------------------------------------------------ close other windows
def other_windows() -> list[tuple[int, str, str]]:
    """Visible top-level windows of other programs: [(hwnd, title, class)]."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        dwm = None
    GW_OWNER, GWL_EXSTYLE, WS_EX_TOOLWINDOW, DWMWA_CLOAKED = 4, -20, 0x80, 14
    user32.GetWindowLongW.restype = ctypes.c_long
    me = os.getpid()
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
                return True
            if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == me:
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            if cls.value in SHELL_CLASSES:
                return True
            if dwm is not None:
                cloaked = wintypes.DWORD()
                if dwm.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked),
                                             ctypes.sizeof(cloaked)) == 0 and cloaked.value:
                    return True       # hidden store-app windows
            out.append((int(hwnd), buf.value, cls.value))
        except Exception:
            pass
        return True

    user32.EnumWindows(each, 0)
    return out


def close_other_windows() -> list[str]:
    """Ask every other program's window to close (like pressing its X).
    Returns the window titles that were asked."""
    if sys.platform != "win32":
        return []
    import ctypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    WM_CLOSE = 0x0010
    titles = []
    for hwnd, title, cls in other_windows():
        if user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
            titles.append(title)
    if titles:
        log.info("festival day: asked %d windows to close", len(titles))
    return titles
