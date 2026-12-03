"""Crash / freeze protection tests (§14)."""
import os
import subprocess
import sys
import textwrap

from app import cart as c, db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_kill_mid_cart_then_restore(tmp_path):
    """Add items via cart.py in a subprocess, then os._exit(1) without cleanup."""
    dbfile = tmp_path / "sales.db"
    script = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {ROOT!r})
        from app import db, models as m, cart
        conn = db.connect({str(dbfile)!r})
        a = m.add_product(conn, "콜라", 1500, "음료")
        b = m.add_product(conn, "버거", 3000, "음식")
        s = m.create_set(conn, "버거세트", 4000, [(b, 1), (a, 1)])
        k = cart.Cart(conn)
        k.add(a); k.add(a); k.add(s); k.add(b); k.inc(2)
        os._exit(1)   # simulated crash: no close, no commit hooks, nothing
    """)
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 1, proc.stderr

    conn = db.connect(str(dbfile))
    try:
        assert c.has_draft(conn)
        rec = c.load_draft(conn)
        assert [(ln.name, ln.qty) for ln in rec.lines] == [("콜라", 2), ("버거세트", 1), ("버거", 2)]
        assert rec.total == 1500 * 2 + 4000 + 3000 * 2
        assert rec.skipped == [] and rec.price_changes == []
        cart = c.Cart(conn)
        c.restore(cart, rec)
        assert [(ln.name, ln.qty) for ln in cart.lines] == [("콜라", 2), ("버거세트", 1), ("버거", 2)]
        sid, no, total = cart.checkout("현금")
        assert total == 13000 and not c.has_draft(conn)
    finally:
        conn.close()


# ------------------------------------------------------------ watchdog ---

def test_watchdog_writes_stack_dump(tmp_path):
    import time
    from app import guard
    log_path = tmp_path / "error.log"
    guard.setup_logging(str(log_path))
    wd = guard.Watchdog(threshold=5.0, check_interval=1.0).start()
    try:
        wd.beat()
        time.sleep(7)          # the "main loop" is blocked: no beats
        wd.beat()              # UI recovers
    finally:
        wd.stop()
    guard.flush_log()
    text = log_path.read_text(encoding="utf-8")
    assert "freeze detected" in text
    assert "Thread 0x" in text or "Current thread" in text   # faulthandler dump
    assert "test_watchdog_writes_stack_dump" in text         # our blocked frame is in it
    assert "freeze ended" in text
    assert wd.freezes == 1


def test_watchdog_quiet_when_beating(tmp_path):
    import time
    from app import guard
    log_path = tmp_path / "error.log"
    guard.setup_logging(str(log_path))
    wd = guard.Watchdog(threshold=1.0, check_interval=0.2).start()
    try:
        for _ in range(12):
            wd.beat()
            time.sleep(0.25)
    finally:
        wd.stop()
    assert wd.freezes == 0


def test_callback_error_logged_not_shown(tmp_path):
    from app import guard, models
    log_path = tmp_path / "error.log"
    guard.setup_logging(str(log_path))
    shown = []
    handler = guard.make_tk_callback_handler(shown.append)
    try:
        raise ZeroDivisionError("division by zero")
    except ZeroDivisionError as e:
        handler(type(e), e, e.__traceback__)
    guard.flush_log()
    assert shown == [guard.USER_ERROR_MSG]
    assert "Traceback" not in shown[0] and "ZeroDivisionError" not in shown[0]
    text = log_path.read_text(encoding="utf-8")
    assert "ZeroDivisionError" in text and "Traceback" in text
    # a UserError is shown as-is (plain Korean) and not logged as a crash
    e2 = models.UserError("가격에는 숫자만 넣어 주세요.")
    handler(type(e2), e2, None)
    assert shown[-1] == "가격에는 숫자만 넣어 주세요."


def test_thread_excepthook_posts_message(tmp_path):
    import threading
    from app import guard
    guard.setup_logging(str(tmp_path / "error.log"))
    old = threading.excepthook
    guard.install_excepthooks()
    try:
        t = threading.Thread(target=lambda: 1 / 0)
        t.start()
        t.join()
    finally:
        threading.excepthook = old
        import sys
        sys.excepthook = sys.__excepthook__
    got = []
    guard.drain_messages(got.append)
    assert got == [guard.USER_ERROR_MSG]
    guard.flush_log()
    assert "ZeroDivisionError" in (tmp_path / "error.log").read_text(encoding="utf-8")


def test_crash_trace_carried_into_error_log(tmp_path):
    from app import guard
    crash = tmp_path / "crash.log"
    crash.write_text("Fatal Python error: Segmentation fault\n", encoding="utf-8")
    guard.setup_logging(str(tmp_path / "error.log"))
    guard.enable_crash_trace(str(crash))
    guard.flush_log()
    assert "Segmentation fault" in (tmp_path / "error.log").read_text(encoding="utf-8")
    assert crash.read_text(encoding="utf-8") == ""


def test_log_rotation_settings(tmp_path):
    from app import guard
    guard.setup_logging(str(tmp_path / "error.log"))
    h = guard._handler
    assert h.maxBytes == 1_000_000 and h.backupCount == 3
    for _ in range(3000):
        guard.log.error("x" * 1000)
    guard.flush_log()
    files = sorted(p.name for p in tmp_path.iterdir() if p.name.startswith("error.log"))
    assert files == ["error.log", "error.log.1", "error.log.2", "error.log.3"]
    assert all((tmp_path / f).stat().st_size <= 1_100_000 for f in files)


def test_tk_button_callback_error_keeps_app_running(tmp_path):
    """Real tkinter: a button callback raises -> logged, simple message, app continues."""
    import pytest
    tk = pytest.importorskip("tkinter")
    from app import guard
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    guard.setup_logging(str(tmp_path / "error.log"))
    shown = []
    root.report_callback_exception = guard.make_tk_callback_handler(shown.append)
    clicks = []
    bad = tk.Button(root, text="x", command=lambda: [][1])
    good = tk.Button(root, text="y", command=lambda: clicks.append(1))
    bad.invoke()
    good.invoke()
    root.update()
    root.destroy()
    assert shown == [guard.USER_ERROR_MSG]
    assert clicks == [1]
    guard.flush_log()
    assert "IndexError" in (tmp_path / "error.log").read_text(encoding="utf-8")
