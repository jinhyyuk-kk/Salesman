"""Power: high-performance plan switching with a fake powercfg (the real one is Windows only)."""
from __future__ import annotations

import subprocess

from app import power


class FakePowercfg:
    def __init__(self, active, plans, can_set=True):
        self.active, self.plans, self.can_set, self.calls = active, list(plans), can_set, []

    def __call__(self, cmd, **kw):
        args = cmd[1:]
        self.calls.append(args)
        out, code = "", 0
        if args[0] == "/getactivescheme":
            out = f"전원 구성표 GUID: {self.active}  (균형 조정)"
        elif args[0] == "/list":
            out = "\n".join(f"전원 구성표 GUID: {g}" for g in self.plans)
        elif args[0] == "/setactive":
            if args[1] in self.plans and self.can_set:
                self.active = args[1]
            else:
                code = 1
        elif args[0] == "-duplicatescheme":
            new = "11111111-2222-3333-4444-555555555555"
            self.plans.append(new)
            out = f"전원 구성표 GUID: {new}  (고성능)"
        return subprocess.CompletedProcess(cmd, code, out.encode("utf-8"), b"")


BAL = "381b4222-f694-41f0-9685-ff5bb260df2e"


def _reset():
    power._state.update(awake=False, old=None, plan=None, ok=None)


def test_switch_and_restore():
    _reset()
    f = FakePowercfg(BAL, [BAL, power.HIGH_PERF])
    assert power.high_performance(run=f) is True
    assert f.active == power.HIGH_PERF
    f.active = BAL                         # someone changed it back
    assert power.high_performance(run=f) is True and f.active == power.HIGH_PERF
    power.restore(run=f)
    assert f.active == BAL


def test_missing_plan_is_copied():
    _reset()
    f = FakePowercfg(BAL, [BAL])           # Modern Standby laptop: no high-performance plan
    assert power.high_performance(run=f) is True
    assert f.active == "11111111-2222-3333-4444-555555555555"
    assert ["-duplicatescheme", power.HIGH_PERF] in f.calls
    n = len([c for c in f.calls if c[0] == "-duplicatescheme"])
    power.high_performance(run=f)
    assert len([c for c in f.calls if c[0] == "-duplicatescheme"]) == n   # copied only once
    power.restore(run=f)
    assert f.active == BAL


def test_refused_keeps_going():
    _reset()
    f = FakePowercfg(BAL, [BAL, power.HIGH_PERF], can_set=False)
    assert power.high_performance(run=f) is False
    assert power._state["ok"] is False
    power.restore(run=f)


def test_no_windows_is_quiet():
    _reset()
    import sys
    if sys.platform != "win32":
        assert power.keep_awake(True) is False
        assert power.high_performance() is False
        power.start()
        power.stop()


def test_windows_real_calls():
    """On Windows (CI runner): the real SetThreadExecutionState and powercfg answer."""
    import sys

    import pytest
    if sys.platform != "win32":
        pytest.skip("Windows only")
    _reset()
    assert power.keep_awake(True) is True
    assert power.active_plan() is not None
    assert power.keep_awake(False) is True
