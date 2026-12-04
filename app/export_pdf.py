"""PDF export with reportlab (imported lazily).

reportlab's built-in fonts cannot draw Korean, so a Korean TrueType font is
registered once per process and embedded:
  1. C:\\Windows\\Fonts\\malgun.ttf / malgunbd.ttf (Windows only, loaded at
     runtime from the system — never copied into the project or the exe)
  2. bundled assets/fonts/NanumGothic.ttf / NanumGothicBold.ttf (SIL OFL)
API checked against reportlab 5.1.3: TTFont(name, filename),
pdfmetrics.registerFont, pdfmetrics.registerFontFamily(family, normal, bold),
Table(..., repeatRows=1).
"""
from __future__ import annotations

import datetime as _dt
import os
import sys
import threading

from . import models, paths
from .fileio import atomic_write
from .report import Report, WEEKDAYS

FAMILY = "KFont"
_font_lock = threading.Lock()
_font_info: dict | None = None


def _candidates():
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        yield ("malgun", os.path.join(windir, "Fonts", "malgun.ttf"),
               os.path.join(windir, "Fonts", "malgunbd.ttf"))
    fonts = paths.resource_path("assets", "fonts")
    yield ("nanum", os.path.join(fonts, "NanumGothic.ttf"), os.path.join(fonts, "NanumGothicBold.ttf"))


def register_fonts() -> dict:
    """Register the Korean font family once per process. Returns info dict."""
    global _font_info
    with _font_lock:
        if _font_info is not None:
            return _font_info
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        last_err = None
        for key, regular, bold in _candidates():
            if not os.path.exists(regular):
                continue
            try:
                pdfmetrics.registerFont(TTFont(FAMILY, regular))
                bold_name = FAMILY
                if os.path.exists(bold):
                    pdfmetrics.registerFont(TTFont(FAMILY + "-Bold", bold))
                    bold_name = FAMILY + "-Bold"
                pdfmetrics.registerFontFamily(FAMILY, normal=FAMILY, bold=bold_name,
                                              italic=FAMILY, boldItalic=bold_name)
                _font_info = {"source": key, "regular": regular, "bold": bold,
                              "normal_name": FAMILY, "bold_name": bold_name}
                return _font_info
            except Exception as e:  # broken font file -> try the next one
                last_err = e
        raise RuntimeError(f"no usable Korean font: {last_err}")


def _styles():
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    info = register_fonts()
    n, b = info["normal_name"], info["bold_name"]
    return {
        "title": ParagraphStyle("title", fontName=b, fontSize=18, leading=24, alignment=TA_CENTER,
                                spaceAfter=4),
        "h2": ParagraphStyle("h2", fontName=b, fontSize=12.5, leading=17, spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("body", fontName=n, fontSize=10, leading=14),
        "small": ParagraphStyle("small", fontName=n, fontSize=9, leading=12),
        "right": ParagraphStyle("right", fontName=n, fontSize=10, leading=14, alignment=TA_RIGHT),
        "big": ParagraphStyle("big", fontName=b, fontSize=20, leading=26, alignment=TA_RIGHT),
        "cell": ParagraphStyle("cell", fontName=n, fontSize=9.5, leading=12),
        "font": n, "bold": b,
    }


def _esc(s) -> str:
    from xml.sax.saxutils import escape
    return escape(str(s))


def _table(st, headers, rows, col_widths, right_cols=(), total=False, grey_rows=()):
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle
    data = [headers] + [
        [Paragraph(_esc(v), st["cell"]) if (c not in right_cols and isinstance(v, str) and len(v) > 18) else v
         for c, v in enumerate(row)] for row in rows]
    t = Table(data, colWidths=col_widths, repeatRows=1)
    style = [
        ("FONTNAME", (0, 0), (-1, -1), st["font"]),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("FONTNAME", (0, 0), (-1, 0), st["bold"]),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDDDDD")),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#777777")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for c in right_cols:
        style.append(("ALIGN", (c, 1), (c, -1), "RIGHT"))
    if total and rows:
        style += [("FONTNAME", (0, -1), (-1, -1), st["bold"]),
                  ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FFF2CC"))]
    for r in grey_rows:
        style.append(("TEXTCOLOR", (0, r + 1), (-1, r + 1), colors.HexColor("#666666")))
    t.setStyle(TableStyle(style))
    return t


def _make_canvas_class(shop: str, font: str):
    """Canvas that writes '- N / total -' and the shop name on every page."""
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4

    class NumberedCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages = []

        def showPage(self):
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_pages)
            for state in self._saved_pages:
                self.__dict__.update(state)
                self._footer(total)
                super().showPage()
            super().save()

        def _footer(self, total):
            w, _ = A4
            self.setFont(font, 8.5)
            self.setFillGray(0.35)
            self.drawCentredString(w / 2, 22, f"- {self._pageNumber} / {total} -")
            self.drawRightString(w - 40, 22, shop)

    return NumberedCanvas


def _doc(path, title):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate
    return SimpleDocTemplate(path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                             topMargin=16 * mm, bottomMargin=18 * mm, title=title)


def _header(st, story, title, lines):
    from reportlab.platypus import Image, Paragraph, Table, TableStyle
    logo_path = paths.resource_path("assets", "logo_small.png")
    title_p = Paragraph(_esc(title), st["title"])
    try:
        logo = Image(logo_path, width=36, height=36)
        t = Table([[logo, title_p, ""]], colWidths=[46, None, 46])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(t)
    except Exception:  # never break the export for the logo
        story.append(title_p)
    for ln in lines:
        story.append(Paragraph(_esc(ln), st["small"]))


def build_report(rep: Report, path: str) -> None:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
    from reportlab.lib import colors

    st = _styles()
    W = models.won
    s = rep.summary
    story = []
    _header(st, story, f"{rep.shop} 매출 보고서",
            [f"기간: {rep.period}", f"저장한 때: {rep.created:%Y-%m-%d %H:%M}"])
    story.append(Spacer(1, 6))

    best = f"{s['best']} ({s['best_qty']:,}개)" if s["count"] else "-"
    box = Table([["총 매출", "판매 건수", "평균 판매액", "가장 많이 팔린 상품"],
                 [W(s["total"]), f"{s['count']:,}건", W(s["avg"]), Paragraph(_esc(best), st["body"])]],
                colWidths=[40 * mm, 30 * mm, 36 * mm, None])
    box.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), st["font"]),
        ("FONTNAME", (0, 1), (2, 1), st["bold"]),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("FONTSIZE", (0, 1), (2, 1), 13),
        ("LEADING", (0, 1), (2, 1), 16),
        ("BOX", (0, 0), (-1, -1), 1.2, colors.black),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 1), (-1, 1), 6), ("BOTTOMPADDING", (0, 1), (-1, 1), 6),
    ]))
    story.append(box)

    full = 174 * mm
    story.append(Paragraph("상품별 매출 (세트 그대로)", st["h2"]))
    rows = [[x["name"], x["category"], f"{x['qty']:,}", W(x["amount"]), f"{x['share']:.1f}%"]
            for x in rep.by_product]
    rows.append(["합계", "", f"{sum(x['qty'] for x in rep.by_product):,}", W(s["total"]),
                 "100.0%" if rep.by_product else "-"])
    story.append(_table(st, ["상품", "분류", "수량", "매출", "비율"], rows,
                        [full * .38, full * .17, full * .12, full * .2, full * .13],
                        right_cols=(2, 3, 4), total=True))

    story.append(Paragraph("세트별 매출", st["h2"]))
    if rep.by_set:
        rows = [[x["name"], f"{x['qty']:,}", W(x["amount"])] for x in rep.by_set]
        story.append(_table(st, ["세트 이름", "수량", "매출"], rows,
                            [full * .5, full * .2, full * .3], right_cols=(1, 2)))
    else:
        story.append(Paragraph("이 기간에 팔린 세트가 없어요.", st["body"]))

    story.append(Paragraph("날짜별 매출", st["h2"]))
    rows = []
    for x in rep.by_date:
        d = _dt.date.fromisoformat(x["day"])
        rows.append([f"{x['day']}({WEEKDAYS[d.weekday()]})", f"{x['count']:,}건", W(x["amount"])])
    rows.append(["합계", f"{s['count']:,}건", W(s["total"])])
    story.append(_table(st, ["날짜", "판매 건수", "매출"], rows,
                        [full * .4, full * .25, full * .35], right_cols=(1, 2), total=True))

    story.append(Paragraph("결제 방법별 매출", st["h2"]))
    rows = [[x["name"], f"{x['count']:,}건", W(x["amount"]), f"{x['share']:.1f}%"] for x in rep.by_payment]
    story.append(_table(st, ["결제 방법", "판매 건수", "매출", "비율"], rows,
                        [full * .3, full * .2, full * .3, full * .2], right_cols=(1, 2, 3)))

    story.append(Spacer(1, 28))
    story.append(Paragraph("작성자: ________________ (서명)", st["right"]))

    doc = _doc(path, f"{rep.shop} 매출 보고서")
    doc.build(story, canvasmaker=_make_canvas_class(rep.shop, st["font"]))


def export_report(rep: Report, path: str) -> str:
    return atomic_write(path, lambda tmp: build_report(rep, tmp))


def build_slip(conn, slip_id: int, path: str) -> None:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer
    st = _styles()
    W = models.won
    slip = models.get_slip(conn, slip_id)
    if slip is None:
        raise models.UserError("전표를 찾을 수 없어요.")
    items = models.get_slip_items(conn, slip_id)
    shop = models.shop_name(conn)
    created = _dt.datetime.strptime(slip["created_at"], "%Y-%m-%d %H:%M:%S")
    story = []
    lines = [f"전표번호: {slip['slip_no']}",
             f"시간: {created:%Y-%m-%d}({WEEKDAYS[created.weekday()]}) {created:%H:%M:%S}",
             f"결제 방법: {slip['pay_method']}"]
    lines += [f"{k}: {v}" for k, v in models.slip_notes(slip)]
    _header(st, story, f"{shop} 전표", lines)
    story.append(Spacer(1, 8))
    rows, grey = [], []
    for it in items:
        rows.append([("[세트] " if it["is_set"] else "") + it["product_name"], W(it["unit_price"]),
                     f"{it['qty']:,}", W(it["amount"])])
        for p in it["parts"]:
            grey.append(len(rows))
            rows.append([f"    └ {p['product_name']} ×{p['qty']}", "", "", ""])
    full = 174 * mm
    story.append(_table(st, ["상품", "단가", "수량", "금액"], rows,
                        [full * .46, full * .2, full * .12, full * .22], right_cols=(1, 2, 3),
                        grey_rows=grey))
    story.append(Spacer(1, 12))
    story.append(Paragraph(f"합계 {_esc(W(slip['total']))}", st["big"]))
    doc = _doc(path, f"{shop} 전표 {slip['slip_no']}")
    doc.build(story, canvasmaker=_make_canvas_class(shop, st["font"]))


def export_slip(conn, slip_id: int, path: str) -> str:
    return atomic_write(path, lambda tmp: build_slip(conn, slip_id, tmp))


def check_file(path: str, must_contain=()) -> str:
    """Used by tests and --selftest (needs pypdf, a dev-only dependency)."""
    with open(path, "rb") as f:
        if f.read(5) != b"%PDF-":
            raise AssertionError("not a PDF")
    from pypdf import PdfReader
    text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    for s in must_contain:
        if s not in text:
            raise AssertionError(f"missing text: {s}")
    return text
