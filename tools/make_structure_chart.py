"""Draw docs/프로그램_구조도.png: the whole program on one picture.

Every name here was copied from the code (main_window F-keys, plugins.PLUGINS,
devices.ROLE_NAMES, tab_report.VIEWS, retro.SKIN_NAMES). Rendered as HTML with the
bundled fonts through the dev container's Playwright (Node) Chromium.
Run: python tools/make_structure_chart.py
"""
from __future__ import annotations

import html
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "프로그램_구조도.png"
FONTS = ROOT / "assets" / "fonts"

from app.plugins import BASIC, PLUGINS                # noqa: E402
from app.devices import ROLE_NAMES                    # noqa: E402
from app.ui.tab_report import VIEWS                   # noqa: E402
from app.ui.retro import SKIN_NAMES                   # noqa: E402

# (key, title, colour, items)
SCREENS = [
    ("F1", "판매하기", "#4C9AFF", ["빠른 상품 버튼 (1~9 숫자키)", "분류 고르기", "장바구니 + − 삭제",
                                 "F8 수량 · F6 할인", "세트 음료 고르기", "받은 금액 · 거스름돈",
                                 "F12 판매 완료 → 주문 번호"]),
    ("F2", "상품 관리", "#36B37E", ["일반 상품 추가·고치기·숨기기", "F9 세트 메뉴 (할인 표시)",
                                  "빠른 버튼 순서 ▲▼", "엑셀로 상품 넣기 / 빈 양식", "재고 · 재고 알림"]),
    ("F3", "전표 보기", "#FFAB00", ["날짜 고르기 (오늘·어제)", "전표 내용 보기", "전표 취소 (비밀번호)",
                                  "환불하기", "이 전표 출력하기", "200개씩 더 보기"]),
    ("F4", "매출 정리", "#FF5630", ["오늘·이번 주·이번 달·기간", "합계·건수·평균·인기 상품",
                                  " · ".join(t for _, t in VIEWS[:3]),
                                  " · ".join(t for _, t in VIEWS[3:]),
                                  "세트 그대로 / 구성품으로 풀기", "엑셀 · 한글 · PDF로 저장"]),
    ("F5", "설정", "#6554C0", ["가게 이름 · 계산 방법", "관리자 비밀번호", "백업 / 백업 불러오기",
                             "화면 스킨 · 캐릭터 그림", "터치 자판 (자동)", "포스기 모드 · 업데이트",
                             "플러그인 · 연결된 기기", "데이터 불러오기 (zip)"]),
]
START = ["스플래시 (불러오는 중)", "처음: 비밀번호 만들기 (두 번 입력)", "다음부터: 비밀번호 넣기",
         "못 끝낸 장바구니 불러오기"]
SAFETY = ["장바구니 누를 때마다 자동 저장", "멈춤 감시 (5초) → 오류 기록", "30분마다 · 끌 때 자동 백업",
          "오류는 쉬운 말로만 보여 주기", "인터넷 없이 동작"]
EXPORTS = ["엑셀 (.xlsx)", "한글 (.hwpx)", "PDF (.pdf)", "엑셀 상품 넣기 (.xlsx)"]
EXTRA_KEYS = ["F6 할인", "F7 테이블", "F8 수량", "F9 세트", "F10 입장관리", "F11 전체 화면", "F12 판매완료"]


def card(title, color, items, tag=""):
    lis = "".join(f"<li>{html.escape(i)}</li>" for i in items)
    tag = f'<span class="tag">{html.escape(tag)}</span>' if tag else ""
    return (f'<div class="card" style="--c:{color}"><div class="head">{tag}{html.escape(title)}</div>'
            f"<ul>{lis}</ul></div>")


def page() -> str:
    screens = "".join(card(t, c, items, k) for k, t, c, items in SCREENS)
    plugins = "".join(
        f'<div class="pl"><b>{html.escape(name)}</b><span>{html.escape(desc)}</span></div>'
        for name, desc in PLUGINS.values()) + "".join(
        f'<div class="pl basic"><b>[기본] {html.escape(name)}</b><span>{html.escape(desc)} · 다운로드 필요 없음</span></div>'
        for name, desc in BASIC.values())
    roles = "".join(f"<span class='chip'>{html.escape(n)}</span>"
                    for k, n in ROLE_NAMES.items() if k)
    skins = "".join(f"<span class='chip'>{html.escape(n)}</span>" for n in SKIN_NAMES.values())
    keys = "".join(f"<span class='chip key'>{html.escape(k)}</span>" for k in EXTRA_KEYS)
    f = FONTS.as_uri()
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{{font-family:Nanum;font-weight:normal;src:url('{f}/NanumGothic.ttf') format('truetype')}}
@font-face{{font-family:Nanum;font-weight:bold;src:url('{f}/NanumGothicBold.ttf')}}
@font-face{{font-family:Jua;src:url('{f}/Jua-Regular.ttf')}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{width:1800px;background:#F4F6FA;font-family:Nanum,'Noto Sans','DejaVu Sans',sans-serif;color:#172B4D;padding:34px 40px 30px}}
h1{{font-family:Jua;font-weight:normal;font-size:50px;text-align:center}}
.sub{{text-align:center;color:#5E6C84;font-size:20px;margin:6px 0 22px}}
.top{{display:flex;justify-content:center;align-items:center;gap:26px}}
.root{{background:#172B4D;color:#fff;font-family:Jua;font-size:40px;padding:16px 46px;border-radius:18px;
      box-shadow:0 5px 0 #091E42}}
.side{{background:#fff;border:3px solid #DFE1E6;border-radius:14px;padding:10px 16px;font-size:17px;width:390px}}
.side b{{font-family:Jua;font-weight:normal;font-size:22px;display:block;margin-bottom:4px}}
.side li{{margin-left:20px;line-height:1.5}}
.arrow{{font-size:34px;color:#97A0AF}}
.line{{height:34px;width:4px;background:#97A0AF;margin:0 auto}}
.bar{{height:4px;background:#97A0AF;margin:0 150px}}
.label{{font-family:Jua;font-size:26px;margin:14px 0 8px}}
.grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:16px}}
.card{{background:#fff;border-radius:14px;border:3px solid var(--c);overflow:hidden;position:relative}}
.card::before{{content:"";position:absolute;top:-22px;left:50%;width:4px;height:22px;background:#97A0AF}}
.head{{background:var(--c);color:#fff;font-family:Jua;font-size:28px;padding:9px 12px;display:flex;
      align-items:center;gap:10px}}
.tag{{background:#fff;color:var(--c);border-radius:8px;font-size:20px;padding:1px 8px}}
.card ul{{padding:10px 12px 12px 30px;font-size:18px;line-height:1.6}}
.row{{display:grid;grid-template-columns:1.55fr 1fr;gap:16px;margin-top:6px}}
.box{{background:#fff;border-radius:14px;border:3px solid #DFE1E6;padding:12px 16px}}
.box h2{{font-family:Jua;font-weight:normal;font-size:26px;margin-bottom:8px}}
.pls{{display:grid;grid-template-columns:1fr 1fr;gap:8px}}
.pl{{background:#FFF7E6;border:2px solid #FFC400;border-radius:10px;padding:7px 10px;font-size:16px}}
.pl b{{display:block;font-size:18px}}
.pl span{{color:#5E6C84}}
.pl.basic{{background:#E3FCEF;border-color:#36B37E}}
.note{{font-size:15px;color:#BF2600;margin-top:8px}}
.chips{{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:6px}}
.chip{{background:#EAE6FF;border-radius:20px;padding:4px 12px;font-size:17px}}
.chip.key{{background:#172B4D;color:#fff;font-weight:bold}}
.small{{font-size:16px;color:#5E6C84;margin-bottom:10px}}
.bottom{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px;margin-top:16px}}
.box li{{margin-left:22px;font-size:18px;line-height:1.6}}
</style></head><body>
<h1>매출 전표기 한눈에 보기</h1>
<div class="sub">행사·매점·부스에서 물건을 팔고, 판 내용을 정리하는 프로그램 · 인터넷 없이 컴퓨터 한 대로 써요</div>
<div class="top">
  <div class="side"><b>① 켜면 먼저</b><ul>{''.join(f'<li>{html.escape(s)}</li>' for s in START)}</ul></div>
  <div class="arrow">➜</div>
  <div class="root">매출 전표기</div>
  <div class="arrow">➜</div>
  <div class="side"><b>② F키로 바로 하기</b><div class="chips">{keys}</div></div>
</div>
<div class="line"></div><div class="bar"></div>
<div style="height:22px"></div>
<div class="grid">{screens}</div>
<div class="row">
  <div class="box"><h2>🧩 플러그인 (설정 → [다운로드]로 켜는 추가 기능)</h2><div class="pls">{plugins}</div>
    <div class="note">⚠ 능숙한 개발자 외에 직접 코드를 바꾸면 기술지원이 어려워요.</div></div>
  <div class="box"><h2>💻 다른 노트북 연결 (연결 기기)</h2>
    <div class="small">관리자 노트북이 다른 노트북에 역할을 줘요 (최대 10대)</div>
    <div class="chips">{roles}</div>
    <h2 style="margin-top:10px">🎨 화면 스킨</h2><div class="chips">{skins}</div></div>
</div>
<div class="bottom">
  <div class="box"><h2>🛡 안 사라지게 지켜 주는 것</h2><ul>{''.join(f'<li>{html.escape(s)}</li>' for s in SAFETY)}</ul></div>
  <div class="box"><h2>📄 파일로 내보내기 · 넣기</h2><ul>{''.join(f'<li>{html.escape(s)}</li>' for s in EXPORTS)}</ul></div>
  <div class="box"><h2>📁 저장되는 곳</h2><ul><li>프로그램 옆 data 폴더</li><li>판매 기록 sales.db</li>
    <li>백업 data/backup (최근 10개)</li><li>오류 기록 error.log</li></ul></div>
</div>
</body></html>"""


RENDER = """
const {chromium} = require('playwright');
(async () => {
  const b = await chromium.launch();
  const pg = await b.newPage({viewport: {width: 1800, height: 1000}, deviceScaleFactor: 1});
  await pg.goto(process.argv[1]);
  await pg.evaluate(() => document.fonts.ready);
  await pg.screenshot({path: process.argv[2], fullPage: true});
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def main() -> None:
    import subprocess
    tmp = OUT.with_suffix(".html")
    tmp.write_text(page(), encoding="utf-8")
    try:
        # Playwright + Chromium come with the dev container's Node tools.
        subprocess.run(["node", "-e", RENDER, tmp.as_uri(), str(OUT)], check=True,
                       env={**os.environ, "NODE_PATH": os.environ.get("NODE_PATH", "/opt/node-tools/node_modules")})
    finally:
        tmp.unlink(missing_ok=True)
    from PIL import Image
    im = Image.open(OUT)
    im.convert("RGB").save(OUT, optimize=True)
    print(OUT, im.size, OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
