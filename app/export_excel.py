"""Excel (.xlsx) export with openpyxl (imported lazily)."""
from __future__ import annotations

import datetime as _dt
import unicodedata

from . import models, paths
from .fileio import atomic_write
from .report import Report, WEEKDAYS

SHEETS = ("요약", "전표목록", "품목상세", "상품별", "구성품별")
MONEY = "#,##0"


def _disp_len(v) -> int:
    if v is None:
        return 0
    if isinstance(v, int):
        s = f"{v:,}"
    else:
        s = str(v)
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


class _Styler:
    def __init__(self):
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        thin = Side(style="thin", color="808080")
        self.border = Border(left=thin, right=thin, top=thin, bottom=thin)
        self.head_font = Font(bold=True)
        self.head_fill = PatternFill("solid", fgColor="DDE6F5")
        self.total_fill = PatternFill("solid", fgColor="FFF2CC")
        self.center = Alignment(horizontal="center", vertical="center")
        self.right = Alignment(horizontal="right")
        self.grey = Font(color="707070")
        self.bold = Font(bold=True)
        self.title = Font(bold=True, size=16)

    def table(self, ws, headers, rows, money_cols=(), pct_cols=(), sum_cols=(),
              start_row=1, total_label="합계"):
        """Write a header + rows table. ``sum_cols`` get a SUM formula total row.
        Returns the total row number (or None)."""
        from openpyxl.utils import get_column_letter
        for c, h in enumerate(headers, start=1):
            cell = ws.cell(row=start_row, column=c, value=h)
            cell.font, cell.fill, cell.border, cell.alignment = (
                self.head_font, self.head_fill, self.border, self.center)
        r = start_row
        for r_i, row in enumerate(rows, start=start_row + 1):
            r = r_i
            for c, v in enumerate(row, start=1):
                cell = ws.cell(row=r, column=c, value=v)
                cell.border = self.border
                if c in money_cols:
                    cell.number_format = MONEY
                if c in pct_cols:
                    cell.number_format = "0.0%"
        first, last = start_row + 1, r
        total_row = None
        if sum_cols:
            total_row = last + 1
            ws.cell(row=total_row, column=1, value=total_label)
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=total_row, column=c)
                cell.border, cell.fill, cell.font = self.border, self.total_fill, self.bold
                if c in sum_cols:
                    col = get_column_letter(c)
                    cell.value = f"=SUM({col}{first}:{col}{last})" if last >= first else 0
                    cell.number_format = MONEY
        ws.freeze_panes = ws.cell(row=start_row + 1, column=1).coordinate
        self.autowidth(ws)
        return total_row

    @staticmethod
    def autowidth(ws, min_w=6, max_w=60):
        from openpyxl.utils import get_column_letter
        widths: dict[int, int] = {}
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and v.startswith("="):
                    v = "0000000000"
                widths[cell.column] = max(widths.get(cell.column, 0), _disp_len(v))
        for col, w in widths.items():
            ws.column_dimensions[get_column_letter(col)].width = max(min_w, min(max_w, w + 2))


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


def _share_rows(rows, name_key, with_category=True):
    """rows -> [[name, (category), qty, amount, None(share formula later)]]"""
    out = []
    for x in rows:
        r = [x[name_key]]
        if with_category:
            r.append(x.get("category", ""))
        r += [x["qty"], x["amount"], None]
        out.append(r)
    return out


def _fill_share(ws, n_rows, amount_col_letter, share_col, total_row, start_row=1):
    for r in range(start_row + 1, start_row + 1 + n_rows):
        cell = ws.cell(row=r, column=share_col)
        cell.value = f"=IF(${amount_col_letter}${total_row}=0,0,{amount_col_letter}{r}/${amount_col_letter}${total_row})"
        cell.number_format = "0.0%"


def build_workbook(rep: Report):
    from openpyxl import Workbook
    st = _Styler()
    wb = Workbook()

    # 1. 요약
    ws = wb.active
    ws.title = "요약"
    _add_logo(ws, "A1")
    ws.row_dimensions[1].height = 20
    ws.row_dimensions[2].height = 20
    ws["A4"] = f"{rep.shop} 매출 보고서"
    ws["A4"].font = st.title
    s = rep.summary
    info = [
        ("기간", rep.period),
        ("총 매출", s["total"]),
        ("판매 건수", s["count"]),
        ("평균 판매액", s["avg"]),
        ("가장 많이 팔린 상품", f"{s['best']} ({s['best_qty']:,}개)" if s["count"] else "-"),
        ("저장한 때", rep.created.strftime("%Y-%m-%d %H:%M")),
    ]
    for i, (k, v) in enumerate(info, start=6):
        a, b = ws.cell(row=i, column=1, value=k), ws.cell(row=i, column=2, value=v)
        a.font, a.fill = st.head_font, st.head_fill
        a.border = b.border = st.border
        if isinstance(v, int):
            b.number_format = '#,##0"건"' if k == "판매 건수" else '#,##0"원"'
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 40

    # 2. 전표목록
    ws = wb.create_sheet("전표목록")
    rows = [[x["slip_no"], _time_text(x["created_at"]), x["pay_method"], x["total"], x["memo"] or ""]
            for x in rep.slips]
    st.table(ws, ["전표번호", "시간", "결제방법", "합계", "메모"], rows, money_cols=(4,), sum_cols=(4,))

    # 3. 품목상세 (set parts indented, their amount left empty)
    ws = wb.create_sheet("품목상세")
    rows = []
    for it in rep.items:
        name = ("[세트] " if it["is_set"] else "") + it["name"]
        rows.append([it["slip_no"], _time_text(it["created_at"]), name, it["unit_price"], it["qty"], it["amount"]])
        for p in it["parts"]:
            rows.append(["", "", f"   └ {p['name']}", None, p["qty"], None])
    total_row = st.table(ws, ["전표번호", "시간", "상품", "단가", "수량", "금액"], rows,
                         money_cols=(4, 6), sum_cols=(6,))
    for r in range(2, total_row):
        if str(ws.cell(row=r, column=3).value or "").startswith("   └"):
            for c in range(3, 6):
                ws.cell(row=r, column=c).font = st.grey

    # 4. 상품별 (set view)   5. 구성품별 (unpacked view)
    for title, data, amount_head in (("상품별", rep.by_product, "매출"),
                                     ("구성품별", rep.by_component, "배분 매출")):
        ws = wb.create_sheet(title)
        rows = _share_rows(data, "name")
        tr = st.table(ws, ["상품", "분류", "판매 수량", amount_head, "비율"], rows,
                      money_cols=(4,), pct_cols=(5,), sum_cols=(3, 4))
        ws.cell(row=tr, column=3).number_format = "#,##0"
        _fill_share(ws, len(rows), "D", 5, tr)
    return wb


def export_report(rep: Report, path: str) -> str:
    wb = build_workbook(rep)
    return atomic_write(path, wb.save)


def export_slip(conn, slip_id: int, path: str) -> str:
    from openpyxl import Workbook
    st = _Styler()
    slip = models.get_slip(conn, slip_id)
    if slip is None:
        raise models.UserError("전표를 찾을 수 없어요.")
    items = models.get_slip_items(conn, slip_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "전표"
    _add_logo(ws, "A1")
    ws["A4"] = f"{models.shop_name(conn)} 전표"
    ws["A4"].font = st.title
    created = _dt.datetime.strptime(slip["created_at"], "%Y-%m-%d %H:%M:%S")
    info = [("전표번호", slip["slip_no"]),
            ("시간", f"{created:%Y-%m-%d}({WEEKDAYS[created.weekday()]}) {created:%H:%M:%S}"),
            ("결제방법", slip["pay_method"])]
    if slip["canceled"]:
        info.append(("상태", "취소된 전표"))
    for i, (k, v) in enumerate(info, start=5):
        ws.cell(row=i, column=1, value=k).font = st.head_font
        ws.cell(row=i, column=2, value=v)
    start = 6 + len(info)
    rows = []
    for it in items:
        rows.append([("[세트] " if it["is_set"] else "") + it["product_name"], it["unit_price"], it["qty"], it["amount"]])
        for p in it["parts"]:
            rows.append([f"   └ {p['product_name']}", None, p["qty"], None])
    st.table(ws, ["상품", "단가", "수량", "금액"], rows, money_cols=(2, 4), sum_cols=(4,), start_row=start)
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 16)
    return atomic_write(path, wb.save)


def default_filename(shop: str, kind: str, ext: str, when: _dt.datetime | None = None) -> str:
    safe = "".join(ch for ch in shop if ch not in '\\/:*?"<>|').strip() or "매출"
    return f"{safe}_{kind}_{(when or _dt.datetime.now()):%Y%m%d_%H%M}.{ext}"
