"""Connected laptops: device file, roles, saved list (max 10), menu copy,
sales from a 2nd checkout laptop (saved once), leaderboard data."""
from __future__ import annotations

import os

import pytest

from app import cart as cart_mod, db, devices, models, presets, tables


def test_me_file_and_assign(data_dir):
    assert not devices.is_device()
    me = devices.load_me()
    assert len(me["id"]) == 12 and me["role"] == "" and me["name"]
    devices.save_me(me)
    assert devices.is_device() and devices.load_me()["id"] == me["id"]
    # admin 1234 saves this laptop as kitchen, POS mode on
    new, changed = devices.apply_assign(me, {"code": "1234", "admin": "관리자 노트북",
                                             "devs": {me["id"]: "kitchen", "x" * 12: "pos"}, "kiosk": True})
    assert changed and new["role"] == "kitchen" and new["code"] == "1234" and new["kiosk"] is True
    # another booth's admin (5678) is ignored from now on
    other, changed = devices.apply_assign(new, {"code": "5678", "devs": {me["id"]: "board"}})
    assert not changed and other["role"] == "kitchen"
    # the admin takes the role away
    gone, changed = devices.apply_assign(new, {"code": "1234", "devs": {}, "kiosk": False})
    assert changed and gone["role"] == "" and gone["kiosk"] is False
    # unknown role names are not used
    bad, _ = devices.apply_assign(new, {"code": "1234", "devs": {me["id"]: "hacker"}})
    assert bad["role"] == ""
    devices.forget_me()
    assert not devices.is_device()


def test_saved_list_limit(conn):
    rows = [{"id": f"{i:012d}", "name": f"노트북{i}", "role": "kitchen"} for i in range(10)]
    assert len(devices.save_devices(conn, rows)) == 10
    assert devices.assignments(conn)["000000000003"] == "kitchen"
    with pytest.raises(models.UserError):
        devices.save_devices(conn, rows + [{"id": "a" * 12, "name": "11번째", "role": ""}])
    assert len(devices.saved(conn)) == 10
    devices.save_devices(conn, [{"id": "b" * 12, "name": "  긴   이름 " * 5, "role": "nope"}])
    s = devices.saved(conn)
    assert s[0]["role"] == "" and len(s[0]["name"]) <= devices.NAME_MAX


def test_menu_copy(conn, tmp_path):
    presets.apply_festival_menu(conn)
    snap = devices.menu_snapshot(conn)
    other = db.connect(str(tmp_path / "other.db"))
    try:
        models.add_product(other, "옛날 상품", 999)
        assert devices.apply_menu(other, snap) is True
        assert devices.apply_menu(other, snap) is False          # same version: nothing to do
        names = lambda c: [(r["id"], r["name"], r["price"]) for r in c.execute("SELECT * FROM products ORDER BY id")]
        assert names(other) == names(conn)
        si = lambda c: [tuple(r) for r in c.execute("SELECT * FROM set_items ORDER BY set_id, slot, product_id")]
        assert si(other) == si(conn) and si(other)
        assert models.shop_name(other) == models.shop_name(conn)
    finally:
        other.close()


def test_remote_sale_saved_once(conn):
    presets.apply_festival_menu(conn)
    p = models.list_products(conn)[0]
    # the admin has its own cart going: a remote sale must not empty it
    c = cart_mod.Cart(conn)
    c.add(p["id"])
    sale = {"uid": "u1", "lines": [[p["id"], 2, None]], "pay": "카드", "discount": 0, "total": p["price"] * 2,
            "from": "계산2"}
    r1 = devices.save_remote_sale(conn, sale)
    r2 = devices.save_remote_sale(conn, sale)                     # sent again (lost answer)
    assert r1 == r2 and r1["total"] == p["price"] * 2 and r1["slip"]
    assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM cart_draft").fetchone()[0] == 1
    slip = conn.execute("SELECT * FROM slips").fetchone()
    assert slip["pay_method"] == "카드" and "계산2" in slip["memo"]
    bad = devices.save_remote_sale(conn, {"uid": "u2", "lines": [[99999, 1, None]]})
    assert "err" in bad
    assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 1


def test_remote_sale_gets_a_table(conn):
    presets.apply_festival_menu(conn)
    tables.set_on(conn, True)
    p = models.list_products(conn)[0]
    r = devices.save_remote_sale(conn, {"uid": "t1", "lines": [[p["id"], 1, None]]})
    assert r["table"] in range(1, 9)
    assert sum(1 for t in tables.states(conn) if t["busy"]) == 1


def test_outbox(conn):
    presets.apply_festival_menu(conn)
    p = models.list_products(conn)[0]
    c = cart_mod.Cart(conn)
    c.add(p["id"])
    uid = devices.queue_sale(conn, [(p["id"], 1, None)], "현금", 0, p["price"], received=5000, name="계산2")
    assert conn.execute("SELECT COUNT(*) FROM cart_draft").fetchone()[0] == 0
    pend = devices.pending_sales(conn)
    assert [s["uid"] for s in pend] == [uid] and pend[0]["received"] == 5000
    assert devices.mark_answered(conn, uid, {"uid": uid, "slip": "x"}) is True
    assert devices.mark_answered(conn, uid, {"uid": uid, "slip": "x"}) is False
    assert devices.pending_sales(conn) == []


def test_board(conn):
    presets.apply_festival_menu(conn)
    ps = models.list_products(conn)
    models.save_slip(conn, [(ps[0]["id"], 3)])
    models.save_slip(conn, [(ps[1]["id"], 1)])
    b = devices.board_data(conn)
    assert b["count"] == 2 and b["total"] == ps[0]["price"] * 3 + ps[1]["price"]
    assert b["top"][0][0] == ps[0]["name"] and b["top"][0][1] == 3
    assert b["busy"] is None


# ------------------------------------------------------------------- link ---
import time  # noqa: E402

from app import link  # noqa: E402


def _until(cond, secs=6):
    end = time.time() + secs
    while not cond() and time.time() < end:
        time.sleep(0.02)
    return cond()


def test_device_link_roles_menu_sales_board(conn, tmp_path):
    base = 47790
    presets.apply_festival_menu(conn)
    c = link.CashierLink("4321", listen_port=base, send_port=base + 1, use_broadcast=False, table_port=base + 2)
    c.device_port = base + 3
    me = {"id": "d" * 12, "name": "계산2", "role": "", "code": ""}
    d = link.DeviceLink(me, ["127.0.0.1"], listen_port=base + 3, send_port=base, use_broadcast=False)
    assert c.start() and d.start()
    dev_db = db.connect(str(tmp_path / "dev.db"))
    try:
        # the admin hears the new laptop (권한 없음)
        assert _until(lambda: [x["id"] for x in c.devices_heard()] == ["d" * 12])
        assert c.devices_heard()[0]["name"] == "계산2"
        c.set_devices({}, kiosk=False, admin="관리자")
        assert _until(lambda: d.assignment() is not None)
        new, _ = devices.apply_assign(me, d.assignment())
        assert new["role"] == ""
        # admin saves it as 계산: role + POS mode + menu copy
        c.set_devices({"d" * 12: "pos"}, kiosk=True, admin="관리자")
        c.set_menu(devices.menu_snapshot(conn))
        assert _until(lambda: (d.assignment() or {}).get("devs", {}).get("d" * 12) == "pos")
        new, changed = devices.apply_assign(me, d.assignment())
        assert changed and new["role"] == "pos" and new["kiosk"] and new["code"] == "4321"
        d.set_me(new, "run")
        menu = None
        end = time.time() + 8
        while menu is None and time.time() < end:
            menu = d.take_menu()
            time.sleep(0.05)
        assert menu is not None and devices.apply_menu(dev_db, menu)
        # sell on the 계산 laptop -> saved on the admin laptop once -> answer comes back
        p = models.list_products(dev_db)[0]
        uid = devices.queue_sale(dev_db, [(p["id"], 2, None)], "현금", 0, p["price"] * 2, name="계산2")
        d.send_sales(devices.pending_sales(dev_db))
        assert _until(lambda: bool(c._sales))
        for ip, sale in c.pop_sales():
            c.answer(ip, devices.save_remote_sale(conn, sale))
        assert _until(lambda: bool(d._acks))
        acks = d.pop_acks()
        assert acks[0]["uid"] == uid and acks[0]["total"] == p["price"] * 2
        assert devices.mark_answered(dev_db, uid, acks[0])
        assert conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 1
        # leaderboard role gets the board
        c.set_devices({"d" * 12: "board"}, kiosk=False, admin="관리자")
        c.set_board(devices.board_data(conn))
        assert _until(lambda: d.board() is not None)
        assert d.board()["count"] == 1
    finally:
        c.stop()
        d.stop()
        dev_db.close()


# --------------------------------------------------------------------- UI ---
def _pump(roots, cond, secs=10):
    end = time.time() + secs
    while time.time() < end:
        for r in roots:
            r.update()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_admin_and_connected_laptop_together(conn, tmp_path, monkeypatch):
    """Admin laptop (App) + a connected laptop (DeviceRunner) in one test:
    대기 -> 계산 (a sale is saved on the admin) -> 종합 리더보드 -> 권한 없음 (대기 again)."""
    pytest.importorskip("tkinter")
    from conftest import new_tk_root
    from app.ui import device_ui, retro
    from app.ui.main_window import App
    base = 47820
    monkeypatch.setattr(link, "CASHIER_PORT", base)
    monkeypatch.setattr(link, "DISPLAY_PORT", base + 1)
    monkeypatch.setattr(link, "TABLE_PORT", base + 2)
    monkeypatch.setattr(link, "DEVICE_PORT", base + 3)
    presets.apply_festival_menu(conn)
    ra = new_tk_root()
    import tkinter as tk
    rb = None
    app = runner = None
    try:
        retro.init(ra)
        app = App(ra, conn)
        dev_conn = db.connect(str(tmp_path / "dev.db"))
        me = devices.load_me()
        devices.save_me(me)
        dl = link.DeviceLink(me, ["127.0.0.1"], listen_port=base + 3, send_port=base, use_broadcast=False)
        assert dl.start()
        rb = tk.Toplevel(ra)              # the other laptop's window (one Tk in a test)
        runner = device_ui.DeviceRunner(rb, dev_conn, link=dl)
        did = runner.me["id"]
        # the admin opens [연결된 기기 관리]: the laptop shows up with no role
        dlg = device_ui.DevicesDialog(app)
        assert _pump([ra], lambda: did in dlg.rows)
        assert runner.role_running == "" and runner.frame is not None
        dlg.rows[did]["role"] = "pos"
        dlg.dirty = True
        monkeypatch.setattr(device_ui.dialogs, "info", lambda *a, **k: None)
        dlg.save()
        dlg.destroy()
        assert devices.saved(conn)[0]["role"] == "pos"
        assert _pump([ra], lambda: runner.role_running == "pos" and runner.remote is not None
                     and runner.remote.menu_ready)
        sell = runner.app.tabs["sell"]
        pid = models.list_products(dev_conn)[0]["id"]
        sell.add(pid)
        sell.add(pid)
        sell.checkout()                                  # cash, nothing typed = exact amount
        assert sell.cart.is_empty()
        assert _pump([ra], lambda: conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0] == 1
                     and runner.remote.waiting_count() == 0)
        price = models.get_product(conn, pid)["price"]
        assert conn.execute("SELECT total FROM slips").fetchone()[0] == price * 2
        # role -> 종합 리더보드
        devices.save_devices(conn, [{"id": did, "name": "노트북", "role": "board"}])
        app.devices_changed()
        assert _pump([ra], lambda: isinstance(runner.screen, device_ui.BoardScreen)
                     and runner.screen.cards["count"].cget("text") == "1건", secs=12)
        # role -> 두 번째 화면 (wireless): "화면 비율을 조정하고 있습니다..." -> 완료 -> tables + busy level
        from app import tables as tables_mod
        from app.ui import second_screen
        tables_mod.set_on(conn, True)
        app.restart_link()
        app.tables_changed()
        devices.save_devices(conn, [{"id": did, "name": "노트북", "role": "second"}])
        app.devices_changed()
        assert _pump([ra], lambda: isinstance(runner.screen, second_screen.RemoteSecondScreen))
        scr = runner.screen
        assert scr.adjust.label.cget("text") in (second_screen.ADJUST_TEXT, second_screen.DONE_TEXT)
        assert _pump([ra], lambda: scr.adjust.done)
        assert _pump([ra], lambda: scr.cong is not None and scr.panel.level.cget("text") in second_screen.LEVEL_COLORS
                     and len(scr.panel.board.data) == 8, secs=12)
        assert "/ 8" in scr.panel.counts.cget("text")
        # a tap on the 2nd screen frees / takes a table on the admin laptop
        monkeypatch.setattr(second_screen, "ask_tap", lambda parent, t: "busy")
        scr.tap(scr.panel.board.data[1])
        assert _pump([ra], lambda: tables_mod.states(conn)[0]["busy"])
        # role taken away -> 대기 screen again
        devices.save_devices(conn, [{"id": did, "name": "노트북", "role": ""}])
        app.devices_changed()
        assert _pump([ra], lambda: runner.role_running == "" and runner.frame is not None)
    finally:
        if runner is not None:
            runner.close()
        if app is not None and app.link is not None:
            app.link.stop()
        try:
            ra.destroy()
        except Exception:
            pass
