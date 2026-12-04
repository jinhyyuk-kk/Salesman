"""Keep the laptop awake and fast while the program runs (Windows only; a no-op elsewhere).

1. No sleep, no dark screen: ``SetThreadExecutionState(ES_CONTINUOUS |
   ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)`` on the main thread. Windows drops
   it by itself when the program ends.
2. High performance: the power plan is switched with Windows' own ``powercfg``
   tool to "고성능" (alias SCHEME_MIN = 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c).
   Some new laptops (Modern Standby) have no such plan; then a copy is made
   with ``powercfg -duplicatescheme`` and used. If Windows still refuses, the
   program keeps going (only ``status()`` says so). The plan is checked again
   every minute (``keep``) so it stays on, and the old plan is put back when the
   program closes normally (``restore``).

powercfg runs without a console window (CREATE_NO_WINDOW) and never from the
Tk thread when it could be slow (callers use a worker thread).
No tkinter here.
"""
from __future__ import annotations

import logging
import re
import subprocess
import sys
import threading

log = logging.getLogger("salesslip")

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002
HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
CREATE_NO_WINDOW = 0x08000000
_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

_lock = threading.Lock()
_state = {"awake": False, "old": None, "plan": None, "ok": None}


def _is_win() -> bool:
    return sys.platform == "win32"


def keep_awake(on: bool = True) -> bool:
    """Stop (on=True) or allow again (on=False) sleep and screen-off. Call from the main thread."""
    if not _is_win():
        return False
    try:
        import ctypes
        f = ctypes.windll.kernel32.SetThreadExecutionState
        f.argtypes = [ctypes.c_uint32]
        f.restype = ctypes.c_uint32
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED if on else 0)
        ok = f(flags) != 0              # returns the previous state, 0 = failed
    except Exception:
        log.exception("SetThreadExecutionState failed")
        ok = False
    _state["awake"] = bool(on and ok)
    return ok


def _powercfg(*args, run=None) -> tuple[int, str]:
    run = run or subprocess.run
    try:
        p = run(["powercfg", *args], capture_output=True, timeout=15,
                creationflags=CREATE_NO_WINDOW if _is_win() else 0)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("powercfg %s: %s", " ".join(args), e)
        return 1, ""
    out = p.stdout
    if isinstance(out, bytes):
        out = out.decode("mbcs" if _is_win() else "utf-8", errors="replace")
    return p.returncode, out or ""


def active_plan(run=None) -> str | None:
    """GUID of the power plan in use (from ``powercfg /getactivescheme``)."""
    code, out = _powercfg("/getactivescheme", run=run)
    m = _GUID.search(out) if code == 0 else None
    return m.group(0).lower() if m else None


def _plans(run=None) -> list[str]:
    code, out = _powercfg("/list", run=run)
    return [g.lower() for g in _GUID.findall(out)] if code == 0 else []


def high_performance(run=None) -> bool:
    """Switch to the high-performance plan (made if missing). True when it is active now.
    Safe to call again and again (from a worker thread)."""
    if not _is_win() and run is None:
        return False
    with _lock:
        cur = active_plan(run)
        if cur is None:
            _state["ok"] = False
            return False
        if _state["old"] is None and cur != (_state["plan"] or HIGH_PERF):
            _state["old"] = cur          # put back at the end
        want = _state["plan"] or HIGH_PERF
        if cur == want:
            _state["ok"] = True
            return True
        _powercfg("/setactive", want, run=run)
        if active_plan(run) != want and _state["plan"] is None:
            # no high-performance plan on this laptop: make a copy and use it
            code, out = _powercfg("-duplicatescheme", HIGH_PERF, run=run)
            m = _GUID.findall(out) if code == 0 else []
            new = next((g.lower() for g in m if g.lower() != HIGH_PERF), None)
            if new:
                _state["plan"] = want = new
                _powercfg("/setactive", new, run=run)
        ok = active_plan(run) == want
        _state["ok"] = ok
        if not ok:
            log.warning("high performance power plan could not be turned on")
        return ok


def restore(run=None) -> None:
    """Put the power plan back to what it was before the program started."""
    with _lock:
        old = _state["old"]
        _state["old"] = None
    if old and (_is_win() or run is not None):
        _powercfg("/setactive", old, run=run)


def status() -> str:
    """One short Korean line for the settings screen."""
    if not _is_win():
        return "절전 막기: Windows 에서만 동작해요."
    awake = "켜짐" if _state["awake"] else "안 됨"
    perf = {True: "고성능", False: "고성능 못 켬 (이 노트북은 지원 안 함)", None: "확인 중"}[_state["ok"]]
    return f"절전 막기: {awake} · 전원: {perf}"


_stop = threading.Event()
_thread: threading.Thread | None = None
CHECK_EVERY = 60.0


def start(run=None) -> None:
    """Main thread, once at start-up: no sleep now, high performance from a
    background thread (checked again every minute so it stays on)."""
    global _thread
    keep_awake(True)
    if _thread is not None or (not _is_win() and run is None):
        return
    _stop.clear()

    def loop():
        while True:
            try:
                high_performance(run)
            except Exception:
                log.exception("power plan check failed")
            if _stop.wait(CHECK_EVERY):
                return
    _thread = threading.Thread(target=loop, name="power", daemon=True)
    _thread.start()


def stop(run=None) -> None:
    """At the end (main thread): stop checking, allow sleep again, old plan back."""
    global _thread
    _stop.set()
    if _thread is not None:
        _thread.join(timeout=3)
        _thread = None
    if _state["awake"]:
        keep_awake(False)
    restore(run)
