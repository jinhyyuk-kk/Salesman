"""카운팅 스타 밤하늘에 펄: who came in, when, how many 재입장.
Demo data: '별빛 분식' (made-up names)."""
import datetime as dt
import os
import subprocess
import sys
import textwrap
import time

import pytest

from app import counting, db, models as m, paths, plugins

DAY = dt.date(2026, 12, 6)


def t(h, mi, d=DAY):
    return dt.datetime.combine(d, dt.time(h, mi, 7))


def test_first_entry_then_reentries(conn):
    r = counting.enter(conn, "  김하늘 ", t(13, 5))
    assert r["name"] == "김하늘" and r["first"] and r["entries"] == 1 and r["reentries"] == 0
    assert r["inside"] and counting.hm(r["at"]) == "13시 05분"
    counting.leave(conn, "김하늘", t(13, 40))
    r = counting.enter(conn, "김하늘", t(14, 2))
    assert not r["first"] and r["entries"] == 2 and r["reentries"] == 1
    r = counting.enter(conn, "김하늘", t(15, 30))           # no 나감 in between: still a 재입장
    assert r["reentries"] == 2 and r["first_in"].endswith("13:05:07") and r["last_in"].endswith("15:30:07")
    h = counting.history(conn, counting.people(conn, DAY.isoformat())[0]["id"])
    assert [(k, counting.hm(a)) for k, a in h] == [("in", "13시 05분"), ("out", "13시 40분"),
                                                    ("in", "14시 02분"), ("in", "15시 30분")]


def test_list_and_summary(conn):
    counting.enter(conn, "김하늘", t(13, 0))
    counting.enter(conn, "박별", t(13, 10))
    counting.enter(conn, "7번", t(13, 20))
    counting.leave(conn, "박별", t(13, 30))
    counting.enter(conn, "김하늘", t(13, 45))
    rows = counting.people(conn, DAY.isoformat())
    assert [r["name"] for r in rows] == ["김하늘", "박별", "7번"]          # newest activity first
    assert [(r["entries"], r["reentries"], r["inside"]) for r in rows] == [(2, 1, True), (1, 0, False),
                                                                            (1, 0, True)]
    assert counting.summary(conn, DAY.isoformat()) == {"people": 3, "entries": 4, "reentries": 1, "inside": 2}


def test_each_day_counts_on_its_own(conn):
    counting.enter(conn, "김하늘", t(13, 0))
    counting.enter(conn, "김하늘", t(9, 0, DAY + dt.timedelta(days=1)))
    r = counting.people(conn, (DAY + dt.timedelta(days=1)).isoformat())[0]
    assert r["entries"] == 1 and r["reentries"] == 0      # a new day starts again from 첫 입장
    assert counting.summary(conn, "2026-12-01") == {"people": 0, "entries": 0, "reentries": 0, "inside": 0}


def test_simple_messages(conn):
    for bad in ("", "   "):
        with pytest.raises(counting.CountError) as e:
            counting.enter(conn, bad)
        assert str(e.value) == "이름이나 번호를 넣어 주세요."
    with pytest.raises(counting.CountError) as e:
        counting.enter(conn, "가" * 21)
    assert "20글자" in str(e.value)
    with pytest.raises(counting.CountError) as e:
        counting.leave(conn, "없는사람", t(10, 0))
    assert "들어온 기록이 없어요" in str(e.value)
    counting.enter(conn, "박별", t(10, 0))
    counting.leave(conn, "박별", t(10, 5))
    with pytest.raises(counting.CountError) as e:
        counting.leave(conn, "박별", t(10, 6))
    assert "이미 나갔어요" in str(e.value)


def test_name_suggestions(conn):
    for n in ("김하늘", "김하나", "박별", "100%"):
        counting.enter(conn, n, t(12, 0))
    assert counting.names(conn, DAY.isoformat(), "김하") == ["김하나", "김하늘"]
    assert counting.names(conn, DAY.isoformat(), "%") == []          # % is a letter here, not "anything"
    assert counting.names(conn, DAY.isoformat(), "100%") == ["100%"]


def test_saved_even_if_the_program_is_killed(data_dir):
    """Every tap is saved at once: kill the process right after, the record is there."""
    script = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {os.getcwd()!r})
        from app import counting, db, paths
        paths.set_data_dir({str(data_dir)!r})
        conn = db.connect(paths.db_path())
        counting.enter(conn, "김하늘")
        counting.enter(conn, "김하늘")
        os._exit(1)
    """)
    subprocess.run([sys.executable, "-c", script], timeout=60)
    conn = db.connect(paths.db_path())
    try:
        rows = counting.people(conn, dt.date.today().isoformat())
        assert [(r["name"], r["entries"], r["reentries"]) for r in rows] == [("김하늘", 2, 1)]
    finally:
        conn.close()


# ------------------------------------------------------------------ window
def _pump(root, secs=0.3):
    end = time.time() + secs
    while time.time() < end:
        root.update()
        time.sleep(0.02)


def test_window_type_name_with_touch_keys(conn):
    from conftest import new_tk_root
    from app.ui import counting_ui, retro
    from app.ui.main_window import App
    m.set_setting(conn, "shop_name", "별빛 분식")
    m.set_password(conn, "demo1234")
    root = new_tk_root()
    retro.init(root)
    try:
        app = App(root, conn)
        assert app.fkeys["F10"].cget("text") == "F10\n카운팅"
        seen = {}

        def drive():
            w = [x for x in root.winfo_children() if isinstance(x, counting_ui.CountingWindow)][-1]
            for k in "ㄱㅣㅁㅎㅏㄴㅡㄹ":                 # 김하늘 with the keys in the window
                w.keys.type(k)
            assert w.name.get() == "김하늘"
            w.keys.enter()                           # the big key = 입장
            seen["msg1"] = w.msg.cget("text")
            for k in "ㄱㅣㅁ":
                w.keys.type(k)
            _pump(root)
            seen["suggest"] = [b.cget("text") for b in w.suggest.winfo_children()]
            w.suggest.winfo_children()[0].invoke()   # tap the name instead of typing it again
            w.do_enter()
            seen["msg2"] = w.msg.cget("text")
            seen["row"] = w.tv.item(w.tv.get_children()[0], "values")
            seen["cards"] = {k: v.cget("text") for k, v in w.cards.items()}
            seen["hist"] = w.hist.cget("text")
            w.name.set("")
            w.do_enter()
            seen["empty"] = w.msg.cget("text")
            w.cancel()
        root.after(400, drive)
        app.key_counting()
        assert "김하늘 님" in seen["msg1"] and "첫 입장" in seen["msg1"]
        assert seen["suggest"] == ["김하늘"]
        assert "재입장 (1번째 재입장)" in seen["msg2"]
        assert seen["row"][0] == "김하늘" and seen["row"][3:] == ("2번", "1번", "안")
        assert seen["cards"] == {"people": "1명", "entries": "2번", "reentries": "1번", "inside": "1명"}
        assert seen["hist"].startswith("김하늘 님: ") and seen["hist"].count("입장") == 2
        assert seen["empty"] == "이름이나 번호를 넣어 주세요."
        app.teardown()
    finally:
        root.destroy()


def test_window_needs_its_own_code(conn, monkeypatch):
    from conftest import new_tk_root
    from app.ui import counting_ui, dialogs, retro
    plugins.unlock_all_for_demo(False)
    plugins.forget_cache()
    root = new_tk_root()
    retro.init(root)
    try:
        shown = []
        monkeypatch.setattr(dialogs, "message", lambda kind, msg, parent=None, buttons=(), **kw:
                            shown.append(msg) or None)

        class FakeApp:
            pass
        fa = FakeApp()
        fa.root, fa.conn = root, conn
        assert counting_ui.open_window(fa) is None
        assert "카운팅 스타 밤하늘에 펄" in shown[0] and "관리자에게 문의" in shown[0]
    finally:
        plugins.unlock_all_for_demo(True)
        plugins.forget_cache()
        root.destroy()
