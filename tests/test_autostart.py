"""Festival-day start: schedule, start-up entry, --autostart, the windows."""
import datetime as dt
import json
import os
import sys

import pytest

from app import autostart, paths


def test_parse_days():
    today = dt.date(2026, 12, 4)
    days, bad = autostart.parse_days("2026-12-20, 12/21 12.22  20261223", today)
    assert days == ["2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"] and bad == []
    days, bad = autostart.parse_days("12-20, 12-20", today)            # same day twice → once
    assert days == ["2026-12-20"]
    days, bad = autostart.parse_days("2026-13-01, 내일, 2-30", today)
    assert days == [] and bad == ["2026-13-01", "내일", "2-30"]
    assert autostart.parse_days("   ", today) == ([], [])


def test_schedule_save_load_and_today(data_dir):
    assert autostart.load() == {"on": False, "days": [], "mode": "cashier"}
    autostart.save({"on": True, "days": ["2026-12-20", "2026-12-21"], "mode": "customer"})
    s = autostart.load()
    assert s == {"on": True, "days": ["2026-12-20", "2026-12-21"], "mode": "customer"}
    assert autostart.is_festival_day(s, dt.date(2026, 12, 21))
    assert not autostart.is_festival_day(s, dt.date(2026, 12, 22))
    assert not autostart.is_festival_day({**s, "on": False}, dt.date(2026, 12, 21))
    assert autostart.upcoming(s, dt.date(2026, 12, 21)) == ["2026-12-21"]
    # a broken file never stops the program
    with open(os.path.join(paths.data_dir(), "schedule.json"), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert autostart.load()["on"] is False
    with open(os.path.join(paths.data_dir(), "schedule.json"), "w", encoding="utf-8") as f:
        json.dump({"on": True, "days": ["2026-02-30", "x", "2026-12-20"], "mode": "??"}, f)
    assert autostart.load() == {"on": True, "days": ["2026-12-20"], "mode": "cashier"}


def test_command_line(data_dir):
    cmd = autostart.command_line()
    assert cmd.endswith(f'--data-dir "{paths._data_dir_override}"') and " --autostart" in cmd
    assert "main.py" in cmd                 # not frozen here; the exe path is used in SalesSlip.exe


@pytest.mark.skipif(sys.platform == "win32", reason="other systems only")
def test_non_windows_is_a_no_op(data_dir):
    assert autostart.register(True) is False
    assert autostart.registered_command() is None
    assert autostart.other_windows() == [] and autostart.close_other_windows() == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows start-up list")
def test_windows_startup_entry(data_dir, monkeypatch):
    monkeypatch.setattr(autostart, "RUN_NAME", "SalesSlipFestivalTest")
    try:
        assert autostart.register(True) is True
        assert autostart.registered_command() == autostart.command_line()
    finally:
        assert autostart.register(False) is True
    assert autostart.registered_command() is None
    # listing other windows works (closing them is never done in a test)
    wins = autostart.other_windows()
    assert isinstance(wins, list) and all(isinstance(t, str) for _, t, _ in wins)
    assert all(c not in autostart.SHELL_CLASSES for _, _, c in wins)


def test_apply_registers_only_with_days_left(data_dir, monkeypatch):
    calls = []
    monkeypatch.setattr(autostart, "register", lambda on: calls.append(on) or True)
    today = dt.date.today()
    autostart.apply({"on": True, "days": [(today + dt.timedelta(days=3)).isoformat()], "mode": "cashier"})
    autostart.apply({"on": True, "days": [(today - dt.timedelta(days=3)).isoformat()], "mode": "cashier"})
    autostart.apply({"on": False, "days": [today.isoformat()], "mode": "cashier"})
    assert calls == [True, False, False]


def test_main_autostart_quits_on_other_days(data_dir, monkeypatch):
    import main
    called = []
    monkeypatch.setattr(main, "run_app", lambda **kw: called.append(kw) or 0)
    d = paths._data_dir_override
    assert main.main(["--autostart", "--data-dir", d]) == 0 and called == []     # no schedule
    today = dt.date.today().isoformat()
    autostart.save({"on": True, "days": ["2001-01-01"], "mode": "cashier"})
    assert main.main(["--autostart", "--data-dir", d]) == 0 and called == []     # not today
    autostart.save({"on": True, "days": [today], "mode": "customer"})
    main.main(["--autostart", "--data-dir", d])
    autostart.save({"on": True, "days": [today], "mode": "cashier"})
    main.main(["--autostart", "--data-dir", d])
    assert called == [{"customer_mode": True, "festival": True},
                      {"customer_mode": False, "festival": True}]


# ------------------------------------------------------------------- windows
@pytest.fixture
def troot(data_dir):
    pytest.importorskip("tkinter")
    from conftest import new_tk_root
    from app.ui import retro
    root = new_tk_root()
    retro.init(root)
    yield root
    root.destroy()


def _top(root):
    import tkinter as tk
    return [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][0]


def test_schedule_dialog(troot, monkeypatch):
    from app.ui import autostart_ui
    root = troot
    # never touch the real start-up list in a test (Windows: pretend it worked)
    monkeypatch.setattr(autostart, "register", lambda on: sys.platform == "win32")
    seen = {}
    future = (dt.date.today() + dt.timedelta(days=5)).isoformat()

    def fill():
        d = _top(root)
        d.on.set(1)
        d.days.set("2026-13-40")
        d.ok()                                    # bad date: stays open with a note
        seen["bad"] = d.note.cget("text")
        d.days.set("2001-01-01")
        d.ok()
        seen["past"] = d.note.cget("text")
        d.days.set(future)
        d.mode.set("customer")
        if sys.platform != "win32":               # "Windows only" notice (our own message box)
            root.after(300, lambda: _top(root).buttons["확인"].invoke())
        d.ok()
    root.after(300, fill)
    saved = autostart_ui.edit_schedule(root, "cashier")
    assert "알아볼 수 없어요" in seen["bad"] and "지난 날짜만" in seen["past"]
    assert saved == {"on": True, "days": [future], "mode": "customer"}
    assert autostart.load() == saved
    assert autostart_ui.summary(saved) == f"켜짐 · {future} · 손님 화면으로 켜기"
    assert autostart_ui.summary({"on": False}) == "꺼져 있어요"


def test_festival_notice_counts_down(troot):
    import time
    from app.ui.autostart_ui import FestivalNotice
    root = troot
    got = []
    n = FestivalNotice(root, lambda: got.append("go"), lambda: got.append("cancel"), seconds=1)
    assert "1초 뒤에 다른 프로그램을 모두 닫고" in n.msg.cget("text")
    end = time.time() + 5
    while not got and time.time() < end:
        root.update()
        time.sleep(0.05)
    assert got == ["go"] and not n.winfo_exists()
    n = FestivalNotice(root, lambda: got.append("go"), lambda: got.append("cancel"), seconds=10)
    n.cancel()
    root.update()
    time.sleep(1.2)
    root.update()
    assert got == ["go", "cancel"]                # canceled: no late start
