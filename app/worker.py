"""Background job runner that keeps the UI responsive (§13).

Only the main (UI) thread touches widgets. A job runs in its own thread and
puts its result (or exception) into a ``queue.Queue``; the main thread polls
that queue every 100 ms via ``schedule(ms, fn)`` (``root.after`` in the app)
and then calls the ``on_done`` / ``on_error`` callbacks.

Write jobs (``write=True``) hold one shared lock, so only one runs at a time.
Every job that needs the database must open its own connection (see
:func:`with_conn`).
"""
from __future__ import annotations

import logging
import queue
import threading
import time

from . import db

log = logging.getLogger("salesslip")

POLL_MS = 100


class Worker:
    def __init__(self, schedule, cancel=None):
        """``schedule(ms, fn)`` runs ``fn`` on the main thread after ``ms`` (and may
        return an id); ``cancel(id)`` drops a waiting one (e.g. Tk's after_cancel)."""
        self._schedule = schedule
        self._cancel = cancel
        self._job = None
        self._results: queue.Queue = queue.Queue()
        self._write_lock = threading.Lock()
        self._running = 0
        self._running_writes = 0
        self._count_lock = threading.Lock()
        self._idle = threading.Condition(self._count_lock)
        self._polling = False
        self.extra_pollers: list = []  # functions called on every poll (main thread)

    # ---------------------------------------------------------------- jobs
    def run(self, fn, on_done=None, on_error=None, write: bool = False, name: str = "job"):
        """Run ``fn()`` in a background thread."""
        with self._count_lock:
            self._running += 1
            if write:
                self._running_writes += 1

        def target():
            try:
                if write:
                    with self._write_lock:
                        result = fn()
                else:
                    result = fn()
                self._results.put((on_done, result, None))
            except BaseException as e:  # noqa: BLE001 - reported to the UI thread
                log.exception("background job '%s' failed", name)
                self._results.put((on_error, None, e))
            finally:
                with self._count_lock:
                    self._running -= 1
                    if write:
                        self._running_writes -= 1
                    self._idle.notify_all()

        t = threading.Thread(target=target, name=f"worker-{name}", daemon=True)
        t.start()
        self.start_polling()
        return t

    @property
    def busy(self) -> bool:
        with self._count_lock:
            return self._running > 0

    def wait_writes(self, timeout: float = 5.0) -> bool:
        """Block until no write job is running (used when closing). True if idle."""
        end = time.monotonic() + timeout
        with self._count_lock:
            while self._running_writes > 0:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self._idle.wait(left)
        return True

    # ------------------------------------------------------------- polling
    def start_polling(self):
        if not self._polling:
            self._polling = True
            self._job = self._schedule(POLL_MS, self.poll)

    def stop_polling(self):
        """No more polls; the waiting one is dropped too (so nothing runs after the
        window is gone: no "invalid command name ...poll")."""
        self._polling = False
        if self._job is not None and self._cancel is not None:
            try:
                self._cancel(self._job)
            except Exception:
                pass
        self._job = None

    def poll(self):
        """Main thread: deliver finished results, then poll again."""
        if not self._polling:
            return
        try:
            self.process_results()
            for fn in list(self.extra_pollers):
                fn()
        finally:
            if self._polling:
                self._job = self._schedule(POLL_MS, self.poll)

    def process_results(self) -> int:
        n = 0
        while True:
            try:
                cb, result, err = self._results.get_nowait()
            except queue.Empty:
                return n
            n += 1
            if cb is not None:
                if err is not None:
                    cb(err)
                else:
                    cb(result)


def with_conn(fn, path: str | None = None):
    """Wrap ``fn(conn)`` so it runs with its own connection (one per thread)."""
    def job():
        conn = db.connect(path)
        try:
            return fn(conn)
        finally:
            conn.close()
    return job
