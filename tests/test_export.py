"""Excel and HWPX export tests."""
import datetime as dt
import os
import re
import zipfile

import pytest
from openpyxl import load_workbook

from app import export_excel as ex, models as m, report as r

ALL = (dt.date(2026, 11, 1), dt.date(2026, 12, 31))


@pytest.fixture
def rep(conn, sales):
    return r.build_report(conn, *ALL, shop="우리 반 장터")


def _sum_range(ws, formula):
    """Evaluate '=SUM(D2:D9)' against the sheet's stored values."""
    mt = re.fullmatch(r"=SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)", formula)
    assert mt, formula
    col, a, b = mt.group(1), int(mt.group(2)), int(mt.group(4))
    return sum(ws[f"{col}{i}"].value or 0 for i in range(a, b + 1))


def test_excel_report(tmp_path, rep, conn):
    path = ex.export_report(rep, str(tmp_path / "report.xlsx"))
    wb = load_workbook(path)
    assert wb.sheetnames == list(ex.SHEETS)
    # 요약
    ws = wb["요약"]
    assert ws["A4"].value == "우리 반 장터 매출 보고서"
    vals = {ws.cell(row=i, column=1).value: ws.cell(row=i, column=2).value for i in range(6, 12)}
    assert vals["총 매출"] == 20500 and vals["판매 건수"] == 4 and vals["평균 판매액"] == 5125
    assert vals["가장 많이 팔린 상품"].startswith("버거세트")
    assert len(ws._images) == 1  # logo
    # 전표목록: 4 slips (canceled excluded) + header + total row
    ws = wb["전표목록"]
    assert ws.max_row == 1 + 4 + 1
    assert ws.freeze_panes == "A2"
    total_cell = ws.cell(row=6, column=4)
    assert total_cell.value == "=SUM(D2:D5)"
    assert _sum_range(ws, total_cell.value) == 20500
    assert ws.cell(row=2, column=4).number_format == "#,##0"
    assert ws["A1"].font.bold
    # 품목상세: parts have no amount, total still equals DB total
    ws = wb["품목상세"]
    last = ws.max_row
    assert ws.cell(row=last, column=6).value.startswith("=SUM(F2:F")
    assert _sum_range(ws, ws.cell(row=last, column=6).value) == 20500
    part_rows = [rr for rr in range(2, last) if str(ws.cell(row=rr, column=3).value).startswith("   └")]
    assert len(part_rows) == 4  # 2 set lines × 2 components
    assert all(ws.cell(row=rr, column=6).value is None for rr in part_rows)
    # 상품별 (set view) and 구성품별 (unpacked) totals match the database aggregation
    for sheet, view in (("상품별", "set"), ("구성품별", "unpack")):
        ws = wb[sheet]
        db_rows = r.by_product(conn, *ALL, view=view)
        assert ws.max_row == 1 + len(db_rows) + 1
        tr = ws.max_row
        assert ws.cell(row=tr, column=4).value == f"=SUM(D2:D{tr - 1})"
        assert _sum_range(ws, ws.cell(row=tr, column=4).value) == 20500
        assert _sum_range(ws, ws.cell(row=tr, column=3).value) == sum(x["qty"] for x in db_rows)
        got = {ws.cell(row=i, column=1).value: ws.cell(row=i, column=4).value for i in range(2, tr)}
        assert got == {x["name"]: x["amount"] for x in db_rows}
        assert ws.cell(row=2, column=5).value.startswith("=IF(")


def test_excel_empty_period(tmp_path, conn, shop):
    rep = r.build_report(conn, dt.date(2020, 1, 1), dt.date(2020, 1, 1), shop="가게")
    path = ex.export_report(rep, str(tmp_path / "empty.xlsx"))
    wb = load_workbook(path)
    assert wb["전표목록"].max_row == 2


def test_excel_single_slip(tmp_path, conn, shop):
    sid, no, total = m.save_slip(conn, [(shop["버거세트"], 1), (shop["콜라"], 2)])
    path = ex.export_slip(conn, sid, str(tmp_path / "slip.xlsx"))
    ws = load_workbook(path)["전표"]
    values = [c for row in ws.iter_rows(values_only=True) for c in row if c is not None]
    assert no in values and "[세트] 버거세트" in values and "   └ 버거" in values
    sums = [v for v in values if isinstance(v, str) and v.startswith("=SUM")]
    assert len(sums) == 1


def test_atomic_write_no_partial_file(tmp_path, rep, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    target = out / "x.xlsx"
    target.write_bytes(b"old")

    def boom(self, filename):
        with open(filename, "wb") as f:
            f.write(b"half")
        raise RuntimeError("crash while writing")

    from openpyxl.workbook.workbook import Workbook
    monkeypatch.setattr(Workbook, "save", boom)
    with pytest.raises(RuntimeError):
        ex.export_report(rep, str(target))
    assert target.read_bytes() == b"old"
    assert [p.name for p in out.iterdir()] == ["x.xlsx"]


def test_permission_error_message(tmp_path, rep, monkeypatch):
    import app.fileio as fio

    def deny(src, dst):
        raise PermissionError(13, "denied")
    monkeypatch.setattr(fio.os, "replace", deny)
    with pytest.raises(m.UserError) as e:
        ex.export_report(rep, str(tmp_path / "out" / "x.xlsx"))
    assert str(e.value) == "그 파일이 다른 프로그램에서 열려 있어요. 닫고 다시 저장해 주세요."
    assert list((tmp_path / "out").iterdir()) == []


def test_default_filename():
    name = ex.default_filename('우리/반:장터', "매출보고서", "xlsx", dt.datetime(2026, 12, 3, 12, 7))
    assert name == "우리반장터_매출보고서_20261203_1207.xlsx"
    assert os.sep not in name


# ------------------------------------------------------------------ HWPX ---

def test_hwpx_report_structure(tmp_path, rep):
    from app import export_hwpx as eh
    path = eh.export_report(rep, str(tmp_path / "report.hwpx"))
    with zipfile.ZipFile(path) as z:
        first = z.infolist()[0]
        assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"application/hwp+zip"
        assert "Contents/section0.xml" in z.namelist()
        assert any(n.startswith("BinData/") for n in z.namelist())  # logo
    text = eh.check_file(path, ["우리 반 장터 매출 보고서", "20,500원", "버거세트", "작성자:"])
    assert "5,125원" in text and "현금" in text and "2026-12-03(목)" in text
    from hwpx import HwpxDocument
    doc = HwpxDocument.open(path)
    assert doc.validate().ok
    assert len(doc.tables) == 5
    doc.close()


def test_hwpx_single_slip(tmp_path, conn, shop):
    from app import export_hwpx as eh
    sid, no, total = m.save_slip(conn, [(shop["버거세트"], 1), (shop["콜라"], 2)], "카드")
    path = eh.export_slip(conn, sid, str(tmp_path / "slip.hwpx"))
    text = eh.check_file(path, [no, "[세트] 버거세트", "└ 버거 ×1", "7,000원", "카드"])
    assert text


def test_hwpx_empty_report(tmp_path, conn, shop):
    from app import export_hwpx as eh
    rep = r.build_report(conn, dt.date(2020, 1, 1), dt.date(2020, 1, 1), shop="가게")
    path = eh.export_report(rep, str(tmp_path / "e.hwpx"))
    eh.check_file(path, ["가게 매출 보고서", "팔린 세트가 없어요"])
