import threading
import time

import pytest

from app import worker


class FakeLoop:
    """Stands in for root.after: runs scheduled calls when pumped."""
    def __init__(self):
        self.calls = []

    def after(self, ms, fn):
        self.calls.append(fn)

    def pump(self):
        calls, self.calls = self.calls, []
        for fn in calls:
            fn()


def test_result_delivered_on_main_thread():
    loop = FakeLoop()
    w = worker.Worker(loop.after)
    main = threading.get_ident()
    got = []
    w.run(lambda: threading.get_ident(), on_done=lambda r: got.append((r, threading.get_ident())))
    deadline = time.time() + 5
    while not got and time.time() < deadline:
        loop.pump()
        time.sleep(0.01)
    job_thread, cb_thread = got[0]
    assert job_thread != main and cb_thread == main


def test_error_delivered():
    loop = FakeLoop()
    w = worker.Worker(loop.after)
    errs = []
    w.run(lambda: 1 / 0, on_error=errs.append)
    deadline = time.time() + 5
    while not errs and time.time() < deadline:
        loop.pump()
        time.sleep(0.01)
    assert isinstance(errs[0], ZeroDivisionError)


def test_only_one_write_at_a_time():
    loop = FakeLoop()
    w = worker.Worker(loop.after)
    active, peak = [0], [0]
    lock = threading.Lock()

    def job():
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.1)
        with lock:
            active[0] -= 1

    for _ in range(4):
        w.run(job, write=True)
    assert w.wait_writes(5)
    assert peak[0] == 1


def test_with_conn_opens_own_connection(conn, shop):
    from app import paths
    seen = []

    def job(c):
        seen.append(threading.get_ident())
        return c.execute("SELECT COUNT(*) FROM products").fetchone()[0]

    loop = FakeLoop()
    w = worker.Worker(loop.after)
    out = []
    w.run(worker.with_conn(job, paths.db_path()), on_done=out.append)
    deadline = time.time() + 5
    while not out and time.time() < deadline:
        loop.pump()
        time.sleep(0.01)
    assert out == [5] and seen[0] != threading.get_ident()


def test_tk_after_polling_keeps_ui_responsive():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    w = worker.Worker(root.after)
    done = []
    ticks = []

    def tick():
        ticks.append(time.monotonic())
        if not done:
            root.after(50, tick)
    root.after(50, tick)
    w.run(lambda: time.sleep(1.0) or "ok", on_done=done.append)
    deadline = time.time() + 5
    while not done and time.time() < deadline:
        root.update()
        time.sleep(0.01)
    root.destroy()
    assert done == ["ok"]
    # the UI kept ticking while the job slept: no gap much bigger than 0.2 s
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    assert len(ticks) >= 10 and max(gaps) < 0.3
