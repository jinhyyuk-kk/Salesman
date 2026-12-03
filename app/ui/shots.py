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
    from .. import importer, report

    wanted = set(only or ALL_SHOTS + EXTRA_SHOTS)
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
        lf = LoginFrame(root, conn, lambda: None)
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
            top.event_generate("<Return>")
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
        sell.received.set("20,000")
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

    with open(os.path.join(out_dir, "shots.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(done) + "\n")
    root.destroy()
    conn.close()
    return 0
