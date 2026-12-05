"""Kitchen stock alerts: 재고 부족 / 다 떨어짐 -> the cashier gets a pop-up with other menus to recommend."""
import time

import pytest

from app import db, link, models as m, paths, stock


def _until(cond, secs=6):
    end = time.time() + secs
    while not cond() and time.time() < end:
        time.sleep(0.02)
    return cond()


@pytest.fixture
def menu(conn):
    ids = {
        "떡볶이": m.add_product(conn, "떡볶이", 3000, "분식"),
        "김밥": m.add_product(conn, "김밥", 2500, "분식"),
        "순대": m.add_product(conn, "순대", 3500, "분식"),
        "어묵": m.add_product(conn, "어묵", 1000, "분식"),
        "콜라": m.add_product(conn, "콜라", 1500, "음료"),
    }
    ids["분식세트"] = m.create_set(conn, "분식세트", 5000, [(ids["떡볶이"], 1), (ids["김밥"], 1)])
    return ids


def test_marks_sets_and_suggestions(conn, menu):
    assert stock.alerts(conn) == {} and stock.marked(conn) == {}
    assert stock.set_level(conn, menu["떡볶이"], "low", "주방")
    assert not stock.set_level(conn, menu["떡볶이"], "low", "주방")          # same again: no change
    assert not stock.set_level(conn, menu["분식세트"], "out")                 # only normal menus
    a = stock.alerts(conn)[menu["떡볶이"]]
    assert a["level"] == "low" and a["from"] == "주방" and len(a["at"]) == 5
    # the set with 떡볶이 is marked too, and never recommended
    assert stock.marked(conn) == {menu["떡볶이"]: "low", menu["분식세트"]: "low"}
    tips = [s["name"] for s in stock.suggest(conn, menu["떡볶이"])]
    assert tips == ["김밥", "순대", "어묵"]                  # same category, closest price first
    stock.set_level(conn, menu["김밥"], "out")
    assert [s["name"] for s in stock.suggest(conn, menu["떡볶이"])] == ["순대", "어묵", "콜라"]
    assert stock.marked(conn)[menu["분식세트"]] == "out"   # the worst level of its menus
    assert stock.set_level(conn, menu["김밥"], "")
    assert menu["김밥"] not in stock.alerts(conn)


def test_kitchen_request_and_alert_text(conn, menu):
    assert stock.apply_request(conn, {"pid": "x", "level": "out"}) is None
    assert stock.apply_request(conn, {"pid": 99999, "level": "out"}) is None
    a = stock.apply_request(conn, {"pid": menu["떡볶이"], "level": "out", "from": "주방노트북"})
    assert a["name"] == "떡볶이" and a["sets"] == ["분식세트"]
    title, body = stock.alert_text(a)
    assert title == "떡볶이 다 떨어졌어요!"
    assert "주방노트북에서" in body and "다른 메뉴를 추천해 주세요" in body and "· 김밥 (2,500원)" in body
    assert stock.apply_request(conn, {"pid": menu["떡볶이"], "level": "out"}) is None    # already
    low = stock.alert_text(stock.describe(conn, menu["어묵"], "low"))
    assert low[0] == "어묵 재고 부족!"
    back = stock.apply_request(conn, {"pid": menu["떡볶이"], "level": ""})
    assert stock.alert_text(back)[0] == "떡볶이 다시 있어요"
    assert stock.kitchen_menu(conn)[0][:3] == [menu["떡볶이"], "떡볶이", "분식"]


def test_marks_go_to_checkout_laptops_with_the_menu(conn, menu, tmp_path):
    from app import devices
    stock.set_level(conn, menu["순대"], "out")
    other = db.connect(str(tmp_path / "other.db"))
    assert devices.apply_menu(other, devices.menu_snapshot(conn))
    assert stock.marked(other) == {menu["순대"]: "out"}
    other.close()


def test_link_kitchen_to_cashier(conn, menu):
    base = 47860
    c = link.CashierLink("1234", listen_port=base, send_port=base + 1, use_broadcast=False, table_port=base + 2)
    k = link.TableLink("1234", ["127.0.0.1"], listen_port=base + 2, send_port=base, use_broadcast=False,
                       name="주방", role="kitchen")
    assert c.start() and k.start()
    try:
        c.set_stock(stock.kitchen_menu(conn))
        assert _until(lambda: k.stock_menu() is not None)        # the kitchen gets the menus
        assert [r[1] for r in k.stock_menu()] == ["떡볶이", "김밥", "순대", "어묵", "콜라"]
        k.send_stock(menu["떡볶이"], "low")
        assert k.stock_pending() == {menu["떡볶이"]: "low"}
        got = []
        assert _until(lambda: got.extend(c.pop_stock_requests()) or got)
        time.sleep(1.2)                                          # sent again and again …
        got += c.pop_stock_requests()
        assert len(got) == 1 and got[0]["level"] == "low" and got[0]["from"] == "주방"   # … used once
        assert stock.apply_request(conn, got[0]) is not None
        c.set_stock(stock.kitchen_menu(conn))
        assert _until(lambda: k.stock_pending() == {})           # the cashier shows it: stop sending
        assert dict((r[0], r[3]) for r in k.stock_menu())[menu["떡볶이"]] == "low"
    finally:
        c.stop()
        k.stop()


# ------------------------------------------------------------------ UI ---
tk = pytest.importorskip("tkinter")


def _pump(root, cond=lambda: False, secs=8):
    end = time.time() + secs
    while time.time() < end:
        root.update()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def test_kitchen_button_to_cashier_popup(data_dir, monkeypatch):
    """Kitchen laptop [재고 알림] -> 떡볶이 다 떨어짐 -> the cashier pops up 'recommend other menus',
    the 떡볶이 button says [품절], selling it asks first; [다시 들어왔어요] takes the mark away."""
    from conftest import new_tk_root
    from app import tables
    from app.ui import dialogs, retro, stock_ui, table_ui
    from app.ui.main_window import App
    base = 47870
    monkeypatch.setattr(link, "CASHIER_PORT", base)
    monkeypatch.setattr(link, "DISPLAY_PORT", base + 1)
    monkeypatch.setattr(link, "TABLE_PORT", base + 2)
    asked = []
    monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: asked.append(msg) or False)
    root = new_tk_root()
    root.geometry("1024x768+0+0")
    retro.init(root)
    conn = db.connect(paths.db_path())
    ids = {n: m.add_product(conn, n, p, "분식") for n, p in (("떡볶이", 3000), ("김밥", 2500), ("순대", 3500))}
    tables.set_on(conn, True)
    app = scr = None
    try:
        app = App(root, conn)
        app._stock_alerts = stock_ui.StockAlerts(root, on_back=app.stock_back, sound=lambda w: None, conn=conn)
        assert app.link is not None
        k = link.TableLink(app.link.code, ["127.0.0.1"], listen_port=base + 2, send_port=base,
                           use_broadcast=False, name="주방", role="kitchen")
        assert k.start()
        win = tk.Toplevel(root)
        scr = table_ui.ManagerScreen(win, k, role="kitchen", sound=lambda w: None)
        assert _pump(root, lambda: k.stock_menu() is not None)
        # the kitchen opens [재고 알림] and taps 떡볶이 -> 다 떨어짐
        picker = stock_ui.StockPicker(win, k)
        assert set(picker.buttons) == set(ids.values())
        monkeypatch.setattr(dialogs, "choose", lambda parent, prompt, options, title="": "out")
        picker.pick(ids["떡볶이"], "떡볶이")
        assert "계산대에 알렸어요" in picker.msg.cget("text")
        picker.destroy()
        alerts = app.stock_alerts()
        assert _pump(root, lambda: alerts.current is not None)
        assert alerts.texts() == ["떡볶이 다 떨어졌어요!"]
        assert "다른 메뉴를 추천해 주세요" in alerts.body.cget("text") and "김밥" in alerts.body.cget("text")
        sell = app.tabs["sell"]
        btn = next(b for pid, _, b, _ in sell.buttons if pid == ids["떡볶이"])
        assert btn.cget("text").startswith("[품절] ")
        sell.add(ids["떡볶이"])                       # sold out: asks first (answer: no)
        assert "다 떨어졌다고" in asked[-1] and "김밥" in asked[-1] and sell.cart.is_empty()
        assert _pump(root, lambda: "떡볶이(품절)" in scr.stock_lbl.cget("text"))
        # the cashier presses [다시 들어왔어요]
        alerts._back(ids["떡볶이"])
        assert stock.alerts(conn) == {} and alerts.current is None
        assert not btn.cget("text").startswith("[")
        assert _pump(root, lambda: scr.stock_lbl.cget("text") == "")
        # two alerts in a row: the waiting one recommends again when shown (never a sold-out menu)
        k.send_stock(ids["김밥"], "low")
        assert _pump(root, lambda: alerts.current is not None)
        k.send_stock(ids["순대"], "out")
        assert _pump(root, lambda: len(alerts.queue) == 1)
        assert alerts.more.cget("text") == "알림 1개가 더 있어요"
        body = alerts.body.cget("text")                 # the open alert recommends again: no 순대 now
        assert "· 순대" not in body and "· 떡볶이" in body
        alerts.close()
        assert alerts.texts() == ["순대 다 떨어졌어요!"]
        assert [x["name"] for x in alerts.current["suggest"]] == ["떡볶이"]   # 김밥 (부족) is not recommended
        alerts.close()
    finally:
        if scr is not None:
            scr.close()
        if app is not None and app.link is not None:
            app.link.stop()
        try:
            root.destroy()
        except Exception:
            pass
        conn.close()
