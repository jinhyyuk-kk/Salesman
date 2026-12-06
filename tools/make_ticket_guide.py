"""입장권 포스기 (카운팅 스타 밤하늘에 펄) 사용법 PDF.

    python tools/make_ticket_guide.py  ->  docs/입장권_포스기_사용법.pdf

Uses the screenshots in docs/screenshots (73~79) and the bundled fonts
(NanumGothic, Jua — both SIL OFL)."""
from __future__ import annotations

import os
import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "assets", "fonts")
SHOTS = os.path.join(ROOT, "docs", "screenshots")
OUT = os.path.join(ROOT, "docs", "입장권_포스기_사용법.pdf")

PINK = colors.HexColor("#7A5560")
GREEN = colors.HexColor("#2E9E7E")
SOFT = colors.HexColor("#FFF0F3")
LINE = colors.HexColor("#E8C9D1")

pdfmetrics.registerFont(TTFont("Nanum", os.path.join(FONTS, "NanumGothic.ttf")))
pdfmetrics.registerFont(TTFont("NanumB", os.path.join(FONTS, "NanumGothicBold.ttf")))
pdfmetrics.registerFont(TTFont("Jua", os.path.join(FONTS, "Jua-Regular.ttf")))
pdfmetrics.registerFontFamily("Nanum", normal="Nanum", bold="NanumB", italic="Nanum", boldItalic="NanumB")

S = {
    "title": ParagraphStyle("title", fontName="Jua", fontSize=30, leading=38, textColor=PINK, alignment=TA_CENTER),
    "sub": ParagraphStyle("sub", fontName="Jua", fontSize=15, leading=22, textColor=GREEN, alignment=TA_CENTER),
    "h1": ParagraphStyle("h1", fontName="Jua", fontSize=19, leading=26, textColor=PINK, spaceBefore=4,
                         spaceAfter=4),
    "body": ParagraphStyle("body", fontName="Nanum", fontSize=10.5, leading=16.5),
    "bul": ParagraphStyle("bul", fontName="Nanum", fontSize=10.5, leading=16.5, leftIndent=12, bulletIndent=2,
                          bulletFontName="Nanum"),
    "small": ParagraphStyle("small", fontName="Nanum", fontSize=9, leading=13, textColor=colors.HexColor("#666666")),
    "cap": ParagraphStyle("cap", fontName="Nanum", fontSize=9, leading=12, textColor=colors.HexColor("#666666"),
                          alignment=TA_CENTER),
    "cell": ParagraphStyle("cell", fontName="Nanum", fontSize=9.5, leading=13),
    "cellb": ParagraphStyle("cellb", fontName="NanumB", fontSize=9.5, leading=13),
}

# (step title, picture file, picture caption, explanation lines)
STEPS = [
    ("다운로드해서 켜기", "78_ticket_download.png", "F5 설정 → [플러그인]: 맨 아래 [커스텀] 카운팅 스타 밤하늘에 펄",
     ["<b>F5 설정 → [플러그인]</b>을 누르고, 맨 아래 <b>카운팅 스타 밤하늘에 펄</b>의 <b>[다운로드]</b>를 눌러요.",
      "<b>F10 입장관리</b>를 눌러도 다운로드 창이 떠요.",
      "빨간 <b>[주의]</b> 글을 꼭 읽어요: 능숙한 개발자 외에 이 기능을 써 코드가 꼬이는 순간 "
      "계약된 기술지원을 제외한 모든 기술지원이 불가합니다!",
      "다운로드는 이 컴퓨터에 바로 깔려요. 인터넷은 필요 없어요."]),
    ("입장권 가격 정하기", "79_ticket_price.png", "켜자마자 뜨는 '입장권 가격' 창",
     ["켜자마자 <b>입장권 가격</b> 창이 떠요. 숫자 자판으로 한 장 가격(예: 3000)을 넣고 <b>[확인]</b>.",
      "숫자가 아니면 \"가격에는 숫자만 넣어 주세요\"라고 다시 물어요. 0원이면 무료로 할지 한 번 더 물어요.",
      "가격은 나중에 <b>F2 상품</b>에서 바꿀 수 있어요. 0원 입장권을 팔 때도 한 번 더 물어요.",
      "어린이 입장권처럼 다른 입장권도 만들 수 있어요. <b>분류를 '입장권'</b>으로 하면 모두 입장권이 돼요."]),
    ("입장권 담기", "73_ticket_sell.png", "F1 판매: 입장권 버튼부터 보여요",
     ["판매 화면이 <b>입장권</b> 버튼부터 열려요.",
      "손님 수만큼 입장권 버튼을 눌러 담아요. (같은 버튼을 또 누르면 수량이 늘어요)",
      "결제 방법(현금/카드/계좌이체)을 고르고 <b>판매 완료 (Enter / F12)</b>를 눌러요."]),
    ("이름 쓰기", "74_ticket_names.png", "입장권 한 장마다 이름 쓰기 (2 / 3 장째)",
     ["입장권 <b>한 장마다</b> 이름 쓰는 창이 떠요. 화면 한글 자판으로 써요.",
      "<b>[다음 ▶]</b>으로 다음 장, <b>[◀ 이전]</b>으로 앞 장을 고칠 수 있어요. 마지막 장은 <b>[발급하기]</b>예요.",
      "이름을 몰라도 괜찮아요 → <b>[이름 없이]</b>.",
      "<b>[판매 취소]</b>를 누르면 아무것도 저장되지 않고, 장바구니는 그대로 남아요."]),
    ("입장권 번호 받기", "75_ticket_issued.png", "발급된 번호와 이름",
     ["\"입장권 3장 발급! 007번 한별 …\"처럼 <b>입장권 번호</b>가 나와요.",
      "이 번호를 입장권이나 팔찌에 적어 주세요. 창은 <b>[확인]</b>을 누를 때까지 떠 있어요.",
      "번호는 <b>매일 001번</b>부터 시작해요.",
      "판 것과 입장권은 <b>한 번에</b> 저장돼요. 산 순간이 <b>첫 입장</b>이에요."]),
    ("재입장과 나감 관리", "76_entry_manage.png", "F10 입장관리: 번호로 재입장",
     ["<b>F10 입장관리</b>를 눌러요.",
      "숫자 자판으로 <b>번호</b>(예: 7)를 누르거나 <b>이름</b>을 쓰고 <b>[재입장]</b>.  "
      "→ \"007번 한별 님 14시 02분 재입장 (1번째)\"",
      "나갈 때 <b>[나감]</b>을 누르면 '지금 안에 ○명'이 맞게 나와요. (안 눌러도 돼요)",
      "목록: 번호 · 이름 · 산 시각 · 마지막 입장 · <b>재입장 횟수</b> · 지금(안/밖). "
      "줄을 누르면 그 입장권의 입장·나감 시간이 모두 나와요.",
      "이름을 잘못 썼으면 줄을 누르고 <b>[이름 고치기]</b>. <b>◀ ▶</b>로 지난 날도 볼 수 있어요."]),
    ("켜고 끄기", "77_ticket_setting.png", "F5 설정: '입장권 포스기' 체크",
     ["보통 포스기로 다시 쓰려면 <b>F5 설정</b>에서 <b>'입장권 포스기'</b> 체크를 꺼요.",
      "다시 켜면 입장권 포스기로 돌아와요. 기록은 그대로 남아 있어요."]),
]

TIPS = [
    "누를 때마다 바로 저장돼요. 프로그램이 꺼지거나 정전이 나도 기록은 남아요.",
    "전표를 취소(F3 전표)하면 그 입장권은 더 쓸 수 없어요. (\"취소된 전표라서 쓸 수 없어요\")",
    "같은 이름이 두 명이면 이름으로는 못 찾아요. 그럴 땐 <b>번호</b>로 넣어 주세요.",
    "다른 노트북(계산 기기)에서 판 입장권은 아직 번호가 안 생겨요. 입장권은 관리자 노트북에서 팔아 주세요.",
    "테이블 번호 기능과는 따로 돌아가요.",
]


def shot(name, width):
    from PIL import Image as PILImage
    path = os.path.join(SHOTS, name)
    with PILImage.open(path) as im:
        w, h = im.size
    img = Image(path, width=width, height=width * h / w)
    t = Table([[img]], colWidths=[width + 4])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 2),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return t


def bullets(lines):
    return [Paragraph(x, S["bul"], bulletText="•") for x in lines]


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Nanum", 8.5)
    canvas.setFillColor(colors.HexColor("#888888"))
    canvas.drawCentredString(A4[0] / 2, 10 * mm, f"- {doc.page}쪽 -   입장권 포스기 사용법 (카운팅 스타 밤하늘에 펄)")
    canvas.restoreState()


def build(out=OUT):
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title="입장권 포스기 사용법", author="매출 전표기")
    full = A4[0] - 36 * mm
    story = [Spacer(1, 6 * mm)]
    logo = os.path.join(ROOT, "assets", "logo.png")
    if os.path.exists(logo):
        story += [Image(logo, width=26 * mm, height=26 * mm), Spacer(1, 3 * mm)]
    story += [Paragraph("입장권 포스기 사용법", S["title"]), Spacer(1, 2 * mm),
              Paragraph("★ 카운팅 스타 밤하늘에 펄 ★", S["sub"]), Spacer(1, 7 * mm),
              Paragraph("이 기능을 켜면 매출 전표기가 <b>입장권 파는 포스기</b>로 바뀌어요. "
                        "입장권을 팔 때마다 <b>입장권 번호</b>와 <b>이름</b>이 생기고, "
                        "다시 들어올 때마다 <b>몇 번 재입장했는지</b> 기록돼요.", S["body"]),
              Spacer(1, 6 * mm), Paragraph("사진 목록", S["h1"])]
    rows = [[Paragraph("순서", S["cellb"]), Paragraph("할 일", S["cellb"]), Paragraph("사진에 나온 화면", S["cellb"])]]
    for i, (title, _, cap, _) in enumerate(STEPS, 1):
        rows.append([Paragraph(f"{i}", S["cell"]), Paragraph(title, S["cellb"]), Paragraph(cap, S["cell"])])
    t = Table(rows, colWidths=[14 * mm, 38 * mm, full - 52 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), SOFT), ("GRID", (0, 0), (-1, -1), 0.6, LINE),
                           ("ALIGN", (0, 0), (0, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [t, Spacer(1, 6 * mm), Paragraph("알아 둘 것", S["h1"])] + bullets(TIPS)
    story.append(PageBreak())

    width = full - 4
    for i, (title, pic, cap, lines) in enumerate(STEPS, 1):
        block = [Paragraph(f"{i}. {title}", S["h1"])] + bullets(lines) + [
            Spacer(1, 3 * mm), shot(pic, width), Spacer(1, 1.5 * mm), Paragraph(f"사진 {i}. {cap}", S["cap"]),
            Spacer(1, 7 * mm)]
        story.append(KeepTogether(block))
    tmp = out + ".tmp"
    doc.filename = tmp
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    os.replace(tmp, out)
    return out


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else OUT))
