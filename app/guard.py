"""Freeze watchdog, crash handlers and the error log (§14-3, §14-4).

- ``data/error.log`` is a RotatingFileHandler (~1 MB, 3 old files kept).
- ``faulthandler.enable`` writes hard-crash traces to ``data/crash.log`` (kept
  open for the life of the process). It is a separate small file so that
  error.log can still rotate on Windows (an open handle blocks renaming).
  A trace left there by a previous crash is copied into error.log at start.
- The watchdog thread never touches tkinter.
"""
from __future__ import annotations

import datetime as _dt
import faulthandler
import logging
import logging.handlers
import os
import queue
import sys
import tempfile
import threading
import time

from . import paths

log = logging.getLogger("salesslip")

USER_ERROR_MSG = "앗, 문제가 생겼어요. 방금 하던 내용은 저장되어 있어요. 다시 해 보세요."

# Messages that must be shown to the user, posted from any thread and
# displayed by the main thread (see ``drain_messages``).
messages: queue.Queue = queue.Queue()

_crash_file = None
_handler: logging.Handler | None = None


def setup_logging(log_path: str | None = None) -> logging.Logger:
    global _handler
    log_path = log_path or paths.error_log_path()
    if _handler is not None:
        log.removeHandler(_handler)
        _handler.close()
    _handler = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True)
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(threadName)s: %(message)s"))
    log.addHandler(_handler)
    log.setLevel(logging.INFO)
    log.propagate = False
    return log


def flush_log():
    if _handler is not None:
        _handler.flush()


def enable_crash_trace(crash_path: str | None = None):
    """faulthandler for hard crashes. Keeps the file object open."""
    global _crash_file
    crash_path = crash_path or os.path.join(paths.data_dir(), "crash.log")
    try:
        if os.path.exists(crash_path) and os.path.getsize(crash_path) > 0:
            with open(crash_path, encoding="utf-8", errors="replace") as f:
                old = f.read()
            log.error("이전 실행에서 프로그램이 갑자기 꺼졌어요 (crash trace):\n%s", old[-20000:])
    except OSError:
        pass
    try:
        if _crash_file is not None:
            faulthandler.disable()
            _crash_file.close()
        _crash_file = open(crash_path, "w", encoding="utf-8")
        faulthandler.enable(file=_crash_file, all_threads=True)
    except (OSError, RuntimeError, ValueError):
        log.exception("faulthandler could not be enabled")


def dump_all_threads() -> str:
    """Return a stack dump of every thread (faulthandler needs a real file)."""
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as f:
        faulthandler.dump_traceback(file=f, all_threads=True)
        f.flush()
        f.seek(0)
        return f.read()


class Watchdog:
    """The main thread calls ``beat()`` every 500 ms (via ``after``). A daemon
    thread checks every second; if no beat for ``threshold`` seconds it writes
    a 'freeze detected' line and a stack dump of all threads to error.log."""

    def __init__(self, threshold: float = 5.0, check_interval: float = 1.0):
        self.threshold = threshold
        self.check_interval = check_interval
        self._last = time.monotonic()
        self._reported = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.freezes = 0

    def beat(self):
        self._last = time.monotonic()
        if self._reported:
            log.warning("UI가 다시 움직여요 (freeze ended)")
            self._reported = False

    def start(self):
        self._last = time.monotonic()
        self._thread = threading.Thread(target=self._run, name="watchdog", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(self.check_interval):
            age = time.monotonic() - self._last
            if age > self.threshold and not self._reported:
                self._reported = True
                self.freezes += 1
                try:
                    stack = dump_all_threads()
                    log.error("freeze detected: UI가 %.1f초 동안 멈췄어요 (%s)\n%s", age,
                              _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), stack)
                    flush_log()
                except Exception:  # the watchdog must never die
                    pass


def install_tk_heartbeat(root, watchdog: Watchdog, interval_ms: int = 500):
    def tick():
        watchdog.beat()
        root.after(interval_ms, tick)
    root.after(interval_ms, tick)


# ------------------------------------------------------- error handlers ---

def _excepthook(exc_type, exc, tb):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    log.error("처리하지 못한 오류", exc_info=(exc_type, exc, tb))
    flush_log()
    messages.put(USER_ERROR_MSG)


def _thread_excepthook(args):
    if args.exc_type is SystemExit:
        return
    log.error("스레드 오류 (%s)", getattr(args.thread, "name", "?"),
              exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    flush_log()
    messages.put(USER_ERROR_MSG)


def install_excepthooks():
    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook


def make_tk_callback_handler(show_error):
    """For ``root.report_callback_exception``: log the traceback, show a
    simple Korean message (never the raw traceback), keep running."""
    def handler(exc_type, exc, tb):
        from .models import UserError
        if isinstance(exc, UserError):
            show_error(str(exc))
            return
        log.error("버튼/화면 처리 중 오류", exc_info=(exc_type, exc, tb))
        flush_log()
        show_error(USER_ERROR_MSG)
    return handler


def drain_messages(show_error):
    """Main thread: show messages posted by other threads."""
    while True:
        try:
            msg = messages.get_nowait()
        except queue.Empty:
            return
        show_error(msg)


def setup(data_dir: str | None = None) -> Watchdog:
    """Everything at once, for the app start-up."""
    setup_logging()
    enable_crash_trace()
    install_excepthooks()
    return Watchdog().start()
