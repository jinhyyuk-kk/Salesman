"""--selftest: no window, no message boxes. Fresh DB in the data dir, products
and a set, one slip with the set, export xlsx/hwpx/pdf, reopen and check each,
write selftest.log, return 0 on success / 1 on failure."""
from __future__ import annotations

import datetime as _dt
import os
import re
import time
import traceback

from . import paths


def run() -> int:
    data = paths.data_dir()
    log_path = os.path.join(data, "selftest.log")
    lines: list[str] = []

    def say(msg):
        lines.append(f"{_dt.datetime.now():%H:%M:%S} {msg}")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    t0 = time.perf_counter()
    try:
        from . import db, models, cart, report, export_excel, export_hwpx, export_pdf, importer
        dbfile = paths.db_path()
        for suffix in ("", "-wal", "-shm"):
            if os.path.exists(dbfile + suffix):
                os.remove(dbfile + suffix)
        conn = db.connect()
        prag = db.check_pragmas(conn)
        assert prag == db.EXPECTED_PRAGMAS, prag
        say(f"db ok {prag}")
        models.set_setting(conn, "shop_name", "자가 점검 가게")
        models.set_password(conn, "selftest1234")
        assert models.check_password(conn, "selftest1234")
        cola = models.add_product(conn, "콜라", 1500, "음료")
        burger = models.add_product(conn, "버거", 3000, "음식")
        chips = models.add_product(conn, "감자칩", 1000, "과자")
        cider = models.add_product(conn, "사이다", 1500, "음료")
        # 버거 + (콜라 / 사이다 중 고르기) + 감자칩
        bset = models.create_set(conn, "버거세트", 4001, [(burger, 1), ([cola, cider], 1), (chips, 1)])
        assert models.set_has_choice(conn, bset)
        say("products + set with choice ok")
        k = cart.Cart(conn)
        k.add(bset, choices=(burger, cider, chips))
        k.add(bset, choices=(burger, cider, chips))
        k.add(cola)
        assert len(k.lines) == 2 and k.lines[0].parts[1] == ("사이다", 1)
        assert cart.load_draft(conn).total == 4001 * 2 + 1500
        sid, no, total = k.checkout("현금")
        assert total == 9502, total
        items = models.get_slip_items(conn, sid)
        set_item = [i for i in items if i["is_set"]][0]
        assert sum(p["alloc_amount"] for p in set_item["parts"]) == set_item["amount"] == 8002
        assert [p["product_name"] for p in set_item["parts"]] == ["버거", "사이다", "감자칩"]
        assert not cart.has_draft(conn)
        say(f"slip ok {no} total={total}")

        # discount + refund: a second slip, 10% off, given back in two steps (totals stay 9,502)
        k.add(cola, 3)
        assert k.set_discount(("pct", 10)) == 450 and k.total == 4050
        sid2, _, total2 = k.checkout("카드")
        it2 = models.get_slip_items(conn, sid2)[0]
        assert total2 == 4050 and it2["amount"] == 4050 and models.get_slip(conn, sid2)["discount"] == 450
        assert models.refund_slip(conn, sid2, {it2["id"]: 1}) == 1350
        assert models.refund_slip(conn, sid2, {it2["id"]: 2}) == 2700
        assert models.get_slip(conn, sid2)["refunded"] == 1
        say("discount + refund ok")

        today = _dt.date.today()
        rep = report.build_report(conn, today, today, models.shop_name(conn))
        assert rep.summary["total"] == 9502
        assert sum(x["amount"] for x in rep.by_component) == 9502
        out = os.path.join(data, "selftest_out")
        os.makedirs(out, exist_ok=True)

        # Excel
        xlsx = export_excel.export_report(rep, os.path.join(out, "report.xlsx"))
        from openpyxl import load_workbook
        wb = load_workbook(xlsx)
        assert wb.sheetnames == list(export_excel.SHEETS), wb.sheetnames
        ws = wb["전표목록"]
        f = ws.cell(row=ws.max_row, column=4).value
        m = re.fullmatch(r"=SUM\(D(\d+):D(\d+)\)", f)
        assert m, f
        assert sum(ws.cell(row=r, column=4).value for r in range(int(m.group(1)), int(m.group(2)) + 1)) == 9502
        say("xlsx ok")

        # Hangul
        hwpx = export_hwpx.export_report(rep, os.path.join(out, "report.hwpx"))
        export_hwpx.check_file(hwpx, ["자가 점검 가게 매출 보고서", "9,502원"])
        export_hwpx.check_file(export_hwpx.export_slip(conn, sid, os.path.join(out, "slip.hwpx")), [no])
        say("hwpx ok")

        # PDF (pypdf is a dev-only dependency; without it check the bytes)
        info = export_pdf.register_fonts()
        say(f"pdf font: {info['source']} {info['regular']}")
        pdf = export_pdf.export_report(rep, os.path.join(out, "report.pdf"))
        slip_pdf = export_pdf.export_slip(conn, sid, os.path.join(out, "slip.pdf"))
        for pth in (pdf, slip_pdf):
            raw = open(pth, "rb").read()
            assert raw.startswith(b"%PDF-") and b"%%EOF" in raw[-1024:], pth
            assert b"/FontFile2" in raw, "Korean font not embedded"
        try:
            export_pdf.check_file(pdf, ["자가 점검 가게", "매출 보고서", "9,502원"])
            say("pdf ok (text checked)")
        except ImportError:
            say("pdf ok (bytes checked; pypdf not bundled)")

        # import template round trip
        tpl = importer.make_template(os.path.join(out, "template.xlsx"))
        plan = importer.read_file(tpl, conn)
        assert not plan.products and not plan.sets  # example rows are skipped
        say("import template ok")

        # backup / restore
        bk = db.make_backup(conn, "selftest")
        models.add_product(conn, "임시", 1)
        db.restore_from(bk, conn)
        assert models.get_product_by_name(conn, "임시") is None
        say("backup/restore ok")
        # example menu + customer-screen link over loopback (real sockets)
        from . import presets, link
        res = presets.apply_festival_menu(conn)
        assert res["added"] + len(res["skipped"]) == 6, res      # 콜라/사이다 may be there already
        egg = models.get_product_by_name(conn, "떡볶이 세트")
        k = cart.Cart(conn)
        k.add(egg["id"], choices=(models.get_product_by_name(conn, "떡볶이")["id"],
                                  models.get_product_by_name(conn, "사이다")["id"]))
        assert k.total == 3700 and k.lines[0].parts == [("떡볶이", 1), ("사이다", 1)]
        k.clear()
        c = link.CashierLink("1234", listen_port=47791, send_port=47792, use_broadcast=False)
        d = link.DisplayLink("1234", ["127.0.0.1"], listen_port=47792, send_port=47791, use_broadcast=False)
        assert c.start() and d.start(), c.error or d.error
        try:
            c.update({"total": 3700, "lines": [["떡볶이 세트", 1, 3700, ["떡볶이", "사이다"]]]})
            end = time.time() + 10
            while not d.connected() and time.time() < end:
                time.sleep(0.05)
            assert d.connected() and d.latest()[1]["total"] == 3700
        finally:
            c.stop()
            d.stop()
        from PIL import ImageTk      # customer-screen ad photos need it in the exe
        assert ImageTk.PhotoImage
        say("example menu + customer link ok")
        conn.close()
        say(f"SELFTEST PASSED in {time.perf_counter() - t0:.1f}s")
        return 0
    except Exception:
        say("SELFTEST FAILED\n" + traceback.format_exc())
        return 1
