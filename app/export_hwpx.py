"""Hangul (.hwpx) export with python-hwpx (imported lazily).

API checked against the installed python-hwpx 7.0.3 with help()/dir():
HwpxDocument.new(inherit_style=False) (otherwise a new paragraph copies the
previous paragraph's bold/size), add_paragraph, run.set_format(bold, size),
paragraph.alignment, add_table(rows, cols), table.cell(r, c).text,
table.set_cell_shading, table.set_header_rows(1, repeat=True),
table.set_column_widths, add_picture(bytes, "png", width_mm, height_mm), save().
"""
from __future__ import annotations

import datetime as _dt

from . import models, paths
from .fileio import atomic_write
from .report import Report, WEEKDAYS

HEADER_FILL = "#DDDDDD"


def _new_doc():
    from hwpx import HwpxDocument
    return HwpxDocument.new(inherit_style=False)


def _para(doc, text, bold=False, size=None, align=None):
    p = doc.add_paragraph(text)
    if bold or size:
        fmt = {}
        if bold:
            fmt["bold"] = True
        if size:
            fmt["size"] = size
        if p.runs:
            p.runs[-1].set_format(**fmt)
    if align:
        p.alignment = align
    return p


def _logo(doc):
    try:
        with open(paths.resource_path("assets", "logo_small.png"), "rb") as f:
            doc.add_picture(f.read(), "png", width_mm=14, height_mm=14)
    except Exception:  # never break the export for the logo
        pass


def _table(doc, headers, rows, right_cols=(), widths=None, total=None):
    """headers: list[str]; rows: list[list[str]]; total: optional last row (bold)."""
    body = list(rows) + ([total] if total else [])
    t = doc.add_table(len(body) + 1, len(headers))
    for c, h in enumerate(headers):
        cell = t.cell(0, c)
        cell.text = h
        t.set_cell_shading(0, c, HEADER_FILL)
        para = cell.paragraphs[0]
        if para.runs:
            para.runs[-1].bold = True
        para.alignment = "CENTER"
    for r, row in enumerate(body, start=1):
        for c, v in enumerate(row):
            cell = t.cell(r, c)
            cell.text = "" if v is None else str(v)
            para = cell.paragraphs[0]
            if c in right_cols:
                para.alignment = "RIGHT"
            if total and r == len(body) and para.runs:
                para.runs[-1].bold = True
    t.set_header_rows(1, repeat=True)
    if widths:
        t.set_column_widths(widths)
    return t


def _pct(x: float) -> str:
    return f"{x:.1f}%"


def build_report_doc(rep: Report):
    W = models.won
    doc = _new_doc()
    _logo(doc)
    _para(doc, f"{rep.shop} 매출 보고서", bold=True, size=18, align="CENTER")
    _para(doc, f"기간: {rep.period}")
    _para(doc, f"저장한 때: {rep.created:%Y-%m-%d %H:%M}")
    _para(doc, "")

    s = rep.summary
    _para(doc, "1. 요약", bold=True, size=13)
    best = f"{s['best']} ({s['best_qty']:,}개)" if s["count"] else "-"
    _table(doc, ["총 매출", "판매 건수", "평균 판매액", "가장 많이 팔린 상품"],
           [[W(s["total"]), f"{s['count']:,}건", W(s["avg"]), best]], right_cols=(0, 1, 2))
    _para(doc, "")

    _para(doc, "2. 상품별 매출", bold=True, size=13)
    rows = [[x["name"], f"{x['qty']:,}", W(x["amount"]), _pct(x["share"])] for x in rep.by_product]
    _table(doc, ["상품", "수량", "매출", "비율"], rows, right_cols=(1, 2, 3), widths=[4, 1.5, 2.5, 1.5],
           total=["합계", f"{sum(x['qty'] for x in rep.by_product):,}",
                  W(sum(x["amount"] for x in rep.by_product)), "100.0%" if rep.by_product else "-"])
    _para(doc, "")

    _para(doc, "3. 세트별 매출", bold=True, size=13)
    if rep.by_set:
        rows = [[x["name"], f"{x['qty']:,}", W(x["amount"])] for x in rep.by_set]
        _table(doc, ["세트 이름", "수량", "매출"], rows, right_cols=(1, 2), widths=[4, 1.5, 2.5])
    else:
        _para(doc, "이 기간에 팔린 세트가 없어요.")
    _para(doc, "")

    _para(doc, "4. 날짜별 매출", bold=True, size=13)
    rows = []
    for x in rep.by_date:
        d = _dt.date.fromisoformat(x["day"])
        rows.append([f"{x['day']}({WEEKDAYS[d.weekday()]})", f"{x['count']:,}건", W(x["amount"])])
    _table(doc, ["날짜", "판매 건수", "매출"], rows, right_cols=(1, 2), widths=[3, 2, 3],
           total=["합계", f"{s['count']:,}건", W(s["total"])])
    _para(doc, "")

    _para(doc, "5. 결제 방법별 매출", bold=True, size=13)
    rows = [[x["name"], f"{x['count']:,}건", W(x["amount"])] for x in rep.by_payment]
    _table(doc, ["결제 방법", "판매 건수", "매출"], rows, right_cols=(1, 2), widths=[3, 2, 3])
    _para(doc, "")
    _para(doc, "")
    _para(doc, "작성자: ________________ (서명)", align="RIGHT")
    return doc


def export_report(rep: Report, path: str) -> str:
    doc = build_report_doc(rep)
    return atomic_write(path, lambda tmp: doc.save(tmp))


def build_slip_doc(conn, slip_id: int):
    W = models.won
    slip = models.get_slip(conn, slip_id)
    if slip is None:
        raise models.UserError("전표를 찾을 수 없어요.")
    items = models.get_slip_items(conn, slip_id)
    created = _dt.datetime.strptime(slip["created_at"], "%Y-%m-%d %H:%M:%S")
    doc = _new_doc()
    _logo(doc)
    _para(doc, f"{models.shop_name(conn)} 전표", bold=True, size=18, align="CENTER")
    _para(doc, f"전표번호: {slip['slip_no']}")
    _para(doc, f"시간: {created:%Y-%m-%d}({WEEKDAYS[created.weekday()]}) {created:%H:%M:%S}")
    _para(doc, f"결제 방법: {slip['pay_method']}")
    for k, v in models.slip_notes(slip):
        _para(doc, f"{k}: {v}", bold=k == "상태")
    _para(doc, "")
    rows = []
    for it in items:
        name = ("[세트] " if it["is_set"] else "") + it["product_name"]
        rows.append([name, W(it["unit_price"]), f"{it['qty']:,}", W(it["amount"])])
        for p in it["parts"]:
            rows.append([f"   └ {p['product_name']} ×{p['qty']}", "", "", ""])
    _table(doc, ["상품", "단가", "수량", "금액"], rows, right_cols=(1, 2, 3), widths=[4, 2, 1, 2],
           total=["합계", "", "", W(slip["total"])])
    _para(doc, "")
    _para(doc, f"합계 {W(slip['total'])}", bold=True, size=16, align="RIGHT")
    return doc


def export_slip(conn, slip_id: int, path: str) -> str:
    doc = build_slip_doc(conn, slip_id)
    return atomic_write(path, lambda tmp: doc.save(tmp))


def check_file(path: str, must_contain: list[str] = ()) -> str:
    """Structure check used by tests and --selftest. Returns the document text."""
    import zipfile
    from xml.dom import minidom
    from hwpx import HwpxDocument

    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        if infos[0].filename != "mimetype" or infos[0].compress_type != zipfile.ZIP_STORED:
            raise AssertionError("mimetype must be the first, uncompressed entry")
        minidom.parseString(z.read("Contents/section0.xml"))
    doc = HwpxDocument.open(path)
    try:
        text = doc.text.plain()
    finally:
        doc.close()
    for s in must_contain:
        if s not in text:
            raise AssertionError(f"missing text: {s}")
    return text
