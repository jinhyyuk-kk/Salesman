"""Screenshot mode: demo data in a throwaway data dir, real windows, one PNG per screen.

Used by ``main.py --screenshot`` (Windows runner) and ``tools/screenshot.py``
(Linux, under xvfb-run). Never opens message boxes.
"""
from __future__ import annotations

import datetime as _dt
import os
import time
import tkinter as tk

from .. import db, demo, models, paths

ALL_SHOTS = ("01_sell", "02_sell_set", "03_sets", "04_import", "05_report", "07_login", "08_small")
EXTRA_SHOTS = ("09_products", "10_slips", "11_settings", "12_set_menu", "13_categories")
FESTIVAL_SHOTS = ("14_festival_sell", "15_set_group", "16_customer", "17_customer_idle",
                  "18_customer_done", "19_link_settings", "20_customer_setup",
                  "21_message_box", "22_file_picker", "23_schedule", "24_festival_notice",
                  "25_discount", "26_refund", "27_tables", "28_table_manager",
                  "29_kitchen_alert", "30_table_character", "34_devices", "35_device_standby", "36_leaderboard",
                  "44_kitchen_screen", "45_cashier_stock_alert")


def _settle(root, secs=0.8):
    try:  # park the mouse pointer in a corner so no button shows its hover colour
        root.event_generate("<Motion>", warp=True, x=2, y=2)
    except tk.TclError:
        pass
    end = time.time() + secs
    while time.time() < end:
        root.update()
        time.sleep(0.03)


def grab(win, path):
    from PIL import ImageGrab
    win.update_idletasks()
    win.update()
    x, y = win.winfo_rootx(), win.winfo_rooty()
    w, h = win.winfo_width(), win.winfo_height()
    im = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    im.convert("RGB").save(path, optimize=True)
    return im


def grab_union(wins, path):
    """One picture of several windows (e.g. a dialog that hangs below the main window)."""
    from PIL import ImageGrab
    for w in wins:
        w.update_idletasks()
        w.update()
    x0 = min(w.winfo_rootx() for w in wins)
    y0 = min(w.winfo_rooty() for w in wins)
    x1 = max(w.winfo_rootx() + w.winfo_width() for w in wins)
    y1 = max(w.winfo_rooty() + w.winfo_height() for w in wins)
    im = ImageGrab.grab(bbox=(x0, y0, x1, y1), all_screens=True)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    im.convert("RGB").save(path, optimize=True)
    return im


def _fresh_db():
    p = paths.db_path()
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(p + suffix):
            os.remove(p + suffix)
    conn = db.connect()
    ids = demo.seed_products(conn)
    demo.seed_slips(conn, ids, n=80, days=25)
    models.set_password(conn, "demo1234")
    return conn, ids


def _make_bad_import(path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "상품"
    ws.append(["상품명", "가격", "분류", "빠른버튼(O/X)"])
    for row in (["바나나우유", 1300, "음료", "O"], ["콜라", 1800, "음료", "O"], ["새우과자", "천원", "과자", "O"],
                [None, 900, "과자", "O"], ["딸기우유", "1,300원", "음료", "X"]):
        ws.append(row)
    ws2 = wb.create_sheet("세트")
    ws2.append(["세트이름", "세트가격", "구성상품"])
    ws2.append(["우유세트", 2400, "바나나우유, 딸기우유"])
    ws2.append(["간식세트", 3000, "감자칩, 콜나/사이다"])          # typo: 콜나 -> 콜라
    ws2.append(["점심세트", 5000, "김밥, 떡볶기, 생수"])           # typo: 떡볶기 -> 떡볶이
    wb.save(path)


def run(out_dir: str, only=None) -> int:
    from . import retro
    from .login import LoginFrame
    from .main_window import App, fit_to_screen, set_icon
    from .. import importer, plugins, report

    plugins.unlock_all_for_demo()       # demo data: show every screen (plugins too)
    wanted = set(only or ALL_SHOTS + EXTRA_SHOTS + FESTIVAL_SHOTS)
    conn, ids = _fresh_db()
    os.makedirs(out_dir, exist_ok=True)
    root = tk.Tk()
    root.minsize(800, 600)
    fit_to_screen(root)        # same start-up sizing as the real app
    retro.init(root)
    set_icon(root)
    done = []

    def out(name):
        return os.path.join(out_dir, name + ".png")

    if "07_login" in wanted:
        lf = LoginFrame(root, conn, lambda: None, lambda: None, lambda: None)   # 손님 화면 / 테이블 관리 buttons
        _settle(root, 1.0)
        grab(root, out("07_login"))
        done.append("07_login")
        lf.destroy()

    app = App(root, conn)
    sell = app.tabs["sell"]
    _settle(root, 1.0)
    if "01_sell" in wanted:
        grab(root, out("01_sell"))
        done.append("01_sell")
    if "12_set_menu" in wanted:
        # click 버거세트 -> the menu picker opens under the button; pick 사이다
        btn = next(b for pid, _, b, _ in sell.buttons if pid == ids["버거세트"])

        def shoot():
            top = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            radios = []

            def walk(w):
                for ch in w.winfo_children():
                    if isinstance(ch, tk.Radiobutton):
                        radios.append(ch)
                    walk(ch)
            walk(top)
            if len(radios) > 1:
                radios[1].invoke()
            _settle(root, 0.8)
            grab(root, out("12_set_menu"))
            done.append("12_set_menu")
            top.ok()                    # = Enter, without needing keyboard focus
        root.after(600, shoot)
        sell.add(ids["버거세트"], btn)
        _settle(root, 0.3)
    if "02_sell_set" in wanted:
        sell.cart.clear()
        sell.cart.add(ids["버거세트"], choices=(ids["버거"], ids["사이다"]))
        sell.cart.add(ids["콜라"])
        sell.cart.add(ids["콜라"])
        sell.cart.add(ids["분식세트"])
        sell.render_cart(select=2)
        sell.received.set("200")        # 00 is added: 20,000원
        _settle(root)
        grab(root, out("02_sell_set"))
        done.append("02_sell_set")
    if "09_products" in wanted:
        app.show_tab("products")
        prod = app.tabs["products"]
        prod.show_page("normal")
        prod.ptv.selection_set("0")
        _settle(root)
        grab(root, out("09_products"))
        done.append("09_products")
    if "03_sets" in wanted:
        app.show_tab("products")
        prod = app.tabs["products"]
        prod.show_page("set")
        prod.stv.selection_set("0")
        _settle(root)
        grab(root, out("03_sets"))
        done.append("03_sets")
    if "13_categories" in wanted:
        app.show_tab("products")
        prod = app.tabs["products"]
        prod.show_page("cat")
        prod.cattv.selection_set("0")
        prod._on_cat_select()
        _settle(root)
        grab(root, out("13_categories"))
        done.append("13_categories")
    if "04_import" in wanted:
        from .tab_products import ImportPreview
        bad = os.path.join(paths.data_dir(), "demo_import.xlsx")
        _make_bad_import(bad)
        plan = importer.read_file(bad, conn)
        win = ImportPreview(app.tabs["products"], plan, os.path.basename(bad))
        win.geometry("900x560+60+100")
        win.select_row("간식세트")        # shows the '혹시 콜라 인가요?' guidance in full
        _settle(root, 1.0)
        grab(win, out("04_import"))
        done.append("04_import")
        win.destroy()
    if "10_slips" in wanted:
        app.show_tab("slips")
        st = app.tabs["slips"]
        last = conn.execute("SELECT substr(MAX(created_at), 1, 10) FROM slips WHERE canceled = 0").fetchone()[0]
        st.set_day(_dt.date.fromisoformat(last) if last else _dt.date.today())   # newest day with sales
        if st.slip_ids:
            st.tv.selection_set("0")
        _settle(root)
        grab(root, out("10_slips"))
        done.append("10_slips")
    if "05_report" in wanted:
        app.show_tab("report")
        rt = app.tabs["report"]
        rt.set_period(*report.this_month())
        end = time.time() + 10
        while rt.data is None and time.time() < end:
            root.update()
            time.sleep(0.05)
        _settle(root)
        grab(root, out("05_report"))
        done.append("05_report")
    if "11_settings" in wanted:
        app.show_tab("settings")
        _settle(root)
        grab(root, out("11_settings"))
        done.append("11_settings")
    if "08_small" in wanted:
        app.show_tab("sell")
        try:
            root.state("normal")
        except tk.TclError:
            pass
        root.geometry("800x600+0+0")
        _settle(root, 1.2)
        grab(root, out("08_small"))
        done.append("08_small")

    app.stop_timers()
    root.destroy()
    conn.close()
    if wanted & set(FESTIVAL_SHOTS):
        done += run_festival(out_dir, wanted)
    with open(os.path.join(out_dir, "shots.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(done) + "\n")
    return 0


def show_builtin_ad(screen):
    """Put the first basic ad on the customer screen right now (for the screenshot)."""
    from PIL import Image, ImageTk
    from .customer import basic_ads
    ads = basic_ads()
    if not ads or screen._ad_size[0] <= 0:
        return
    with Image.open(ads[0]) as im:
        im = im.convert("RGB")
        im.thumbnail(screen._ad_size, Image.LANCZOS)
        screen._show_photo(ImageTk.PhotoImage(im))


def run_festival(out_dir: str, wanted) -> list[str]:
    """The festival menu (우리 가게) on the cashier laptop and the customer
    screen of the second laptop, linked over the network (here: loopback)."""
    from . import retro
    from .customer import CustomerScreen
    from .main_window import App, fit_to_screen, set_icon
    from .. import link, presets

    done = []
    data = paths.data_dir()
    p = os.path.join(data, "festival.db")
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(p + suffix):
            os.remove(p + suffix)
    conn = db.connect(p)
    presets.apply_festival_menu(conn)
    models.set_password(conn, "demo1234")
    models.set_setting(conn, "link_on", "1")
    models.set_setting(conn, "link_code", "2222")
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM products")}
    link.CASHIER_PORT, link.DISPLAY_PORT, link.TABLE_PORT = 47681, 47682, 47683   # never clash with a real copy

    root = tk.Tk()
    root.minsize(800, 600)
    fit_to_screen(root)
    retro.init(root)
    set_icon(root)
    app = App(root, conn)
    sell = app.tabs["sell"]

    # the second laptop's window (same process here, real network code)
    cwin = tk.Toplevel(root)
    cwin.title("손님 화면 - 매출 전표기")
    cwin.geometry(f"{root.winfo_width() or 1024}x{root.winfo_height() or 768}+0+0")
    from .customer import ads_dir
    ads = ads_dir()                              # made now: the basic ads are copied in
    dlink = link.DisplayLink("2222", ["127.0.0.1"], listen_port=link.DISPLAY_PORT,
                             send_port=link.CASHIER_PORT, use_broadcast=False, name="손님노트북")
    dlink.start()
    screen = CustomerScreen(cwin, dlink, ads_folder=ads, touch_lock=True)
    cwin.withdraw()

    def out(name):
        return os.path.join(out_dir, name + ".png")

    def wait_for(cond, secs=6):
        end = time.time() + secs
        while not cond() and time.time() < end:
            root.update()
            time.sleep(0.03)

    def show_customer():
        cwin.deiconify()
        cwin.geometry(f"{root.winfo_width()}x{root.winfo_height()}+{root.winfo_x()}+{root.winfo_y()}")
        cwin.lift()
        _settle(root, 0.5)

    _settle(root, 1.0)
    wait_for(lambda: app.link_displays() and dlink.connected())

    if "17_customer_idle" in wanted:
        show_customer()
        wait_for(lambda: screen._ad_img is not None, 8)      # first ad photo on screen
        _settle(root, 0.8)
        show_builtin_ad(screen)                              # a basic ad that comes with the app
        _settle(root, 0.3)
        grab(cwin, out("17_customer_idle"))
        done.append("17_customer_idle")
        cwin.withdraw()

    if "15_set_group" in wanted:
        btn = next(b for pid, _, b, _ in sell.buttons if pid == -1)

        def shoot():
            top = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not cwin][-1]
            # same as pressing 1 (떡볶이) then 3 (콜라); called directly so a
            # window without keyboard focus (CI desktop) can never hang here
            top.pick_set(ids["떡볶이 세트"])
            _settle(root, 0.2)
            top.pick_option(1, ids["콜라"])
            _settle(root, 0.6)
            grab_union((root, top), out("15_set_group"))
            done.append("15_set_group")
            top.ok()
        root.after(700, shoot)
        sell.add(-1, btn)
        _settle(root, 0.3)

    if not sell.cart.lines:     # (the set picked above is already in the cart)
        sell.cart.add(ids["떡볶이 세트"], choices=(ids["떡볶이"], ids["콜라"]))
    sell.cart.add(ids["김밥 세트"], choices=(ids["김밥"], ids["사이다"]))
    sell.cart.add(ids["콜라"])
    sell.render_cart(select=2)
    sell.enter_pay()                # 1st Enter: 받을 금액
    sell.received.set("100")        # typed "100" + 00 = 10,000원
    wait_for(lambda: (dlink.latest() or (0, {}))[1].get("received") == 10000)

    if "14_festival_sell" in wanted:
        _settle(root, 0.6)
        grab(root, out("14_festival_sell"))
        done.append("14_festival_sell")
    if "16_customer" in wanted:
        show_customer()
        _settle(root, 0.6)
        grab(cwin, out("16_customer"))
        done.append("16_customer")
        cwin.withdraw()
    if "18_customer_done" in wanted:
        from . import dialogs
        real_info = dialogs.info
        dialogs.info = lambda msg, parent=None: None      # no message box in screenshot mode
        try:
            sell.checkout()
        finally:
            dialogs.info = real_info
        wait_for(lambda: screen._mode == "done")
        show_customer()
        _settle(root, 0.6)
        grab(cwin, out("18_customer_done"))
        done.append("18_customer_done")
        cwin.withdraw()
    if "19_link_settings" in wanted:
        app.show_tab("settings")
        _settle(root, 2.5)
        app.tabs["settings"].update_link_info()
        _settle(root, 0.3)
        grab(root, out("19_link_settings"))
        done.append("19_link_settings")

    if "20_customer_setup" in wanted:
        from .customer import CustomerSetup
        swin = tk.Toplevel(root)
        swin.title("손님 화면 - 매출 전표기")
        swin.configure(bg=retro.BG)
        swin.geometry(f"{root.winfo_width()}x{root.winfo_height()}+{root.winfo_x()}+{root.winfo_y()}")
        f = CustomerSetup(swin, lambda code, peers: None, on_back=lambda: None)
        f.code.set("2222")
        f.focus_set()
        _settle(root, 0.8)
        grab(swin, out("20_customer_setup"))
        done.append("20_customer_setup")
        swin.destroy()

    # the app's own dialog windows (no Windows message boxes)
    def shoot_modal(name, opener, closer):
        """Open a modal window, take its picture together with the main window, close it."""
        def later():
            tops = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)
                    and w is not cwin and w.winfo_viewable()]
            if tops:
                _settle(root, 0.6)
                grab(root, out(name))
                done.append(name)
                closer(tops[-1])
        root.after(700, later)
        opener()

    if any(n in wanted for n in ("21_message_box", "22_file_picker", "23_schedule")):
        app.show_tab("sell")
        _settle(root, 0.3)
    if "21_message_box" in wanted:
        from . import dialogs
        shoot_modal("21_message_box", lambda: dialogs.yesno("정말 지울까요?\n장바구니의 상품이 모두 빠져요.", root),
                    lambda d: d.buttons["아니요"].invoke())
    if "22_file_picker" in wanted:
        from . import filepick
        pics = os.path.join(data, "보고서 저장")
        os.makedirs(os.path.join(pics, "지난 행사"), exist_ok=True)
        for n in ("우리 가게_매출보고서_20261203.xlsx", "우리 가게_매출보고서_20261204.xlsx"):
            with open(os.path.join(pics, n), "wb") as f:
                f.write(b"x" * 20000)
        shoot_modal("22_file_picker",
                    lambda: filepick.ask_save(root, "매출 보고서 저장", "우리 가게_매출보고서_20261205.xlsx",
                                              ".xlsx", "엑셀 파일", initialdir=pics),
                    lambda d: d.cancel())
    if "23_schedule" in wanted:
        from .. import autostart
        from .autostart_ui import ScheduleDialog
        autostart.save({"on": True, "days": ["2026-12-20", "2026-12-21"], "mode": "cashier"})
        shoot_modal("23_schedule", lambda: ScheduleDialog(root).run(), lambda d: d.cancel())
    if "25_discount" in wanted:
        from .discount_dialog import DiscountDialog
        sell.back_to_pick(push=False)          # no pay window left open from the shots above
        app.show_tab("sell")
        sell.cart.clear()
        sell.cart.add(ids["떡볶이"], 2)
        sell.cart.add(ids["콜라"])
        sell.cart.set_discount(("pct", 10))
        sell.render_cart()
        _settle(root, 0.3)
        shoot_modal("25_discount", lambda: DiscountDialog(root, sell.cart.subtotal, sell.cart.discount_spec).run(),
                    lambda d: d.cancel())
        sell.cart.clear()
        sell.render_cart()
    if "26_refund" in wanted:
        from .refund_dialog import RefundDialog
        sell.back_to_pick(push=False)
        sid, _, _ = models.save_slip(conn, [(ids["콜라"], 2), (ids["떡볶이"], 1)])
        app.mark_changed("slips")
        app.show_tab("slips")
        slips = app.tabs["slips"]
        slips.reload()
        slips.select_slip(sid)
        _settle(root, 0.3)

        def open_refund():
            d = RefundDialog(root, models.get_slip(conn, sid), models.get_slip_items(conn, sid))
            d.step(d.items[0], 1)
            d.run()
        shoot_modal("26_refund", open_refund, lambda d: d.cancel())
        app.show_tab("sell")
    table_shots = ("27_tables", "28_table_manager", "29_kitchen_alert", "30_table_character")
    if any(n in wanted for n in table_shots):
        from .. import table_chars, tables
        sell.back_to_pick(push=False)
        app.show_tab("sell")
        tables.set_on(conn, True)
        # demo pictures: the app's own 전표콩 and logo (users put in their own pictures)
        for i, (asset, label) in enumerate((("mascot.png", "전표콩"), ("mascot_cheer.png", "신난 전표콩"),
                                            ("logo.png", "로고"))):
            name = table_chars.add(paths.resource_path("assets", asset))
            table_chars.rename(conn, name, label)
            for no in (i + 1, i + 4):
                table_chars.assign(conn, no, name)
        egg, ham = ids["떡볶이 세트"], ids["김밥 세트"]
        orders = ([(egg, 1, (ids["떡볶이"], ids["콜라"]))], [(ids["김밥"], 2), (ids["사이다"], 2)],
                  [(ham, 1, (ids["김밥"], ids["사이다"])), (ids["콜라"], 1)], [(ids["사이다"], 1)],
                  [(ids["떡볶이"], 1), (ids["콜라"], 1)])
        for lines in orders:
            models.save_slip(conn, lines, table_no=tables.next_free(conn))
        tables.free(conn, 2)                    # guests at table 2 have left
        app.mark_changed("slips")
        app.restart_link()
        app.tables_changed()
        _settle(root, 0.3)
    if "27_tables" in wanted:
        shoot_modal("27_tables", app.key_tables, lambda d: d.cancel())
    if "28_table_manager" in wanted:
        from .table_ui import ManagerScreen
        mwin = tk.Toplevel(root)
        mwin.title("테이블 관리 - 매출 전표기")
        mwin.configure(bg=retro.BG)
        mwin.geometry(f"{root.winfo_width()}x{root.winfo_height()}+{root.winfo_x()}+{root.winfo_y()}")
        tlink = link.TableLink("2222", ["127.0.0.1"], listen_port=link.TABLE_PORT,
                               send_port=link.CASHIER_PORT, use_broadcast=False, name="테이블노트북")
        tlink.start()
        mscreen = ManagerScreen(mwin, tlink)
        wait_for(tlink.connected)
        wait_for(lambda: all(t[5] == "" or tlink.picture(t[5]) for t in tlink.latest()[1]), 15)
        _settle(root, 1.0)
        grab(mwin, out("28_table_manager"))
        done.append("28_table_manager")
        mscreen.close()
        mwin.destroy()
    if "29_kitchen_alert" in wanted:
        from .table_ui import ManagerScreen
        kwin = tk.Toplevel(root)
        kwin.title("주방 - 매출 전표기")
        kwin.configure(bg=retro.BG)
        kwin.geometry(f"{root.winfo_width()}x{root.winfo_height()}+{root.winfo_x()}+{root.winfo_y()}")
        klink = link.TableLink("2222", ["127.0.0.1"], listen_port=link.TABLE_PORT,
                               send_port=link.CASHIER_PORT, use_broadcast=False, name="주방노트북", role="kitchen")
        klink.start()
        kscreen = ManagerScreen(kwin, klink, role="kitchen", sound=lambda w: None)
        wait_for(klink.connected)
        _settle(root, 0.8)
        tables.free(conn, 2)
        sell.cart.clear()
        sell.cart.add(ids["김밥 세트"], 1, (ids["김밥"], ids["콜라"]))
        sell.cart.add(ids["사이다"], 2)
        sell.render_cart()
        sell.stage = "pay"
        sell.checkout()                    # a real sale: the kitchen pops it up
        wait_for(lambda: kscreen.alert_box is not None, 8)
        kwin.lift()
        _settle(root, 2.4)                 # the cashier's 2-second notice is gone
        grab(kwin, out("29_kitchen_alert"))
        done.append("29_kitchen_alert")
        if "44_kitchen_screen" in wanted:          # the kitchen screen itself, one menu marked 다 떨어짐
            from .. import stock
            kscreen.close_alert()
            stock.set_level(conn, ids["떡볶이"], "out", "주방노트북")
            app.stock_changed()
            _settle(root, 2.0)
            kwin.lift()
            _settle(root, 0.6)
            grab(kwin, out("44_kitchen_screen"))
            done.append("44_kitchen_screen")
            stock.set_level(conn, ids["떡볶이"], "")
            app.stock_changed()
        kscreen.close()
        kwin.destroy()
    if "45_cashier_stock_alert" in wanted:       # what the cashier sees when the kitchen sends 다 떨어짐
        from .. import stock
        app.show_tab("sell")
        alert = stock.apply_request(conn, {"pid": ids["김밥"], "level": "out", "from": "주방노트북"})
        if alert is not None:
            app.stock_changed()
            app.show_stock_alert(alert)
            _settle(root, 1.0)
            grab(root, out("45_cashier_stock_alert"))
            done.append("45_cashier_stock_alert")
            if getattr(app, "_stock_alerts", None) is not None:
                app._stock_alerts.close(next_one=False)
            stock.set_level(conn, ids["김밥"], "")
            app.stock_changed()
            _settle(root, 0.4)
    if "36_leaderboard" in wanted:
        from .. import devices
        from .device_ui import BoardScreen
        bwin = tk.Toplevel(root)
        bwin.geometry(f"{root.winfo_width()}x{root.winfo_height()}+{root.winfo_x()}+{root.winfo_y()}")
        board = BoardScreen(bwin)
        board.show_board(devices.board_data(conn))
        _settle(root, 1.0)
        grab(bwin, out("36_leaderboard"))
        done.append("36_leaderboard")
        bwin.destroy()
    if "30_table_character" in wanted:
        from .table_ui import CharacterPicker
        app.show_tab("sell")
        _settle(root, 0.3)

        def open_picker():
            CharacterPicker(root, conn, 3).run()
        shoot_modal("30_table_character", open_picker, lambda d: d.choose(None))
    if "35_device_standby" in wanted:            # a connected laptop waiting for its role
        from .device_ui import DeviceRunner

        class _HeardAdmin:                       # stands in for the network: the admin laptop is heard
            def assignment(self):
                return {"code": "2222", "devs": {}, "kiosk": False, "admin": "우리 가게"}

            def __getattr__(self, name):
                return lambda *a, **k: None
        dwin = tk.Toplevel(root)
        dwin.geometry(f"{root.winfo_width()}x{root.winfo_height()}+{root.winfo_x()}+{root.winfo_y()}")
        runner = DeviceRunner(dwin, link=_HeardAdmin())
        runner.me["name"] = "주방노트북"
        runner._show_state()
        _settle(root, 1.0)
        grab(dwin, out("35_device_standby"))
        done.append("35_device_standby")
        runner.closed = True
        dwin.destroy()
    if "34_devices" in wanted:
        from .device_ui import DevicesDialog
        app.show_tab("settings")
        _settle(root, 0.3)
        shoot_modal("34_devices", lambda: DevicesDialog(app).run(), lambda d: d.cancel())
    if "24_festival_notice" in wanted:
        from .autostart_ui import FestivalNotice
        swin = tk.Toplevel(root)
        swin.configure(bg=retro.NAVY)
        swin.geometry(f"{root.winfo_width()}x{root.winfo_height()}+{root.winfo_x()}+{root.winfo_y()}")
        note = FestivalNotice(swin, lambda: None, lambda: None)
        note.left = 7
        _settle(root, 1.2)
        grab(swin, out("24_festival_notice"))
        done.append("24_festival_notice")
        note.cancel()
        swin.destroy()

    screen.close()
    if app.link is not None:
        app.link.stop()
    app.stop_timers()
    root.destroy()
    conn.close()
    return done
