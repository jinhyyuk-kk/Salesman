"""Windows CI check for POS mode's taskbar handling (app/kiosk.py).

1. The taskbar windows can be hidden and shown again.
2. explorer.exe asked to quit (kiosk.exit_shell) is gone, and stays gone:
   Windows does not start it again by itself.
3. Started again and asked again (program closed, then POS mode again).
4. For comparison: explorer.exe *killed* (TerminateProcess) — does Windows
   start it again? (printed only; this is the old behaviour that made the
   taskbar come back)
At the end explorer.exe is started again. If the runner has no explorer.exe
(no desktop), the check says so and passes.

    python tools/check_taskbar.py
Exit code 0 = OK.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import kiosk  # noqa: E402

STAY_SECS = 15


def shell_pids():
    windir = kiosk.windows_dir()
    return [pid for pid, _pp, n, p in kiosk._win_processes()
            if n.lower() == kiosk.SHELL and os.path.dirname(kiosk._norm(p)) == windir]


def wait(cond, secs):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.5)
    return cond()


def main() -> int:
    if sys.platform != "win32":
        print("not Windows: nothing to check")
        return 0
    if not kiosk.shell_running():
        print("no explorer.exe on this runner: starting it")
        kiosk.start_shell()
        if not wait(lambda: kiosk.shell_running() and kiosk.taskbar_windows(), 20):
            print("SKIP: this runner has no taskbar")
            return 0
    wait(lambda: kiosk.taskbar_windows(), 20)
    bars = kiosk.taskbar_windows()
    print("taskbars:", bars, "explorer:", shell_pids())
    ok = True
    if bars:
        print("hidden:", kiosk.hide_taskbar())
        hidden = not any(v for _, v in kiosk.taskbar_windows())
        print("all hidden:", hidden)
        print("shown:", kiosk.show_taskbar())
        shown = all(v for _, v in kiosk.taskbar_windows())
        print("all shown:", shown)
        ok &= hidden and shown

    # 2. ask it to quit -> it must stay gone
    quit_ok = kiosk.exit_shell(wait=8)
    print("exit_shell:", quit_ok)
    time.sleep(STAY_SECS)
    stayed = not kiosk.shell_running()
    print(f"still gone after {STAY_SECS}s:", stayed, shell_pids())
    ok &= quit_ok and stayed

    # 3. once more, the normal way: the program closed (desktop back), then
    #    POS mode starts again and asks explorer.exe to quit again
    kiosk.start_shell()
    if wait(lambda: kiosk.shell_running() and kiosk.taskbar_windows(), 30):
        time.sleep(3)                     # a just-started explorer may not listen yet:
        pids = set(shell_pids())          # exit_shell keeps asking
        kiosk.hide_taskbar()
        q = kiosk.exit_shell(wait=20)
        time.sleep(STAY_SECS)
        gone = not (set(shell_pids()) & pids) and not kiosk.shell_running()
        print("second exit_shell:", q, "stayed gone:", gone)
        ok &= q and gone

    # 4. for comparison: explorer.exe *killed*
    #    is started again by Windows — the old behaviour (printed only). POS mode no longer
    #    kills it; if such an explorer does not quit when asked, POS mode
    #    keeps its taskbar hidden instead.
    kiosk.start_shell()
    if wait(lambda: kiosk.shell_running() and kiosk.taskbar_windows(), 20):
        time.sleep(3)
        for pid in shell_pids():
            kiosk._terminate(pid)
        came_back = wait(kiosk.shell_running, STAY_SECS)
        print("killed explorer started again by Windows:", came_back, "(the old way)")
        if came_back and wait(lambda: kiosk.taskbar_windows(), 20):
            time.sleep(3)
            kiosk.hide_taskbar()
            hid = not any(v for _, v in kiosk.taskbar_windows())
            print("its taskbar hidden:", hid)
            ok &= hid
            print("asked to quit:", kiosk.exit_shell(wait=20), "(info only)")

    kiosk.start_shell()
    print("explorer started again:", wait(kiosk.shell_running, 20))
    print("RESULT:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
