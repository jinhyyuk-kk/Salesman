"""Path helpers.

- Bundled resources (logo, icon, fonts) live next to the code in development
  and inside ``sys._MEIPASS`` when running as a PyInstaller onefile exe.
- User data (database, backups, logs) lives in ``data/`` next to the exe when
  frozen (based on ``sys.executable``, never ``__file__``), or in the project
  folder during development. ``set_data_dir`` overrides it (tests, --data-dir).
"""
from __future__ import annotations

import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_data_dir_override: str | None = None


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> str:
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS  # type: ignore[attr-defined]
    return PROJECT_ROOT


def resource_path(*parts: str) -> str:
    return os.path.join(resource_dir(), *parts)


def app_dir() -> str:
    """Folder the program is in (next to SalesSlip.exe when frozen)."""
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return PROJECT_ROOT


def set_data_dir(path: str | None) -> None:
    global _data_dir_override
    _data_dir_override = os.path.abspath(path) if path else None


def data_dir(create: bool = True) -> str:
    if _data_dir_override:
        d = _data_dir_override
    elif is_frozen():
        d = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "data")
    else:
        d = os.path.join(PROJECT_ROOT, "data")
    if create:
        os.makedirs(d, exist_ok=True)
    return d


def db_path() -> str:
    return os.path.join(data_dir(), "sales.db")


def backup_dir() -> str:
    d = os.path.join(data_dir(), "backup")
    os.makedirs(d, exist_ok=True)
    return d


def error_log_path() -> str:
    return os.path.join(data_dir(), "error.log")


def relaunch_command(extra: list[str] | None = None) -> list[str]:
    """The command that starts this program again (same exe / script, same data folder)."""
    cmd = [sys.executable] if is_frozen() else [sys.executable, os.path.join(PROJECT_ROOT, "main.py")]
    if _data_dir_override:
        cmd += ["--data-dir", _data_dir_override]
    return cmd + list(extra or [])


def relaunch(extra: list[str] | None = None) -> bool:
    """Start a new copy of the program (it opens its own window). False if it could not start."""
    import subprocess
    try:
        subprocess.Popen(relaunch_command(extra), close_fds=True, cwd=app_dir())
        return True
    except OSError:
        return False

