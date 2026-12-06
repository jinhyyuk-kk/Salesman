"""POS mode (포스기 모드): which processes are closed, the on/off switch, and on
Windows a real program being closed (only a test program — never the runner's)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

import pytest

from app import kiosk


def _rule(name, path, pid=100, my=1, keep=(), windir=None):
    windir = windir or os.path.join(os.sep, "win")
    return kiosk.should_close(name, path, pid=pid, my_pid=my, keep_paths={kiosk._norm(p) for p in keep},
                              windir=kiosk._norm(windir))


def test_rules():
    w = os.path.join(os.sep, "win")
    prog = os.path.join(os.sep, "programs")
    # ordinary programs (also background ones) are closed
    assert _rule("chrome.exe", os.path.join(prog, "chrome.exe"))
    assert _rule("Discord.exe", os.path.join(os.sep, "users", "a", "AppData", "Discord.exe"))
    # the taskbar/desktop: explorer.exe right in the Windows folder
    assert _rule("explorer.exe", os.path.join(w, "explorer.exe"))
    # other parts of Windows are never closed (typing Korean, sound, log-in...)
    for n in ("ctfmon.exe", "svchost.exe", "RuntimeBroker.exe", "notepad.exe"):
        assert not _rule(n, os.path.join(w, "System32", n))
    assert not _rule("explorer.exe", os.path.join(w, "System32", "explorer.exe"))   # not the shell
    # keep-list names even outside the Windows folder, our own program, unknown paths
    assert not _rule("TabTip.exe", os.path.join(prog, "TabTip.exe"))
    assert not _rule("taskmgr.exe", os.path.join(prog, "taskmgr.exe"))
    me = os.path.join(prog, "SalesSlip.exe")
    assert not _rule("SalesSlip.exe", me, keep=[me])
    assert not _rule("x.exe", "")
    assert not _rule("x.exe", os.path.join(prog, "x.exe"), pid=1, my=1)
    assert not _rule("System", os.path.join(prog, "x"), pid=4)


def test_targets_from_a_list():
    w = kiosk.windows_dir()
    procs = [(10, 1, "chrome.exe", os.path.join(os.sep, "p", "chrome.exe")),
             (11, 1, "ctfmon.exe", os.path.join(w, "System32", "ctfmon.exe")),
             (12, 1, "python", sys.executable),
             (os.getpid(), 1, "me", os.path.join(os.sep, "p", "me.exe"))]
    assert kiosk.targets(procs) == [(10, "chrome.exe")]
    assert kiosk.targets(procs, only_pids={11, 12}) == []


def test_switch(data_dir):
    assert kiosk.is_on() is False
    kiosk.set_on(True)
    assert kiosk.is_on() is True
    kiosk.set_on(False)
    assert kiosk.is_on() is False


def test_not_windows_does_nothing():
    if sys.platform == "win32":
        pytest.skip("Windows has its own test")
    k = kiosk.Kiosk()
    assert k.start() is False and kiosk.sweep() == {"closed": [], "skipped": []}
    assert kiosk.start_shell() is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_closes_a_real_program(tmp_path):
    """A copy of cmd.exe outside the Windows folder plays 'another program'. It is
    found in our session and closed. Only its pid is allowed, so nothing else
    on the runner is touched."""
    fake = tmp_path / "fakeapp.exe"
    shutil.copy(os.path.join(kiosk.windows_dir(), "System32", "cmd.exe"), fake)
    p = subprocess.Popen([str(fake), "/c", "ping -n 60 127.0.0.1 >nul"],
                         creationflags=subprocess.CREATE_NEW_CONSOLE)
    try:
        time.sleep(1.0)
        procs = kiosk._win_processes()
        mine = [x for x in procs if x[0] == p.pid]
        assert mine and mine[0][3].lower().endswith("fakeapp.exe")
        assert kiosk.targets(procs, only_pids={p.pid}) == [(p.pid, mine[0][2])]
        # our own python process is never a target
        assert kiosk.targets(procs, only_pids={os.getpid()}) == []
        rep = kiosk.sweep(only_pids={p.pid}, grace=1.0, shell=False)
        assert rep["closed"], rep
        p.wait(timeout=10)
    finally:
        if p.poll() is None:
            p.kill()
    # explorer.exe is recognised as the shell when it runs
    assert isinstance(kiosk.shell_running(), bool)


def test_taskbar_helpers_do_nothing_elsewhere():
    if sys.platform == "win32":
        pytest.skip("Windows: checked by tools/check_taskbar.py in CI")
    assert kiosk.taskbar_windows() == []
    assert kiosk.hide_taskbar() == 0 and kiosk.show_taskbar() == 0
    assert kiosk.exit_shell() is False


def test_sweep_asks_explorer_to_quit_before_ending_it(monkeypatch):
    """Killing explorer.exe makes Windows start it again (the taskbar came back),
    so it is asked to quit and never killed."""
    import types
    monkeypatch.setattr(kiosk, "sys", types.SimpleNamespace(platform="win32", executable=sys.executable))
    calls = []
    left = {"explorer": True}

    def fake_targets(only_pids=None, shell=True):
        return [(50, "explorer.exe")] if left["explorer"] else []

    def fake_exit():
        calls.append("exit")
        left["explorer"] = False          # it quit by itself
        return True
    monkeypatch.setattr(kiosk, "targets", fake_targets)
    monkeypatch.setattr(kiosk, "hide_taskbar", lambda: calls.append("hide") or 1)
    monkeypatch.setattr(kiosk, "exit_shell", fake_exit)
    monkeypatch.setattr(kiosk, "_terminate", lambda pid: calls.append(("kill", pid)) or True)
    rep = kiosk.sweep(grace=0)
    assert calls == ["hide", "exit"]                 # never killed
    assert rep == {"closed": ["explorer.exe"], "skipped": []}

    # explorer.exe does not quit yet -> NOT ended by force (Windows would start
    # it again); it stays hidden and is asked again next time
    calls.clear()
    left["explorer"] = True
    monkeypatch.setattr(kiosk, "exit_shell", lambda: calls.append("exit") or False)
    rep = kiosk.sweep(grace=0)
    assert calls == ["hide", "exit"]
    assert rep == {"closed": [], "skipped": []}

    # a sweep that must not touch the taskbar (shell=False) never asks it to quit
    calls.clear()
    kiosk.sweep(grace=0, shell=False)
    assert "exit" not in calls


def test_loop_hides_the_taskbar_often():
    assert kiosk.TRAY_CHECK_SECS <= 0.5
    assert kiosk.WM_EXIT_SHELL == 0x5B4
    assert kiosk.TRAY_CLASSES == ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")
