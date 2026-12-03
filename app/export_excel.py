"""Excel (.xlsx) export with openpyxl (imported lazily).

Uses openpyxl's write-only mode: rows are streamed to disk instead of kept
in memory, so a month with 100,000+ item lines still exports on a 4 GB PC.
(Checked in openpyxl 3.1.5: write-only sheets support column widths,
freeze_panes, add_image and styled WriteOnlyCell values.)
"""
from __future__ import annotations

import datetime as _dt
import unicodedata

from . import models, paths
from .fileio import atomic_write
from .report import Report, WEEKDAYS

SHEETS = ("요약", "전표목록", "품목상세", "상품별", "구성품별")
MONEY = "#,##0"
PART_PREFIX = "   └ "


def _disp_len(v) -> int:
    """Display width; a Korean (wide) character counts as 2 columns."""
    if v is None:
        return 0
    s = f"{v:,}" if isinstance(v, int) else str(v)
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


class _Styles:
    def __init__(self):
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        thin = Side(style="thin", color="808080")
        self.border = Border(left=thin, right=thin, top=thin, bottom=thin)
        self.head_font = Font(bold=True)
        self.head_fill = PatternFill("solid", fgColor="DDE6F5")
        self.total_fill = PatternFill("solid", fgColor="FFF2CC")
        self.center = Alignment(horizontal="center", vertical="center")
        self.grey = Font(color="707070")
        self.bold = Font(bold=True)
        self.title = Font(bold=True, size=16)


def _cell(ws, value, font=None, fill=None, border=None, fmt=None, align=None):
    from openpyxl.cell import WriteOnlyCell
    c = WriteOnlyCell(ws, value=value)
    if font is not None:
        c.font = font
    if fill is not None:
        c.fill = fill
    if border is not None:
        c.border = border
    if fmt:
        c.number_format = fmt
    if align is not None:
        c.alignment = align
    return c


def write_table(ws, st: _Styles, headers, rows, money_cols=(), pct_cols=(), sum_cols=(),
                share_col=None, amount_col=None, grey_rows=(), start_row=1, widths_extra=None):
    """Stream a header + rows (+ SUM total row) into a write-only sheet.

    Column numbers are 1-based. ``share_col`` gets an amount/total formula.
    Must be called before anything else is appended below ``start_row``.
    Returns the total row number (or None).
    """
    from openpyxl.utils import get_column_letter
    n = len(headers)
    first, last = start_row + 1, start_row + len(rows)
    total_row = last + 1 if sum_cols else None

    widths = [_disp_len(h) for h in headers]
    for row in rows:
        for i, v in enumerate(row[:n]):
            widths[i] = max(widths[i], _disp_len(v))
    for i in range(n):
        if (i + 1) in sum_cols or (i + 1) in money_cols:
            widths[i] = max(widths[i], 12)
        w = max(6, min(60, widths[i] + 2))
        if widths_extra and i in widths_extra:
            w = max(w, widths_extra[i])
        ws.column_dimensions[get_column_letter(i + 1)].width = w
    ws.freeze_panes = f"A{start_row + 1}"

    ws.append([_cell(ws, h, st.head_font, st.head_fill, st.border, align=st.center) for h in headers])
    grey = set(grey_rows)
    amt_letter = get_column_letter(amount_col) if amount_col else None
    for r_i, row in enumerate(rows):
        excel_row = first + r_i
        out = []
        for c, v in enumerate(row[:n], start=1):
            if share_col and c == share_col and amt_letter:
                v = (f"=IF(${amt_letter}${total_row}=0,0,{amt_letter}{excel_row}/${amt_letter}${total_row})")
            fmt = MONEY if c in money_cols else ("0.0%" if c in pct_cols else None)
            out.append(_cell(ws, v, st.grey if r_i in grey else None, None, st.border, fmt))
        ws.append(out)
    if total_row:
        out = []
        for c in range(1, n + 1):
            v = "합계" if c == 1 else None
            fmt = None
            if c in sum_cols:
                col = get_column_letter(c)
                v = f"=SUM({col}{first}:{col}{last})" if last >= first else 0
                fmt = MONEY
            out.append(_cell(ws, v, st.bold, st.total_fill, st.border, fmt))
        ws.append(out)
    return total_row


def _time_text(created_at: str) -> str:
    return created_at[:16]


def _add_logo(ws, anchor="A1"):
    try:
        from openpyxl.drawing.image import Image
        img = Image(paths.resource_path("assets", "logo_small.png"))
        img.width, img.height = 48, 48
        ws.add_image(img, anchor)
        return True
    except Exception:  # never break the export for the logo
        return False


def _blank_rows(ws, n):
    for _ in range(n):
        ws.append([])


def build_workbook(rep: Report):
    from openpyxl import Workbook
    st = _Styles()
    wb = Workbook(write_only=True)

    # 1. 요약: logo (rows 1-3), title (row 4), info table (rows 6-11)
    ws = wb.create_sheet("요약")
    _add_logo(ws, "A1")
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 40
    _blank_rows(ws, 3)
    ws.append([_cell(ws, f"{rep.shop} 매출 보고서", st.title)])
    ws.append([])
    s = rep.summary
    info = [
        ("기간", rep.period, None),
        ("총 매출", s["total"], '#,##0"원"'),
        ("판매 건수", s["count"], '#,##0"건"'),
        ("평균 판매액", s["avg"], '#,##0"원"'),
        ("가장 많이 팔린 상품", f"{s['best']} ({s['best_qty']:,}개)" if s["count"] else "-", None),
        ("저장한 때", rep.created.strftime("%Y-%m-%d %H:%M"), None),
    ]
    for k, v, fmt in info:
        ws.append([_cell(ws, k, st.head_font, st.head_fill, st.border),
                   _cell(ws, v, None, None, st.border, fmt)])

    # 2. 전표목록
    ws = wb.create_sheet("전표목록")
    rows = [[x["slip_no"], _time_text(x["created_at"]), x["pay_method"], x["total"], x["memo"] or ""]
            for x in rep.slips]
    write_table(ws, st, ["전표번호", "시간", "결제방법", "합계", "메모"], rows, money_cols=(4,), sum_cols=(4,))

    # 3. 품목상세 (set parts indented, their amount left empty so totals are not doubled)
    ws = wb.create_sheet("품목상세")
    rows, grey = [], []
    for it in rep.items:
        name = ("[세트] " if it["is_set"] else "") + it["name"]
        rows.append([it["slip_no"], _time_text(it["created_at"]), name, it["unit_price"], it["qty"], it["amount"]])
        for p in it["parts"]:
            grey.append(len(rows))
            rows.append(["", "", PART_PREFIX + p["name"], None, p["qty"], None])
    write_table(ws, st, ["전표번호", "시간", "상품", "단가", "수량", "금액"], rows,
                money_cols=(4, 6), sum_cols=(6,), grey_rows=grey)

    # 4. 상품별 (set view)   5. 구성품별 (unpacked view)
    for title, data, amount_head in (("상품별", rep.by_product, "매출"),
                                     ("구성품별", rep.by_component, "배분 매출")):
        ws = wb.create_sheet(title)
        rows = [[x["name"], x.get("category", ""), x["qty"], x["amount"], None] for x in data]
        write_table(ws, st, ["상품", "분류", "판매 수량", amount_head, "비율"], rows,
                    money_cols=(3, 4), pct_cols=(5,), sum_cols=(3, 4), share_col=5, amount_col=4)
    return wb


def _save(wb, path: str) -> str:
    try:
        return atomic_write(path, wb.save)
    except BaseException:
        # a write-only sheet keeps an open stream until saved: close it cleanly
        for ws in wb.worksheets:
            try:
                ws.close()
            except Exception:
                pass
        raise


def export_report(rep: Report, path: str) -> str:
    return _save(build_workbook(rep), path)


def export_slip(conn, slip_id: int, path: str) -> str:
    from openpyxl import Workbook
    st = _Styles()
    slip = models.get_slip(conn, slip_id)
    if slip is None:
        raise models.UserError("전표를 찾을 수 없어요.")
    items = models.get_slip_items(conn, slip_id)
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("전표")
    _add_logo(ws, "A1")
    created = _dt.datetime.strptime(slip["created_at"], "%Y-%m-%d %H:%M:%S")
    info = [("전표번호", slip["slip_no"]),
            ("시간", f"{created:%Y-%m-%d}({WEEKDAYS[created.weekday()]}) {created:%H:%M:%S}"),
            ("결제방법", slip["pay_method"])]
    if slip["canceled"]:
        info.append(("상태", "취소된 전표"))
    rows, grey = [], []
    for it in items:
        rows.append([("[세트] " if it["is_set"] else "") + it["product_name"], it["unit_price"], it["qty"], it["amount"]])
        for p in it["parts"]:
            grey.append(len(rows))
            rows.append([PART_PREFIX + p["product_name"], None, p["qty"], None])
    start = 6 + len(info)
    # header block first (rows 1..start-1), then the table
    _blank_rows(ws, 3)
    ws.append([_cell(ws, f"{models.shop_name(conn)} 전표", st.title)])
    for k, v in info:
        ws.append([_cell(ws, k, st.head_font), v])
    _blank_rows(ws, start - 1 - (4 + len(info)))
    write_table(ws, st, ["상품", "단가", "수량", "금액"], rows, money_cols=(2, 4), sum_cols=(4,),
                grey_rows=grey, start_row=start, widths_extra={0: 16})
    return _save(wb, path)


def default_filename(shop: str, kind: str, ext: str, when: _dt.datetime | None = None) -> str:
    safe = "".join(ch for ch in shop if ch not in '\\/:*?"<>|').strip() or "매출"
    return f"{safe}_{kind}_{(when or _dt.datetime.now()):%Y%m%d_%H%M}.{ext}"
