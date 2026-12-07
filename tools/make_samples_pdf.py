"""화면 샘플 PDF (A4 가로): one big screenshot per page with a short caption.

    python tools/make_samples_pdf.py  ->  docs/화면_샘플.pdf

Uses the screenshots in docs/screenshots and the bundled fonts
(NanumGothic, Jua — both SIL OFL)."""
from __future__ import annotations

import os
import sys

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "assets", "fonts")
SHOTS = os.path.join(ROOT, "docs", "screenshots")
OUT = os.path.join(ROOT, "docs", "화면_샘플.pdf")

PAGE = landscape(A4)
INK = colors.HexColor("#333333")
GREY = colors.HexColor("#777777")
ACCENT = colors.HexColor("#2E9E7E")
LINE = colors.HexColor("#D9D9D9")

# (section, [(file, title, caption), ...])
SECTIONS = [
    ("판매하기", [
        ("01_sell.png", "판매 화면", "상품 버튼을 누르면 오른쪽 장바구니에 담겨요. 같은 버튼을 또 누르면 수량이 늘어요."),
        ("02_sell_set.png", "세트 담기", "세트를 담으면 안에 든 상품이 아래에 작게 보여요."),
        ("12_set_menu.png", "세트 음료 고르기", "버거세트를 누르면 음료를 골라요. (콜라 / 사이다 / 오렌지주스)"),
        ("15_set_group.png", "세트를 버튼 하나로", "세트 → 메뉴 → 음료 순서로 골라요."),
        ("14_festival_sell.png", "받은 금액 넣기", "숫자 자판으로 받은 돈을 넣으면 거스름돈이 바로 나와요."),
        ("25_discount.png", "할인", "원 빼기나 % 빼기로 할인해요. 할인 뒤 합계가 바로 보여요."),
        ("08_small.png", "작은 화면 (800×600)", "화면이 작아도 합계와 아래 F키 줄은 그대로 보여요."),
    ]),
    ("상품 관리", [
        ("09_products.png", "일반 상품", "이름, 가격, 분류, 빠른 버튼을 정해요."),
        ("03_sets.png", "세트 메뉴", "정가 합계와 세트 가격, 얼마 할인인지 보여요."),
        ("13_categories.png", "분류", "음료, 과자처럼 상품을 나누는 이름을 관리해요."),
        ("04_import.png", "엑셀로 상품 넣기", "넣기 전에 미리 보여 줘요. 문제 있는 줄은 빨간 글씨로 알려 줘요."),
        ("72_touch_keyboard_hangul.png", "화면 한글 자판", "키보드가 없어도 손가락으로 상품 이름을 쓸 수 있어요."),
    ]),
    ("전표와 매출", [
        ("10_slips.png", "전표 보기", "날짜별로 판 기록을 보고, 누르면 안에 든 상품이 보여요."),
        ("26_refund.png", "환불", "돌려줄 상품과 수량을 고르면 환불할 금액이 나와요."),
        ("05_report.png", "매출 정리", "총 매출, 판매 건수, 상품별 매출과 비율을 보여 줘요."),
        ("22_file_picker.png", "보고서 저장", "엑셀, 한글, PDF로 저장할 곳을 골라요."),
    ]),
    ("손님 화면 · 테이블 · 주방", [
        ("16_customer.png", "손님 화면", "손님 쪽 화면에 산 것과 받을 금액이 보여요."),
        ("17_customer_idle.png", "손님 화면 (기다릴 때)", "손님이 없을 때는 오늘의 메뉴가 보여요."),
        ("18_customer_done.png", "손님 화면 (계산 끝)", "주문 번호와 거스름돈을 크게 보여 줘요."),
        ("20_customer_setup.png", "손님 화면 준비", "다른 노트북에서 연결 번호를 넣고 시작해요."),
        ("27_tables.png", "테이블", "어느 테이블이 사용 중이고 비어 있는지 보여요."),
        ("30_table_character.png", "테이블 캐릭터", "테이블마다 캐릭터 그림을 골라요."),
        ("28_table_manager.png", "테이블 관리 화면", "다른 노트북을 테이블 관리용으로 써요."),
        ("29_kitchen_alert.png", "주방 알림", "새 주문이 들어오면 주방 화면에 크게 떠요."),
    ]),
    ("설정", [
        ("07_login.png", "관리자 확인", "켤 때 비밀번호를 넣어요. 손가락으로 누르는 숫자 자판도 있어요."),
        ("11_settings.png", "설정", "가게 이름, 계산 방법, 백업, 플러그인, 화면 스킨을 한 화면에서 정해요."),
        ("19_link_settings.png", "다른 노트북 연결", "같은 와이파이에서 연결 번호로 손님 화면을 연결해요."),
        ("23_schedule.png", "행사 날 자동 켜기", "정한 날 컴퓨터를 켜면 이 프로그램만 켜져요."),
        ("24_festival_notice.png", "행사 날 알림", "7초 뒤에 다른 프로그램을 닫고 매출 전표기만 켜요."),
        ("21_message_box.png", "확인 창", "지우기처럼 되돌리기 어려운 일은 한 번 더 물어봐요."),
        ("62_skin_cafe.png", "카페 스킨", "화면 색을 바꿀 수 있어요."),
        ("62_skin_ocean.png", "바다 스킨", "편의점, 귀여운, 레트로, 바다, 카페 스킨이 있어요."),
    ]),
    ("입장권 포스기 (카운팅 스타 밤하늘에 펄)", [
        ("78_ticket_download.png", "플러그인 다운로드", "[다운로드]를 누르면 이 컴퓨터에 바로 깔려요. 빨간 [주의] 글을 꼭 읽어요."),
        ("79_ticket_price.png", "입장권 가격", "켜자마자 입장권 한 장 가격을 물어봐요."),
        ("73_ticket_sell.png", "입장권 팔기", "판매 화면이 입장권 버튼부터 보여요."),
        ("74_ticket_names.png", "이름 쓰기", "입장권 한 장마다 이름을 써요."),
        ("75_ticket_issued.png", "입장권 번호", "발급된 번호와 이름이 나와요."),
        ("76_entry_manage.png", "입장 관리", "번호나 이름으로 재입장과 나감을 기록해요."),
    ]),
]


def _fonts():
    pdfmetrics.registerFont(TTFont("Nanum", os.path.join(FONTS, "NanumGothic.ttf")))
    pdfmetrics.registerFont(TTFont("NanumB", os.path.join(FONTS, "NanumGothicBold.ttf")))
    pdfmetrics.registerFont(TTFont("Jua", os.path.join(FONTS, "Jua-Regular.ttf")))


def _image_box(c, path, x, y, w, h):
    """Draw the picture as big as fits in (x, y, w, h), centred, with a thin border."""
    from PIL import Image
    with Image.open(path) as im:
        iw, ih = im.size
    scale = min(w / iw, h / ih)
    dw, dh = iw * scale, ih * scale
    dx, dy = x + (w - dw) / 2, y + (h - dh) / 2
    c.drawImage(path, dx, dy, dw, dh)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.8)
    c.rect(dx, dy, dw, dh)


def _footer(c, page):
    c.setFont("Nanum", 8.5)
    c.setFillColor(GREY)
    c.drawCentredString(PAGE[0] / 2, 8 * mm, f"- {page} -   매출 전표기 화면 샘플")


def build(out=OUT, ticket=True):
    # ticket=False: the 입장권 포스기 pages (a custom plugin for one class) are left out
    sections = [s for s in SECTIONS if ticket or not s[0].startswith("입장권")]
    from reportlab.pdfgen import canvas
    _fonts()
    missing = [f for _, items in sections for f, _, _ in items if not os.path.exists(os.path.join(SHOTS, f))]
    if missing:
        raise SystemExit("사진이 없어요: " + ", ".join(missing))
    tmp = out + ".tmp"
    c = canvas.Canvas(tmp, pagesize=PAGE)
    c.setTitle("매출 전표기 화면 샘플")
    c.setAuthor("매출 전표기")
    W, H = PAGE
    m = 14 * mm

    # cover
    logo = os.path.join(ROOT, "assets", "logo.png")
    if os.path.exists(logo):
        c.drawImage(logo, W / 2 - 18 * mm, H - 78 * mm, 36 * mm, 36 * mm, mask="auto")
    c.setFillColor(INK)
    c.setFont("Jua", 34)
    c.drawCentredString(W / 2, H - 98 * mm, "매출 전표기 화면 샘플")
    c.setFont("Nanum", 12)
    c.setFillColor(GREY)
    total = sum(len(items) for _, items in sections)
    c.drawCentredString(W / 2, H - 110 * mm, f"실제 프로그램 화면 {total}장 (1024×768 화면 기준)")
    y = H - 128 * mm
    n = 1
    for section, items in sections:
        c.setFont("NanumB", 11.5)
        c.setFillColor(ACCENT)
        c.drawString(W / 2 - 60 * mm, y, section)
        c.setFont("Nanum", 11)
        c.setFillColor(INK)
        c.drawRightString(W / 2 + 60 * mm, y, f"{n} ~ {n + len(items) - 1}번 사진")
        n += len(items)
        y -= 7.5 * mm
    c.setFont("Nanum", 8.5)
    c.setFillColor(GREY)
    c.drawCentredString(W / 2, 14 * mm, "사진은 연습용 예시 데이터로 찍었어요. 리눅스에서 찍어서 Windows와 글꼴이 조금 달라요.")
    c.showPage()

    page, n = 2, 1
    for section, items in sections:
        for f, title, caption in items:
            c.setFont("Nanum", 10)
            c.setFillColor(ACCENT)
            c.drawString(m, H - m - 2 * mm, section)
            c.setFont("Jua", 20)
            c.setFillColor(INK)
            c.drawString(m, H - m - 11 * mm, f"{n}. {title}")
            c.setFont("Nanum", 11.5)
            c.setFillColor(colors.HexColor("#555555"))
            c.drawString(m, H - m - 18.5 * mm, caption)
            top = H - m - 23 * mm
            _image_box(c, os.path.join(SHOTS, f), m, 14 * mm, W - 2 * m, top - 14 * mm)
            _footer(c, page)
            c.showPage()
            page += 1
            n += 1
    c.save()
    os.replace(tmp, out)
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--no-ticket"]
    print(build(args[0] if args else OUT, ticket="--no-ticket" not in sys.argv))
