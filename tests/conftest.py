import datetime as dt
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import db, paths  # noqa: E402


@pytest.fixture
def data_dir(tmp_path):
    paths.set_data_dir(str(tmp_path / "data"))
    yield tmp_path / "data"
    paths.set_data_dir(None)


@pytest.fixture
def conn(data_dir):
    c = db.connect(paths.db_path())
    yield c
    c.close()


@pytest.fixture
def shop(conn):
    """A small shop: 4 normal products + 1 set."""
    from app import models as m
    ids = {
        "콜라": m.add_product(conn, "콜라", 1500, "음료"),
        "사이다": m.add_product(conn, "사이다", 1500, "음료"),
        "버거": m.add_product(conn, "버거", 3000, "음식"),
        "감자칩": m.add_product(conn, "감자칩", 1000, "과자"),
    }
    ids["버거세트"] = m.create_set(conn, "버거세트", 4000, [(ids["버거"], 1), (ids["콜라"], 1)])
    return ids


D1 = dt.datetime(2026, 11, 30, 10, 15, 0)   # Monday
D2 = dt.datetime(2026, 12, 1, 14, 40, 0)    # Tuesday
D3 = dt.datetime(2026, 12, 3, 9, 5, 0)      # Thursday


@pytest.fixture
def sales(conn, shop):
    """Hand-checkable data set.
    D1: 콜라×2 (3,000) 현금                                   = 3,000
    D2: 버거세트×2 (8,000) + 감자칩×1 (1,000) 카드           = 9,000
    D2: 사이다×1 (1,500) 계좌이체 — CANCELED (ignored)
    D3: 버거×1 (3,000) + 콜라×1 (1,500) 현금                 = 4,500
    D3: 버거세트×1 (4,000) 현금                               = 4,000
    """
    from app import models as m
    m.save_slip(conn, [(shop["콜라"], 2)], "현금", now=D1)
    m.save_slip(conn, [(shop["버거세트"], 2), (shop["감자칩"], 1)], "카드", now=D2)
    sid, _, _ = m.save_slip(conn, [(shop["사이다"], 1)], "계좌이체", now=D2 + dt.timedelta(minutes=5))
    m.cancel_slip(conn, sid)
    m.save_slip(conn, [(shop["버거"], 1), (shop["콜라"], 1)], "현금", now=D3)
    m.save_slip(conn, [(shop["버거세트"], 1)], "현금", now=D3 + dt.timedelta(hours=3))
    return shop




def new_tk_root():
    """Create a Tk root for a GUI test.

    On Linux without an X display the test is skipped. On Windows a display is
    always present, so a TclError there is a real (sometimes transient) failure:
    retry a couple of times, then fail instead of hiding it as a skip."""
    import sys
    import time
    import tkinter as tk
    last = None
    for attempt in range(3):
        try:
            return tk.Tk()
        except tk.TclError as e:
            last = e
            if sys.platform != "win32":
                break
            time.sleep(0.5 * (attempt + 1))
    if sys.platform == "win32":
        raise last
    pytest.skip(f"no display ({last})")


@pytest.fixture(autouse=True)
def _plugins_unlocked():
    """Feature tests use every plugin; tests/test_plugins.py locks them again."""
    from app import plugins
    plugins.unlock_all_for_demo(True)
    plugins.forget_cache()
    yield
    plugins.unlock_all_for_demo(False)
    plugins.forget_cache()


@pytest.fixture(autouse=True)
def _touch_screen():
    """Tests act as if a touch screen is there (the on-screen keyboard is on
    automatically); the CI computer has none. test_touchkb checks the real check."""
    from app.ui import touchkb
    touchkb._detected = True
    yield
    touchkb._detected = "unknown"


@pytest.fixture(autouse=True)
def _free_windows_on_main_thread():
    """Free destroyed Tk windows right after each test, on the main thread.
    Otherwise Python may free an old Tk interpreter later from a worker thread,
    and Tcl aborts the whole run ("Tcl_AsyncDelete: async handler deleted by the
    wrong thread")."""
    yield
    import gc
    gc.collect()
