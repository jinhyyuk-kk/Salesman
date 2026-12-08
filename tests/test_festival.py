"""Festival menu (우리 가게), the one 세트 button with number keys, and the
customer screen on a second laptop (network link + screen)."""
import os
import shutil
import time

import pytest

from conftest import new_tk_root  # noqa: E402

from app import cart as cart_mod, db, link, models as m, paths, presets


# ------------------------------------------------------------ the menu ---

def _names(conn):
    return {r["name"]: r for r in conn.execute("SELECT * FROM products")}


def test_festival_menu_matches_the_board(conn):
    res = presets.apply_festival_menu(conn)
    assert res == {"added": 6, "skipped": []}
    p = _names(conn)
    assert [(n, p[n]["price"]) for n in ("떡볶이", "김밥", "콜라", "사이다")] == \
        [("떡볶이", 3000), ("김밥", 2500), ("콜라", 1000), ("사이다", 1000)]
    assert p["떡볶이 세트"]["price"] == 3700 and p["김밥 세트"]["price"] == 3200
    for set_name, main in (("떡볶이 세트", "떡볶이"), ("김밥 세트", "김밥")):
        slots = m.get_set_slots(conn, p[set_name]["id"])
        assert [[o["name"] for o in s["options"]] for s in slots] == [[main], ["콜라", "사이다"]]
    # quick-button order = number keys 1..4, then the sets (one 세트 button = 5)
    assert [r["name"] for r in m.quick_products(conn)] == \
        ["떡볶이", "김밥", "콜라", "사이다", "떡볶이 세트", "김밥 세트"]
    assert m.shop_name(conn) == "우리 가게" and m.get_setting(conn, "group_sets") == "1"
    # running it again adds nothing and keeps what is there
    m.update_product(conn, p["사이다"]["id"], "사이다", 1700, "음료")
    res = presets.apply_festival_menu(conn)
    assert res["added"] == 0 and len(res["skipped"]) == 6
    assert _names(conn)["사이다"]["price"] == 1700


def test_festival_set_sale_records_the_drink(conn):
    presets.apply_festival_menu(conn)
    p = _names(conn)
    k = cart_mod.Cart(conn)
    k.add(p["떡볶이 세트"]["id"], choices=(p["떡볶이"]["id"], p["사이다"]["id"]))
    k.add(p["김밥 세트"]["id"], choices=(p["김밥"]["id"], p["콜라"]["id"]))
    assert k.total == 6900
    slip_id, _, total = k.checkout("현금")
    items = m.get_slip_items(conn, slip_id)
    assert total == 6900
    assert [[x["product_name"] for x in it["parts"]] for it in items] == [["떡볶이", "사이다"], ["김밥", "콜라"]]
    # 3,700 split 3,000 : 1,000 -> 2,775 + 925; 3,200 split 2,500 : 1,000 -> 2,286 + 914
    assert [[x["alloc_amount"] for x in it["parts"]] for it in items] == [[2775, 925], [2286, 914]]
    for it in items:   # exact sum
        assert sum(x["alloc_amount"] for x in it["parts"]) == it["amount"]


def test_festival_menu_is_all_or_nothing(conn, monkeypatch):
    real = m.create_set
    monkeypatch.setattr(m, "create_set", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        presets.apply_festival_menu(conn)
    monkeypatch.setattr(m, "create_set", real)
    assert not presets.has_products(conn)


def test_nested_transaction_joins_outer(conn):
    with pytest.raises(ValueError):
        with db.transaction(conn):
            m.add_product(conn, "가", 100)          # has its own transaction inside
            raise ValueError
    assert m.get_product_by_name(conn, "가") is None


def test_assign_keys():
    from app.ui.dialogs import assign_keys
    assert assign_keys(["egg", "ham"], {"egg": 1, "ham": 2}) == {"egg": 1, "ham": 2}
    # drinks keep 3 / 4 even though the sets took 1 / 2
    assert assign_keys(["mango", "cool"], {"mango": 3, "cool": 4}, taken={1, 2}) == {"mango": 3, "cool": 4}
    # clash or unknown -> smallest free number
    assert assign_keys(["a", "b", "c"], {"a": 1, "b": 1}, taken={2}) == {"a": 1, "b": 3, "c": 4}
    assert len(assign_keys(list(range(12)), {})) == 9


# ---------------------------------------------------------------- link ---

def _pair(code_c="1234", code_d="1234", base=47700):
    c = link.CashierLink(code_c, listen_port=base, send_port=base + 1, use_broadcast=False)
    d = link.DisplayLink(code_d, ["127.0.0.1"], listen_port=base + 1, send_port=base, use_broadcast=False,
                         name="손님PC")
    assert c.start() and d.start()
    return c, d


def _until(cond, secs=5):
    end = time.time() + secs
    while not cond() and time.time() < end:
        time.sleep(0.02)
    return cond()


def test_link_sends_cart_to_customer_screen():
    c, d = _pair(base=47710)
    try:
        c.update({"total": 3500, "lines": [["[세트] 떡볶이 세트", 1, 3500, ["떡볶이", "콜라"]]]})
        assert _until(d.connected)
        seq, state = d.latest()
        assert state["total"] == 3500 and state["lines"][0][3] == ["떡볶이", "콜라"]
        assert _until(lambda: c.displays() == [("127.0.0.1", "손님PC")])
        c.update({"total": 0, "lines": []})
        assert _until(lambda: d.latest()[0] > seq and d.latest()[1]["total"] == 0)
    finally:
        c.stop()
        d.stop()


def test_link_number_keeps_booths_apart():
    c, d = _pair("1111", "2222", base=47720)
    try:
        c.update({"total": 1})
        time.sleep(1.5)
        assert d.latest() is None and c.displays() == []
    finally:
        c.stop()
        d.stop()


def test_link_packets():
    assert link.decode(b"\xff\xfe") is None and link.decode(b'{"m":"x"}') is None
    assert link.decode(link.encode("hello", "12", name="a"))["name"] == "a"
    big = {"lines": [[f"상품{i}" * 30, 1, 1000, []] for i in range(200)], "total": 1}
    fitted = link.fit_state(big)
    assert len(link.encode("state", "1234", s=fitted)) <= link.MAX_PACKET
    assert fitted["more"] + len(fitted["lines"]) == 200 and fitted["lines"][-1] == big["lines"][-1]
    assert link.clean_code(" 12a34 5") == "1234"
    # a second copy on the same port fails cleanly (no crash, Korean reason)
    c = link.CashierLink("1", listen_port=47730, send_port=47731, use_broadcast=False)
    c2 = link.CashierLink("1", listen_port=47730, send_port=47731, use_broadcast=False)
    try:
        assert c.start() and not c2.start() and "두 번" in c2.error
    finally:
        c.stop()


# ------------------------------------------------------------------ UI ---

tk = pytest.importorskip("tkinter")


def pump(root, secs=0.3):
    end = time.time() + secs
    while time.time() < end:
        root.update()
        time.sleep(0.01)


@pytest.fixture
def fest(data_dir, monkeypatch):
    from app import paths
    from app.ui import dialogs, retro
    root = new_tk_root()
    calls = {"info": [], "warn": [], "group": []}
    answers = {}
    monkeypatch.setattr(dialogs, "info", lambda msg, parent=None: calls["info"].append(msg))
    monkeypatch.setattr(dialogs, "toast", lambda msg, parent=None, ms=0: calls["info"].append(msg))
    monkeypatch.setattr(dialogs, "warn", lambda msg, parent=None: calls["warn"].append(msg))
    monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: True)
    real_group = dialogs.choose_set_group

    def fake_group(parent, sets, quick_keys=None, below=None, **kw):
        calls["group"].append((sets, quick_keys, below))
        if "group" in answers:
            return answers["group"]
        return real_group(parent, sets, quick_keys, below, **kw)
    monkeypatch.setattr(dialogs, "choose_set_group", fake_group)
    monkeypatch.setattr(link, "CASHIER_PORT", 47740)
    monkeypatch.setattr(link, "DISPLAY_PORT", 47741)
    root.geometry("1024x768+0+0")
    retro.init(root)
    conn = db.connect(paths.db_path())
    presets.apply_festival_menu(conn)
    m.set_password(conn, "pass1234")
    from app.ui.main_window import App
    app = App(root, conn)
    pump(root)
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM products")}
    yield app, ids, calls, answers
    if app.link is not None:
        app.link.stop()
    try:
        root.destroy()
    except tk.TclError:
        pass
    conn.close()


def test_one_set_button_is_key_5(fest):
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    texts = [b.cget("text") for _, _, b, _ in sell._shown]
    assert texts == ["1. 떡볶이\n3,000원", "2. 김밥\n2,500원", "3. 콜라\n1,000원",
                     "4. 사이다\n1,000원", "5. 세트 메뉴\n3,200~3,700원"]
    answers["group"] = (ids["김밥 세트"], (ids["김밥"], ids["사이다"]))
    sell._digit(type("E", (), {"widget": app.root})(), 5)      # the 5 key on the Sell screen
    sets, keys, below = calls["group"][-1]
    assert below is sell._shown[4][2]
    assert [(s["name"], s["price"], s["main"]) for s in sets] == \
        [("떡볶이 세트", 3700, ids["떡볶이"]), ("김밥 세트", 3200, ids["김밥"])]
    assert keys == {ids["떡볶이"]: 1, ids["김밥"]: 2, ids["콜라"]: 3, ids["사이다"]: 4}
    assert sets[0]["labels"] == {1: "음료 고르기"}
    ln = sell.cart.lines[0]
    assert (ln.name, ln.unit_price, ln.parts) == ("김밥 세트", 3200, [("김밥", 1), ("사이다", 1)])
    answers["group"] = None                                   # Esc adds nothing
    sell._digit(type("E", (), {"widget": app.root})(), 5)
    assert len(sell.cart.lines) == 1
    # switching it off shows each set as its own button again
    m.set_setting(app.conn, "group_sets", "0")
    app.mark_changed("products")
    assert [t.split("\n")[0] for t in (b.cget("text") for _, _, b, _ in sell._shown)][4:] == \
        ["5. [세트] 떡볶이 세트", "6. [세트] 김밥 세트"]


def test_real_set_group_window_keys(fest):
    """5 -> 1 (떡볶이) shows the final price; Enter waits for the drink;
    3 (콜라) + Enter puts it in the cart. Keys go straight to the window's
    key handler (no keyboard focus needed, so a CI desktop cannot hang it)."""
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    seen = {}

    class Key:
        def __init__(self, ch, keysym=None):
            self.char, self.keysym = ch, keysym or ch

    def texts(top):
        out = []

        def walk(w):
            for ch in w.winfo_children():
                if isinstance(ch, tk.Label):
                    out.append(ch.cget("text"))
                walk(ch)
        walk(top)
        return out

    def drive():
        top = [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
        try:
            top.key(Key("1"))
            seen["after_1"] = texts(top)
            top.ok()                                 # no drink yet -> stays open
            seen["open"] = top.winfo_exists()
            top.key(Key("", "KP_3"))                 # number pad with NumLock on
            seen["after_3"] = texts(top)
            top.ok()
        finally:
            if top.winfo_exists():                   # never leave the test waiting
                top.destroy()
    app.root.after(300, drive)
    sell.add(-1, sell._shown[4][2])
    assert "3,700원" in seen["after_1"]
    assert any("음료를 골라 주세요" in t for t in seen["after_1"])
    assert seen["open"]
    assert any(t.startswith("떡볶이 세트 = 떡볶이 + 콜라") for t in seen["after_3"])
    ln = sell.cart.lines[0]
    assert (ln.name, ln.unit_price, ln.choices) == ("떡볶이 세트", 3700, (ids["떡볶이"], ids["콜라"]))
    assert app.tabs["sell"].total_lbl.cget("text") == "3,700원"


def test_customer_screen_follows_the_cashier(fest, tmp_path):
    app, ids, calls, answers = fest
    from app.ui.customer import CustomerScreen
    from PIL import Image
    ads = tmp_path / "ads"
    ads.mkdir()
    Image.new("RGB", (800, 200), "red").save(ads / "a.png")
    (ads / "broken.jpg").write_bytes(b"not a photo")
    app.show_tab("settings")
    stt = app.tabs["settings"]
    stt.link_on.set(1)
    stt.toggle_link()
    assert app.link is not None and m.get_setting(app.conn, "link_on") == "1"
    code = app.link.code
    assert len(code) == 4 and stt.code_lbl.cget("text") == code
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    d = link.DisplayLink(code, ["127.0.0.1"], listen_port=47741, send_port=47740, use_broadcast=False, name="손님")
    assert d.start()
    screen = CustomerScreen(win, d, ads_folder=str(ads))
    try:
        end = time.time() + 6
        while not (d.connected() and app.link_displays()) and time.time() < end:
            pump(app.root, 0.05)
        assert d.connected() and app.link_displays() == [("127.0.0.1", "손님")]
        pump(app.root, 0.3)
        assert screen._mode == "idle" and "우리 가게" in screen.welcome.cget("text")
        app.update_link_label()
        assert "연결됨" in app.link_label.cget("text")
        sell = app.tabs["sell"]
        app.show_tab("sell")
        sell.cart.add(ids["떡볶이 세트"], choices=(ids["떡볶이"], ids["사이다"]))
        sell.cart.add(ids["콜라"])
        sell.render_cart()
        sell.received.set("100")       # 00 is added: 10,000원
        end = time.time() + 5
        while screen.money["change"].cget("text") != "5,300원" and time.time() < end:
            pump(app.root, 0.05)
        assert screen._mode == "cart" and screen.total_lbl.cget("text") == "4,700원"
        assert screen.money["change"].cget("text") == "5,300원"
        assert screen.money["received"].cget("text") == "10,000원"
        rows = [w.cget("text") for f in screen.rows.winfo_children()
                for w in ([f] if isinstance(f, tk.Label) else f.winfo_children())]
        assert "[세트] 떡볶이 세트" in rows and "    └ 떡볶이 + 사이다" in rows
        sell.checkout()
        end = time.time() + 5
        while screen._mode != "done" and time.time() < end:
            pump(app.root, 0.05)
        assert screen._mode == "done" and screen.done_change.cget("text") == "거스름돈 5,300원"
        assert screen.done_order.cget("text") == "01번"
        assert screen.done_money.cget("text") == "합계 4,700원   ·   받은 금액 10,000원"
        # the ad photo loads in the background; the broken file is skipped
        end = time.time() + 8
        while screen._ad_img is None and time.time() < end:
            pump(app.root, 0.05)
        assert screen._ad_img is not None
    finally:
        screen.close()
        win.destroy()


def test_customer_setup_checks_the_number(fest):
    app, ids, calls, answers = fest
    from app.ui import customer
    got = []
    win = tk.Toplevel(app.root)
    f = customer.CustomerSetup(win, lambda code, peers: got.append((code, peers)))
    f.code.set("12")
    f.submit()
    assert "4자리" in f.msg.cget("text") and not got
    f.code.set("2468")
    f.peer.set("192.168.137.300")
    f.submit()
    assert "192.168.137.1" in f.msg.cget("text") and not got
    f.peer.set("192.168.137.1")
    f.submit()
    assert got == [("2468", ["192.168.137.1"])]
    assert customer.load_settings() == {"code": "2468", "peer": "192.168.137.1"}
    win.destroy()


def test_login_offers_customer_screen(fest):
    app, ids, calls, answers = fest
    from app.ui.login import LoginFrame
    win = tk.Toplevel(app.root)
    hit = []
    lf = LoginFrame(win, app.conn, lambda: None, lambda: hit.append(1))
    btn = []

    def walk(w):
        for ch in w.winfo_children():
            if isinstance(ch, tk.Button) and "손님 화면" in ch.cget("text"):
                btn.append(ch)
            walk(ch)
    walk(lf)
    btn[0].invoke()
    assert hit == [1]
    win.destroy()


# ---------------------------------------------- Enter → 받을 금액 → Enter → sold

class Ev:
    def __init__(self, widget):
        self.widget = widget


def test_order_number():
    assert m.order_number("20261203-0007") == 7
    assert m.order_number("20261203-0123") == 123
    assert m.order_number("엉터리") == 0


def test_enter_twice_sells_with_hundreds(fest):
    """Pick 떡볶이 세트 (3,700원) + 사이다 (1,000원) → Enter shows 받을 금액,
    typing 6 (= 600원) is not enough, 60 = 6,000원 → Enter → 거스름돈 1,300원."""
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    app.show_tab("sell")
    root = app.root
    sell.cart.add(ids["떡볶이 세트"], choices=(ids["떡볶이"], ids["콜라"]))
    sell._digit(Ev(root), 4)                              # 4 = 사이다
    assert sell.cart.total == 4700 and sell.stage == "pick"
    sell._enter(Ev(root))                                  # 1st Enter
    assert sell.stage == "pay" and sell.total_title.cget("text") == "받을 금액"
    assert sell.checkout_btn.cget("text").startswith("판매 완료")
    assert not app.conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0]
    # number keys are money now (even if focus is not in the box), not products
    sell._digit(Ev(root), 6)
    assert sell.received.get() == "6" and len(sell.cart.lines) == 2
    assert sell.received_amount() == 600
    assert sell.change_lbl.cget("text") == "4,100원 모자람"
    sell._enter(Ev(root))                                  # not enough: nothing saved
    assert "4,100원 모자라요" in calls["warn"][-1] and sell.stage == "pay"
    assert not app.conn.execute("SELECT COUNT(*) FROM slips").fetchone()[0]
    sell._digit(Ev(root), 0)                               # 60 → 6,000원
    assert sell.received_amount() == 6000 and sell.change_lbl.cget("text") == "1,300원"
    st = sell.display_state()
    assert (st["stage"], st["total"], st["received"], st["change"]) == ("pay", 4700, 6000, 1300)
    sell._enter(Ev(root))                                  # 2nd Enter = sold
    slip = app.conn.execute("SELECT * FROM slips").fetchone()
    assert slip["total"] == 4700 and slip["slip_no"].endswith("-0001")
    msg = calls["info"][-1]
    assert msg.startswith("01번 주문서 번호가 맞는지 확인해주세요!")
    assert "받을" not in msg and "받은 돈 6,000원" in msg and "거스름돈 1,300원" in msg
    assert sell.stage == "pick" and sell.cart.is_empty() and sell.received.get() == ""
    assert sell.total_title.cget("text") == "합계"


def test_pay_step_esc_and_cart_change(fest):
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    app.show_tab("sell")
    root = app.root
    sell._enter(Ev(root))                                  # empty cart: nothing happens
    assert sell.stage == "pick"
    sell._digit(Ev(root), 2)                               # 김밥
    sell._enter(Ev(root))
    assert sell.stage == "pay"
    sell._escape(Ev(root))                                 # Esc = back, cart kept
    assert sell.stage == "pick" and len(sell.cart.lines) == 1
    sell._enter(Ev(root))
    sell.add(ids["콜라"])                               # cart changed → show new amount first
    assert sell.stage == "pick" and sell.cart.total == 3500
    sell._enter(Ev(root))
    assert sell.change_lbl.cget("text") == "비우면 딱 맞게"
    sell._enter(Ev(root))                                  # empty box = paid the exact amount
    msg = calls["info"][-1]
    assert msg.startswith("01번") and "받은 돈 3,500원" in msg and "거스름돈 0원" in msg
    # F12 / the yellow button do the same two steps
    sell.add(ids["사이다"])
    app.key_checkout()
    assert sell.stage == "pay"
    sell.pay.set("카드")
    sell.checkout_btn.invoke()
    assert calls["info"][-1].startswith("02번")
    assert [r["pay_method"] for r in app.conn.execute("SELECT pay_method FROM slips ORDER BY id")] == ["현금", "카드"]


def test_quick_cash_buttons_and_full_amount_mode(fest):
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    sell.add(ids["떡볶이"])
    sell.add(ids["사이다"])                                 # 4,000원
    sell.add_received(5000)
    assert sell.received.get() == "50" and sell.change_lbl.cget("text") == "1,000원"
    sell.exact_received()
    assert sell.received.get() == "40" and sell.received_amount() == 4000
    # settings: type the full amount instead
    st = app.tabs["settings"]
    app.show_tab("settings")
    assert st.hundreds.get() == 1
    st.hundreds.set(0)
    st.toggle_hundreds()
    assert m.get_setting(app.conn, "cash_hundreds") == "0"
    assert sell.hundreds is False and sell.received.get() == ""
    sell.received.set("4500")
    assert sell.received_amount() == 4500 and sell.change_lbl.cget("text") == "500원"
    sell.received.set("")
    sell.add_received(5000)
    assert sell.received.get() == "5,000"
    # reload (e.g. after a restart) keeps the choice
    app.mark_changed("products")
    app.show_tab("sell")
    assert sell.hundreds is False


def test_hundreds_rounds_odd_totals_up(fest):
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    pid = m.add_product(app.conn, "떡", 1250, "음식")
    sell.add(pid)
    sell.exact_received()
    assert sell.received.get() == "13" and sell.change_lbl.cget("text") == "50원"


def test_customer_screen_pay_step_and_order(fest, tmp_path):
    from app.ui.customer import CustomerScreen
    app, ids, calls, answers = fest
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    screen = CustomerScreen(win, link.DisplayLink("", (), listen_port=0, send_port=0,
                                                  use_broadcast=False), ads_folder=str(tmp_path))
    try:
        # the ad button is gone from the customer's screen
        texts = []

        def walk(w):
            for ch in w.winfo_children():
                if isinstance(ch, tk.Button):
                    texts.append(ch.cget("text"))
                walk(ch)
        walk(win)
        assert texts == []                     # touch locked: nothing to tap, keys only
        sell = app.tabs["sell"]
        sell.add(ids["김밥"])
        screen.apply(sell.display_state())
        assert screen._mode == "cart" and screen.total_title.cget("text") == "합계"
        sell.next_step()
        sell.received.set("30")
        screen.apply(sell.display_state())
        assert screen.total_title.cget("text") == "받을 금액"
        assert screen.total_lbl.cget("text") == "2,500원"
        assert screen.money["received"].cget("text") == "3,000원"
        assert screen.money["change"].cget("text") == "500원"
        sent = []
        app.push_display = sent.append
        app.link = type("FakeLink", (), {"update_tables": lambda self, *a, **k: None})()   # pretend the link is on
        try:
            sell.next_step()
        finally:
            app.link = None
        done = sent[-1]["done"]
        assert done["order"] == 1 and done["received"] == 3000 and done["change"] == 500
        screen.apply(sent[-1])
        pump(app.root, 0.1)
        assert screen._mode == "done"
        assert screen.done_order.cget("text") == "01번"
        assert screen.done_money.cget("text") == "합계 2,500원   ·   받은 금액 3,000원"
        assert screen.done_change.cget("text") == "거스름돈 500원"
    finally:
        screen.close()
        win.destroy()


def test_old_basic_ads_are_swapped_once_and_own_photos_stay(data_dir):
    """A folder from the earlier version: its 4 old basic ads go, the new ones come,
    the user's own photo stays; after that a deleted one never comes back."""
    from app.ui import customer
    folder = os.path.join(paths.data_dir(), "ads")
    os.makedirs(folder)
    for n in customer.OLD_BASIC_ADS + ("우리가게.jpg",):
        open(os.path.join(folder, n), "wb").close()
    customer.ads_dir()
    names = sorted(os.listdir(folder))
    assert not set(customer.OLD_BASIC_ADS) & set(names)
    assert "우리가게.jpg" in names
    assert os.path.exists(os.path.join(paths.data_dir(), customer.BASIC_MARK))
    assert [n for n in names if n.startswith("기본광고_")] == [f"기본광고_{i:02d}.jpg" for i in range(1, 6)]
    os.remove(os.path.join(folder, "기본광고_05.jpg"))
    customer.ads_dir()
    assert "기본광고_05.jpg" not in os.listdir(folder)
    # the installer copies the mark with the ads: deleting before the first start also sticks
    assert os.path.exists(paths.resource_path("assets", customer.BASIC_MARK))
    for n in os.listdir(folder):                           # "select all, delete" in the folder
        os.remove(os.path.join(folder, n))
    assert customer.list_ads(customer.ads_dir()) == []     # nothing comes back


def test_old_look_basic_ads_are_swapped_once(data_dir, tmp_path):
    """Untouched copies of the old-look basic ads get the new look once; a deleted
    one stays deleted and a shop's own picture with the same name is kept."""
    import hashlib
    from app.ui import customer
    folder = os.path.join(paths.data_dir(), "ads")
    os.makedirs(folder)
    open(os.path.join(paths.data_dir(), customer.BASIC_MARK), "w").close()   # an earlier version
    old_bytes = b"old look"
    monkey = dict(customer.OLD_LOOK_SHA1)
    try:
        customer.OLD_LOOK_SHA1.update({n: hashlib.sha1(old_bytes).hexdigest() for n in monkey})
        for n in ("기본광고_01.jpg", "기본광고_02.jpg"):
            with open(os.path.join(folder, n), "wb") as f:
                f.write(old_bytes)
        with open(os.path.join(folder, "기본광고_03.jpg"), "wb") as f:
            f.write(b"the shop's own picture")
        customer.ads_dir()
        new01 = open(paths.resource_path("assets", "ads", "기본광고_01.jpg"), "rb").read()
        assert open(os.path.join(folder, "기본광고_01.jpg"), "rb").read() == new01
        assert open(os.path.join(folder, "기본광고_03.jpg"), "rb").read() == b"the shop's own picture"
        assert not os.path.exists(os.path.join(folder, "기본광고_04.jpg"))     # deleted stays deleted
        assert os.path.exists(os.path.join(paths.data_dir(), customer.LOOK_MARK))
        with open(os.path.join(folder, "기본광고_02.jpg"), "wb") as f:      # once only
            f.write(old_bytes)
        customer.ads_dir()
        assert open(os.path.join(folder, "기본광고_02.jpg"), "rb").read() == old_bytes
    finally:
        customer.OLD_LOOK_SHA1.clear()
        customer.OLD_LOOK_SHA1.update(monkey)


def test_shop_ads_from_the_previous_version_stay(data_dir):
    """A laptop that already got the previous version's ads (the shop's own banners,
    mark ads_basic_v2.txt) keeps them as they are: no example ads are added."""
    from app.ui import customer
    folder = os.path.join(paths.data_dir(), "ads")
    os.makedirs(folder)
    for i in range(1, 10):
        open(os.path.join(folder, f"광고_{i:02d}.jpg"), "wb").close()
    open(os.path.join(paths.data_dir(), "ads_basic_v2.txt"), "w").close()
    customer.ads_dir()
    assert sorted(os.listdir(folder)) == [f"광고_{i:02d}.jpg" for i in range(1, 10)]
    assert os.path.exists(os.path.join(paths.data_dir(), customer.BASIC_MARK))


def test_customer_setup_has_ad_button(fest, monkeypatch, tmp_path):
    app, ids, calls, answers = fest
    from app.ui import customer
    src = tmp_path / "광고.png"
    from PIL import Image
    Image.new("RGB", (40, 20), "red").save(src)
    monkeypatch.setattr("app.ui.filepick.ask_open", lambda *a, **kw: (str(src),))
    win = tk.Toplevel(app.root)
    f = customer.CustomerSetup(win, lambda code, peers: None)
    try:
        assert f.ads_lbl.cget("text") == "광고 사진 5장"          # the basic ads are already in
        f.pick_ads()
        assert os.path.exists(os.path.join(customer.ads_dir(), "광고.png"))
        assert f.ads_lbl.cget("text") == "광고 사진 6장"
        assert f.msg.cget("text") == "사진 1장을 넣었어요!"
        opened = []
        monkeypatch.setattr(customer, "open_ads_folder", lambda: opened.append(1) or True)
        f.open_folder()
        assert opened == [1]
    finally:
        win.destroy()


def test_seller_sees_order_number(fest):
    """The cashier screen shows the same 주문 번호 as the customer screen."""
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    app.show_tab("sell")
    root = app.root
    assert (sell.order_title.cget("text"), sell.order_lbl.cget("text")) == ("주문 번호", "01번")
    sell._digit(Ev(root), 1)                               # 떡볶이 3,000원
    sell._enter(Ev(root))
    sell._digit(Ev(root), 3)                               # 받은 돈 35 → 3,500원
    sell._digit(Ev(root), 5)
    sell._enter(Ev(root))
    assert "01번 주문서 번호가 맞는지 확인해주세요!" in calls["info"][-1]
    # after the sale: the number just sold and its change stay on screen
    assert (sell.order_title.cget("text"), sell.order_lbl.cget("text")) == ("방금 판 주문", "01번")
    assert sell.change_lbl.cget("text") == "500원"
    sell._digit(Ev(root), 2)                               # next customer → next number
    assert (sell.order_title.cget("text"), sell.order_lbl.cget("text")) == ("주문 번호", "02번")
    assert sell.change_lbl.cget("text") == "-"


def test_empty_received_means_exact_on_customer_screen(fest, tmp_path):
    from app.ui.customer import CustomerScreen
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    app.show_tab("sell")
    pushed = []
    sell.push_display = lambda done=None: pushed.append(done)
    sell.add(ids["김밥"])
    sell.next_step()
    sell.next_step()                                       # nothing typed
    done = [d for d in pushed if d][-1]
    assert (done["order"], done["total"], done["received"], done["change"]) == (1, 2500, 2500, 0)
    win = tk.Toplevel(app.root)
    screen = CustomerScreen(win, link.DisplayLink("", (), listen_port=0, send_port=0,
                                                  use_broadcast=False), ads_folder=str(tmp_path))
    try:
        screen._show_done(done)
        assert screen.done_order.cget("text") == "01번"
        assert screen.done_change.cget("text") == "거스름돈 0원"
    finally:
        screen.close()
        win.destroy()


def test_basic_ads_are_copied_once_and_can_be_deleted(fest, tmp_path):
    """The basic ads go into data/ads the first time; deleted ones never come back."""
    from app.ui import customer
    from app.ui.customer import CustomerScreen, TEXT_AD
    app, ids, calls, answers = fest
    basic = customer.basic_ads()
    assert [os.path.basename(p) for p in basic] == [f"기본광고_{i:02d}.jpg" for i in range(1, 6)]
    from PIL import Image
    for p in basic:
        with Image.open(p) as im:
            assert (im.width, im.height) == (1340, 210)
    folder = os.path.join(paths.data_dir(), "ads")
    if os.path.isdir(folder):
        shutil.rmtree(folder)
    mark = os.path.join(paths.data_dir(), customer.BASIC_MARK)
    if os.path.exists(mark):
        os.remove(mark)
    assert customer.ads_dir() == folder
    assert sorted(customer.list_ads(folder)) == sorted(os.path.join(folder, os.path.basename(p)) for p in basic)
    os.remove(os.path.join(folder, "기본광고_01.jpg"))      # the user deletes one
    assert "기본광고_01.jpg" not in os.listdir(customer.ads_dir())       # it stays deleted
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    dl = link.DisplayLink("", (), listen_port=0, send_port=0, use_broadcast=False)
    screen = CustomerScreen(win, dl, ads_folder=folder)
    try:
        assert screen._ads == [TEXT_AD] + customer.list_ads(folder)     # only what is in the folder
        assert len(screen._ads) == 5                      # text ad + 4 pictures
        end = time.time() + 15                             # an ad picture really shows
        while screen._ad_img is None and time.time() < end:
            pump(app.root, 0.1)
        assert screen._ad_img is not None and screen.ad_lbl.cget("text") == ""
        # the strip takes the banner's shape: the photo fills it, no dark bars around it
        assert abs(screen._ad_ratio - 210 / 1340) < 0.01
        bw, bh = screen.ad_box.winfo_width(), screen.ad_box.winfo_height()
        iw, ih = screen._ad_img.width(), screen._ad_img.height()
        assert abs(iw - bw) <= 2 and abs(ih - bh) <= 3, (bw, bh, iw, ih)
    finally:
        screen.close()
        win.destroy()
    for n in os.listdir(folder):                           # all deleted: only the set-menu text
        os.remove(os.path.join(folder, n))
    win = tk.Toplevel(app.root)
    screen = CustomerScreen(win, link.DisplayLink("", (), listen_port=0, send_port=0, use_broadcast=False),
                            ads_folder=customer.ads_dir())
    try:
        assert screen._ads == [TEXT_AD]
    finally:
        screen.close()
        win.destroy()


def test_broken_ad_photo_is_skipped_quickly(fest, tmp_path):
    from app.ui.customer import CustomerScreen, TEXT_AD
    app, ids, calls, answers = fest
    (tmp_path / "broken.jpg").write_bytes(b"not a photo")
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    screen = CustomerScreen(win, link.DisplayLink("", (), listen_port=0, send_port=0, use_broadcast=False),
                            ads_folder=str(tmp_path))
    try:
        bad = str(tmp_path / "broken.jpg")
        assert screen._ads[:2] == [TEXT_AD, bad]
        end = time.time() + 5                  # first ad turn is after 0.5 s; no 10 s wait
        while bad in screen._ads and time.time() < end:
            pump(app.root, 0.05)
        assert bad not in screen._ads and screen._ads[0] == TEXT_AD
    finally:
        screen.close()
        win.destroy()


def test_customer_touch_is_locked(fest, tmp_path):
    """Taps on the customer's touch screen do nothing; the keyboard still works."""
    from app.ui import customer
    from app.ui.customer import CustomerScreen, NO_TOUCH
    app, ids, calls, answers = fest
    win = tk.Toplevel(app.root)
    win.geometry("1024x768+0+0")
    screen = CustomerScreen(win, link.DisplayLink("", (), listen_port=0, send_port=0, use_broadcast=False),
                            ads_folder=str(tmp_path))
    try:
        assert screen.touch_lock is True                   # on by default
        pump(app.root, 0.2)
        sell = app.tabs["sell"]
        sell.add(ids["김밥"])
        screen.apply(sell.display_state())                 # redrawn rows are locked too

        def all_widgets(w):
            yield w
            for ch in w.winfo_children():
                yield from all_widgets(ch)
        widgets = list(all_widgets(win))
        assert len(widgets) > 20 and all(w.bindtags()[0] == NO_TOUCH for w in widgets)
        hits = []
        win.bind("<Button-1>", lambda e: hits.append(e), add="+")
        screen.ad_lbl.event_generate("<Button-1>", x=5, y=5)
        screen.ad_lbl.event_generate("<ButtonRelease-1>", x=5, y=5)
        pump(app.root, 0.1)
        assert hits == []                                  # the tap never got through
        texts = [w.cget("text") for w in widgets if isinstance(w, tk.Label)]
        assert "F11 전체 화면 · Ctrl+Q 끝내기" in texts
        quit_calls = []
        screen.on_quit = lambda: quit_calls.append(1)
        win.focus_force()
        pump(app.root, 0.1)
        win.event_generate("<Control-q>")
        pump(app.root, 0.1)
        assert quit_calls == [1] and screen.closed
    finally:
        screen.close()
        win.destroy()
    # the setup page can turn it off; then the old buttons are back
    customer.save_settings(touch_lock=False)
    win = tk.Toplevel(app.root)
    screen = CustomerScreen(win, link.DisplayLink("", (), listen_port=0, send_port=0, use_broadcast=False),
                            ads_folder=str(tmp_path))
    try:
        btns = [w.cget("text") for w in screen.frame.winfo_children()[0].winfo_children()
                if isinstance(w, tk.Button)]
        assert "끝내기" in btns and NO_TOUCH not in screen.ad_lbl.bindtags()
        pump(app.root, 0.2)
        hits = []                                          # unlocked: the same tap does arrive
        win.bind("<Button-1>", lambda e: hits.append(e), add="+")
        screen.ad_lbl.event_generate("<Button-1>", x=5, y=5)
        pump(app.root, 0.1)
        assert len(hits) == 1
    finally:
        screen.close()
        win.destroy()
        customer.save_settings(touch_lock=True)


def test_setup_page_touch_checkbox(fest):
    from app.ui import customer
    app, ids, calls, answers = fest
    win = tk.Toplevel(app.root)
    f = customer.CustomerSetup(win, lambda code, peers: None)
    try:
        assert f.touch.get() == 1
        f.touch.set(0)
        f._save_touch()
        assert customer.touch_lock_on() is False
        f.touch.set(1)
        f._save_touch()
        assert customer.touch_lock_on() is True
    finally:
        win.destroy()


def test_pay_window_opens_on_enter(fest):
    """Enter after picking opens '받은 금액을 입력하세요'; the pad types money; Enter sells."""
    from app.ui.pay_dialog import PayDialog
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    app.show_tab("sell")
    root = app.root
    sell._digit(Ev(root), 1)                               # 떡볶이 3,000원
    sell._enter(Ev(root))
    d = sell.pay_dialog
    assert isinstance(d, PayDialog) and d.winfo_exists() and sell.stage == "pay"
    texts = []

    def walk(w):
        for ch in w.winfo_children():
            if isinstance(ch, (tk.Label, tk.Button)):
                texts.append(ch.cget("text"))
            walk(ch)
    walk(d)
    assert "받은 금액을 입력하세요" in texts and "판매 완료 (Enter)" in texts
    assert d.total_lbl.cget("text") == "3,000원"
    assert d.change_lbl.cget("text") == "0원 (딱 맞게)"
    d.press("2")                                           # touch pad: 2 → 200원, not enough
    assert sell.received.get() == "2" and d.change_lbl.cget("text") == "2,800원 모자람"
    d.done()
    assert calls["warn"][-1] == "받은 돈이 2,800원 모자라요." and d.winfo_exists()
    d.press("←")
    d.press("3")
    d.press("5")                                           # 35 → 3,500원
    assert d.change_lbl.cget("text") == "500원"
    assert sell.display_state()["received"] == 3500        # customer screen sees it too
    d.entry.focus_force()
    pump(root, 0.2)
    assert d.focus_get() is d.entry                        # typing goes into the money box
    d.entry.event_generate("<Escape>")                     # Esc = back to picking
    pump(root, 0.1)
    assert sell.stage == "pick" and sell.pay_dialog is None and not d.winfo_exists()
    sell._enter(Ev(root))                                  # open again: typed money kept
    d = sell.pay_dialog
    assert sell.received.get() == "35"
    d.done()                                               # sold
    assert not d.winfo_exists() and sell.pay_dialog is None and sell.cart.is_empty()
    assert "01번 주문서 번호가 맞는지 확인해주세요!" in calls["info"][-1]
    assert "거스름돈 500원" in calls["info"][-1]
    # card: the same window opens, without the money box; switch method inside it
    sell._digit(Ev(root), 2)
    sell._enter(Ev(root))
    d = sell.pay_dialog
    assert d.cash_part.winfo_manager() == "pack" and d.other_part.winfo_manager() == ""
    sell.pay.set("카드")
    d.on_method()
    assert d.cash_part.winfo_manager() == "" and d.other_lbl.cget("text") == "카드로 받아요"
    d.update_idletasks()
    assert d.winfo_reqheight() <= 600                      # fits an 800x600 screen
    d.done()
    assert sell.cart.is_empty() and "02번" in calls["info"][-1] and "거스름돈" not in calls["info"][-1]
    slip = app.conn.execute("SELECT pay_method FROM slips ORDER BY id DESC").fetchone()
    assert slip["pay_method"] == "카드"


def test_sale_notice_closes_by_itself_after_2_seconds(data_dir):
    """The 'NN번 주문서 번호…' notice disappears on its own and never takes the keyboard."""
    from app.ui import dialogs, retro
    root = new_tk_root()
    retro.init(root)
    root.geometry("800x600+0+0")
    try:
        pump(root, 0.2)
        assert dialogs.NOTICE_MS == 2000
        f = dialogs.toast("07번 주문서 번호가 맞는지 확인해주세요!\n\n합계 3,500원", root, ms=300)
        pump(root, 0.1)
        assert f.winfo_ismapped() and root._toast is f
        shown = [w.cget("text") for box in f.winfo_children() for w in (box, *box.winfo_children())
                 if isinstance(w, tk.Label) and w.cget("text")]
        assert shown[0] == "07번 주문서 번호가 맞는지 확인해주세요!"      # first line, big
        assert root.grab_current() is None                # nothing waits for a click
        pump(root, 0.5)
        assert not f.winfo_exists() and root._toast is None
        g = dialogs.toast("08번", root, ms=5000)          # a new notice replaces the old one;
        h = dialogs.toast("09번", root, ms=5000)          # a click closes it early
        assert not g.winfo_exists()
        pump(root, 0.1)
        h.event_generate("<Button-1>", x=5, y=5)
        pump(root, 0.1)
        assert not h.winfo_exists()
    finally:
        root.destroy()


def test_order_strip_goes_back_after_sale(fest, monkeypatch):
    from app.ui import dialogs
    app, ids, calls, answers = fest
    monkeypatch.setattr(dialogs, "NOTICE_MS", 200)
    sell = app.tabs["sell"]
    sell.add(ids["콜라"])
    sell.enter_pay()
    pump(app.root, 0.1)
    sell.checkout()
    assert sell.order_title.cget("text") == "방금 판 주문" and sell.order_lbl.cget("text") == "01번"
    pump(app.root, 0.5)
    assert sell.order_title.cget("text") == "주문 번호" and sell.order_lbl.cget("text") == "02번"
    assert sell.change_lbl.cget("text") == "-"


def test_discount_on_sell_screen_and_pay_window(fest, monkeypatch):
    from app.ui import discount_dialog
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    sell.add(ids["떡볶이"])
    sell.add(ids["떡볶이"])                                     # 6,000
    answer = {"v": ("pct", 10)}
    monkeypatch.setattr(discount_dialog, "ask_discount", lambda parent, sub, cur=None: answer["v"])
    sell.ask_discount()
    assert sell.cart.total == 5400 and sell.total_lbl.cget("text") == "5,400원"
    assert sell.tv.item("D", "values")[0] == "10% 할인" and sell.tv.item("D", "values")[3] == "−600"
    st = sell.display_state()
    assert st["total"] == 5400 and st["discount"] == 600 and st["discount_text"] == "10% 할인"
    sell.enter_pay()
    pump(app.root, 0.1)
    assert "10% 할인" in sell.pay_dialog.disc_lbl.cget("text")
    answer["v"] = ("won", 1000)                                   # change it from the pay window
    sell.ask_discount()
    pump(app.root, 0.1)
    assert sell.stage == "pay" and sell.pay_dialog is not None and sell.cart.total == 5000
    assert sell.pay_dialog.total_lbl.cget("text") == "5,000원"
    sell.checkout()
    slip = m.get_slip(app.conn, 1)
    assert slip["discount"] == 1000 and slip["total"] == 5000
    assert "합계 5,000원" in calls["info"][-1]
    answer["v"] = discount_dialog.REMOVE                           # empty cart: nothing happens
    sell.ask_discount()
    assert sell.cart.discount_spec is None


def test_discount_window_itself(fest):
    from app.ui.discount_dialog import DiscountDialog, REMOVE
    app, ids, calls, answers = fest
    d = DiscountDialog(app.root, 5000)
    d.kind.set("pct")
    d.value.set("10")
    d.refresh()
    assert d.after_lbl.cget("text") == "4,500원" and "−500원" in d.cut_lbl.cget("text")
    d.value.set("abc")
    assert "숫자만" in d.note.cget("text")
    d.kind.set("won")
    d.value.set("6000")
    d.refresh()
    assert "클 수 없어요" in d.note.cget("text")
    d.ok()
    assert d.winfo_exists() and d.result is None                   # stays open with the reason
    d.pick(("won", 500))
    d.ok()
    assert d.result == ("won", 500) and not d.winfo_exists()
    d = DiscountDialog(app.root, 5000, current=("pct", 20))
    assert d.value.get() == "20" and d.kind.get() == "pct"
    d.remove()
    assert d.result == REMOVE


def test_refund_from_slips_tab(fest, monkeypatch):
    from app.ui import dialogs, refund_dialog
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    sell.add(ids["콜라"])
    sell.add(ids["콜라"])
    sell.add(ids["사이다"])                                       # 1,000×2 + 1,000
    sell.enter_pay()
    sell.checkout()
    app.show_tab("slips")
    slips = app.tabs["slips"]
    pump(app.root, 0.1)
    slips.tv.selection_set("0")
    slips.show_items()
    monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: "pass1234")
    items = m.get_slip_items(app.conn, 1)
    mango = [it for it in items if it["product_name"] == "콜라"][0]
    monkeypatch.setattr(refund_dialog, "ask_refund", lambda parent, slip, its: {mango["id"]: 1})
    slips.refund_slip()
    assert "1,000원을 돌려 주세요" in calls["info"][-1]
    assert slips.tv.item("0", "values")[4] == "일부 환불 (−1,000)"
    assert slips.tv.selection() == ("0",)                          # still the same slip
    texts = [slips.itv.item(i, "values")[0] for i in slips.itv.get_children()]
    assert any("환불 1개" in t for t in texts) and any(t.startswith("↩ 환불") for t in texts)
    assert "2,000원" in slips.count_lbl.cget("text")               # 3,000 - 1,000
    monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: "wrong")
    slips.refund_slip()
    assert calls["warn"][-1] == "비밀번호가 맞지 않아요."


def test_refund_window_itself(fest):
    from app.ui.refund_dialog import RefundDialog
    app, ids, calls, answers = fest
    sid, _, _ = m.save_slip(app.conn, [(ids["콜라"], 3), (ids["떡볶이"], 1)])
    slip = m.get_slip(app.conn, sid)
    items = m.get_slip_items(app.conn, sid)
    d = RefundDialog(app.root, slip, items)
    a, b = d.items
    assert d.total() == 0
    d.ok()
    assert d.winfo_exists() and "1개 이상" in d.note.cget("text")
    d.step(a, 1)
    d.step(a, 1)
    d.step(b, -1)                                                  # never below 0
    assert d.qty[b["id"]].get() == 0 and d.total() == 2000
    assert d.total_lbl.cget("text") == "2,000원"
    d.all()
    assert d.total() == 3000 + 3000
    for _ in range(5):
        d.step(a, 1)                                               # never above what is left
    assert d.qty[a["id"]].get() == 3
    d.ok()
    assert d.result == {a["id"]: 3, b["id"]: 1}


def test_pay_window_fits_a_768_pixel_high_screen(fest):
    """Touch laptops often have 1366x768 screens (about 728 px above the taskbar):
    the whole pay window, including 판매 완료, must fit. (Run on Windows in CI too,
    where the fonts are taller.)"""
    app, ids, calls, answers = fest
    sell = app.tabs["sell"]
    app.show_tab("sell")
    root = app.root
    sell._digit(Ev(root), 1)
    sell._enter(Ev(root))
    d = sell.pay_dialog
    d.update_idletasks()
    assert d.winfo_reqheight() <= 728 - 40, d.winfo_reqheight()
    assert d.winfo_reqwidth() <= 1024
    # opened in the middle of the main window, not in a corner of the screen
    for _ in range(5):
        root.update()
    mid_d = d.winfo_rootx() + d.winfo_width() // 2
    mid_r = root.winfo_rootx() + root.winfo_width() // 2
    if d.winfo_width() < root.winfo_width():
        assert abs(mid_d - mid_r) <= 40, (d.winfo_rootx(), d.winfo_width(), root.winfo_rootx(), root.winfo_width())
    sell.back_to_pick()


def test_payment_methods_can_be_turned_off(fest):
    """설정 → 받는 계산 방법: a cash-only booth turns 카드 / 계좌이체 off."""
    app, ids, calls, answers = fest
    conn = app.conn
    assert m.pay_methods(conn) == ("현금", "카드", "계좌이체")
    with pytest.raises(m.UserError):
        m.set_pay_methods(conn, [])                        # at least one stays on
    settings = app.tabs["settings"]
    app.show_tab("settings")
    settings.pay_on["카드"].set(0)
    settings.pay_on["계좌이체"].set(0)
    settings.save_pay()
    assert m.pay_methods(conn) == ("현금",)
    settings.pay_on["현금"].set(0)                          # all off: refused, 현금 comes back
    settings.save_pay()
    assert "하나 이상" in calls["warn"][-1] and settings.pay_on["현금"].get() == 1
    assert m.pay_methods(conn) == ("현금",)
    sell = app.tabs["sell"]
    app.show_tab("sell")
    shown = [mth for mth, r in sell.pay_radios.items() if r.winfo_manager()]
    assert shown == ["현금"]
    root = app.root
    sell._digit(Ev(root), 1)
    sell._enter(Ev(root))
    d = sell.pay_dialog
    radios = []

    def walk(w):
        for ch in w.winfo_children():
            if isinstance(ch, tk.Radiobutton):
                radios.append(ch.cget("text"))
            walk(ch)
    walk(d)
    assert radios == ["현금"]
    d.done()
    assert conn.execute("SELECT pay_method FROM slips ORDER BY id DESC LIMIT 1").fetchone()[0] == "현금"
    # card only: the sell screen starts on 카드
    m.set_pay_methods(conn, ["카드"])
    app.mark_changed("settings")
    app.show_tab("sell")
    assert sell.pay.get() == "카드"
    assert [mth for mth, r in sell.pay_radios.items() if r.winfo_manager()] == ["카드"]
    m.set_pay_methods(conn, m.PAY_METHODS)
    app.mark_changed("settings")
