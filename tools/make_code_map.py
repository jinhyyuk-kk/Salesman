"""Make the data for the site's 3D code map (get-to-salesman/code-map.html).

Every file of the program becomes a ball; every `import` between two files
becomes a line. The imports are read from the real code with `ast`, so the
map always matches the code. Run it again after the code changes:

    python tools/make_code_map.py ../get-to-salesman/code-map-data.js
"""
from __future__ import annotations

import ast
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# group id -> (Korean name, colour)
GROUPS = {
    "start": ("시작·안전", "#7a4fc4"),
    "screen": ("화면 (탭·창)", "#2f6fd6"),
    "data": ("저장·계산", "#1f8a5b"),
    "file": ("파일 (엑셀·한글·PDF)", "#d99a00"),
    "link": ("와이파이 연결", "#e8572a"),
    "extra": ("플러그인·기타", "#c2185b"),
    "look": ("모양·입력", "#5b6068"),
}

# module -> (group, Korean name, what it does in simple words)
INFO = {
    "main": ("start", "시작 파일", "프로그램을 켜면 제일 먼저 실행돼요. 로그인 창을 띄우고 메인 창을 열어요."),
    "paths": ("start", "폴더 위치", "data 폴더, 그림·글꼴 같은 파일이 어디 있는지 알려 줘요."),
    "guard": ("start", "멈춤 감시", "프로그램이 5초 넘게 멈추거나 오류가 나면 error.log에 적어요."),
    "selftest": ("start", "자동 검사", "창 없이 판매·저장·내보내기를 한 번 해 보고 잘 되는지 검사해요."),
    "demo": ("start", "예시 데이터", "화면 사진과 속도 검사에 쓰는 가짜 판매 기록을 만들어요."),
    "ui.login": ("start", "비밀번호 화면", "처음엔 비밀번호를 만들고, 다음부터는 비밀번호를 넣어요."),
    "ui.splash": ("start", "시작 그림", "켜질 때 나오는 그림과 불러오는 막대예요."),
    "ui.main_window": ("screen", "메인 창", "위쪽 상태 줄, 탭, 아래 F키 줄. 모든 화면과 연결을 이어 주는 중심이에요."),
    "ui.tab_sell": ("screen", "① 판매하기", "상품 버튼, 장바구니, 합계. F12로 판매를 끝내요."),
    "ui.pay_dialog": ("screen", "받은 금액 창", "받은 돈을 넣으면 거스름돈을 계산해요."),
    "ui.discount_dialog": ("screen", "할인 창", "주문 전체를 몇 원 또는 몇 % 깎아요."),
    "ui.tab_products": ("screen", "② 상품 관리", "상품·세트 메뉴를 넣고 고치고 숨겨요. 엑셀로 넣기도 여기서."),
    "ui.tab_slips": ("screen", "③ 전표 보기", "날짜별 판매 기록, 전표 취소, 환불, 한 장 출력."),
    "ui.refund_dialog": ("screen", "환불 창", "전표에서 몇 개를 돌려줄지 골라요."),
    "ui.tab_report": ("screen", "④ 매출 정리", "기간별 합계와 순위, 엑셀·한글·PDF로 저장."),
    "ui.tab_settings": ("screen", "⑤ 설정", "가게 이름, 비밀번호, 백업, 연결, 플러그인 등."),
    "db": ("data", "저장소", "판매 기록 파일(sales.db)을 열고, 표를 만들고, 백업해요."),
    "models": ("data", "상품·전표", "상품, 세트, 전표를 저장하고 꺼내요. 거의 모든 곳이 써요."),
    "cart": ("data", "장바구니", "담은 상품과 합계. 누를 때마다 저장돼서 꺼져도 안 사라져요."),
    "report": ("data", "매출 계산", "날짜별·상품별 합계를 계산해요."),
    "worker": ("data", "뒤에서 일하기", "오래 걸리는 일을 뒤에서 해서 화면이 안 멈추게 해요."),
    "tables": ("data", "테이블 1~8번", "빈 테이블을 골라 주고, 비우고, 사용 중으로 바꿔요."),
    "stock": ("data", "재고 표시", "재고 부족·다 떨어짐 표시와 대신 권할 메뉴."),
    "presets": ("data", "예시 메뉴", "처음 켰을 때 넣어 주는 예시 메뉴."),
    "importer": ("file", "엑셀로 상품 넣기", "엑셀 파일을 읽어 상품·세트를 한 번에 넣어요. 빈 양식도 만들어요."),
    "export_excel": ("file", "엑셀 저장", "매출을 엑셀(.xlsx) 파일로 만들어요."),
    "export_hwpx": ("file", "한글 저장", "매출을 한글(.hwpx) 파일로 만들어요."),
    "export_pdf": ("file", "PDF 저장", "매출을 PDF로 만들어요. 한글 글꼴을 넣어서 깨지지 않아요."),
    "fileio": ("file", "안전하게 쓰기", "파일을 반쯤 쓰다 멈춰도 망가지지 않게 저장해요."),
    "owner": ("file", "가게 데이터 zip", "가게 메뉴·설정이 든 zip 파일을 읽어요."),
    "ui.owner_ui": ("file", "데이터 불러오기 창", "zip을 골라 가게 데이터를 한 번에 넣어요."),
    "ui.filepick": ("file", "파일 고르기 창", "열 파일이나 저장할 곳을 고르는 창."),
    "link": ("link", "와이파이 통신", "같은 와이파이의 노트북끼리 주문·테이블·재고를 주고받아요."),
    "devices": ("link", "연결 기기", "다른 노트북에 역할(계산·주방·테이블 관리자…)을 줘요."),
    "ui.device_ui": ("link", "연결 기기 창", "노트북마다 권한을 고르는 창과 대기 화면."),
    "ui.table_ui": ("link", "테이블 화면", "F7 테이블 창, 테이블 관리자(서빙·문지기)와 주방 화면."),
    "ui.second_screen": ("link", "두 번째 화면", "계산원이 보는 테이블 현황과 혼잡도."),
    "ui.customer": ("link", "손님 화면", "손님 쪽에서 담긴 메뉴와 합계를 보여 줘요."),
    "ui.stock_ui": ("link", "재고 알림 창", "주방에서 재고 알림을 보내고, 계산대에 알림을 띄워요."),
    "sound": ("link", "알림 소리", "주문이 오면 '딩동' 소리를 내요."),
    "table_chars": ("link", "테이블 캐릭터", "테이블마다 넣은 그림을 보내요."),
    "plugins": ("extra", "플러그인 목록", "어떤 추가 기능을 받았는지 기억해요."),
    "ui.plugin_ui": ("extra", "플러그인 창", "[다운로드] 버튼과 주의 문구."),
    "counting": ("extra", "입장권 (커스텀)", "한 반을 위한 입장권 기능의 계산 부분."),
    "ui.counting_ui": ("extra", "입장권 화면 (커스텀)", "입장권 이름 쓰기, 입장 관리 화면."),
    "autostart": ("extra", "행사날 자동 시작", "정한 날 컴퓨터를 켜면 이 프로그램만 켜요."),
    "ui.autostart_ui": ("extra", "자동 시작 창", "날짜를 고르는 창."),
    "kiosk": ("extra", "포스기 모드", "다른 프로그램을 모두 끄고 이 프로그램만 보여 줘요."),
    "power": ("extra", "절전 막기", "노트북이 잠들지 않고 빠르게 돌게 해요."),
    "updater": ("extra", "업데이트", "인터넷이 될 때 새 버전을 받아요."),
    "ui.update_ui": ("extra", "업데이트 창", "새 버전 받기 화면."),
    "characters": ("extra", "캐릭터 그림", "마스코트 대신 넣은 내 그림."),
    "ui.character_ui": ("extra", "캐릭터 버튼", "그림 넣기·폴더 열기 버튼."),
    "ui.retro": ("look", "모양 (스킨)", "색, 글꼴, 버튼 모양이 다 여기 있어요. 거의 모든 화면이 써요."),
    "ui.dialogs": ("look", "알림 창", "'정말 지울까요?' 같은 작은 창들."),
    "ui.touchkb": ("look", "터치 자판", "터치 화면에서 글자를 넣는 화면 자판."),
    "ui.touchpad": ("look", "비밀번호 버튼", "손가락으로 비밀번호를 넣는 버튼."),
}

SKIP = {"ui.shots"}       # screenshot tool for development only

# "Follow the path" buttons: how data moves for one job (in order).
PATHS = [
    ("판매 한 번", ["ui.tab_sell", "ui.pay_dialog", "cart", "models", "db", "tables", "ui.main_window", "link",
                 "ui.table_ui"],
     "판매 화면 → 받은 금액 → 장바구니 → 전표 저장 → 빈 테이블 배정 → 와이파이로 주방·서빙 화면에"),
    ("테이블 비우기 (문지기)", ["ui.table_ui", "link", "ui.main_window", "tables", "db"],
     "출구 노트북에서 테이블을 누름 → 와이파이 → 계산대가 받아서 → 테이블을 비우고 저장"),
    ("주방 재고 알림", ["ui.stock_ui", "link", "ui.main_window", "stock", "models"],
     "주방 [재고 알림] → 와이파이 → 계산대 → 재고 표시 저장 → 판매 버튼에 [품절]"),
    ("매출을 엑셀로", ["ui.tab_report", "worker", "report", "export_excel", "fileio"],
     "매출 정리 → 뒤에서 일하기 → 합계 계산 → 엑셀 만들기 → 안전하게 저장"),
    ("켜질 때", ["main", "ui.splash", "ui.login", "guard", "ui.main_window", "cart"],
     "시작 → 시작 그림 → 비밀번호 → 멈춤 감시 켜기 → 메인 창 → 못 끝낸 장바구니 불러오기"),
]


def mod_name(path: str) -> str:
    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
    if rel == "main.py":
        return "main"
    return rel[len("app/"):-3].replace("/", ".")


def imports_of(path: str, me: str, known: set[str]) -> set[str]:
    tree = ast.parse(open(path, encoding="utf-8").read())
    pkg = "ui" if me.startswith("ui.") else ""          # package of this file inside app/
    out: set[str] = set()

    def add(name: str):
        if name in known and name != me:
            out.add(name)

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 0:
                mod = node.module or ""
                if mod == "app" or mod.startswith("app."):
                    base = mod[4:] if mod.startswith("app.") else ""
                    for a in node.names:
                        add(f"{base}.{a.name}".strip(".") if base else a.name)
                        add(base)
                continue
            if me == "main":
                continue
            # relative: level 1 = this package, level 2 = app/
            base_pkg = pkg if node.level == 1 else ""
            if node.level >= 2 and pkg:
                base_pkg = ""
            mod = node.module or ""
            full = ".".join(p for p in (base_pkg, mod) if p)
            if mod:
                add(full)
            for a in node.names:
                add(".".join(p for p in (full, a.name) if p))
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.startswith("app."):
                    add(a.name[4:])
    return out


def build() -> dict:
    files = [os.path.join(ROOT, "main.py")] + sorted(glob.glob(os.path.join(ROOT, "app", "*.py"))) + \
        sorted(glob.glob(os.path.join(ROOT, "app", "ui", "*.py")))
    files = [f for f in files if not f.endswith("__init__.py")]
    names = {mod_name(f): f for f in files}
    names = {k: v for k, v in names.items() if k not in SKIP}
    known = set(names)
    missing = sorted(known - set(INFO))
    if missing:
        raise SystemExit(f"no Korean description for: {missing}")
    nodes, links = [], []
    for name, path in names.items():
        group, label, what = INFO[name]
        lines = sum(1 for _ in open(path, encoding="utf-8"))
        file = os.path.relpath(path, ROOT).replace(os.sep, "/")
        nodes.append({"id": name, "label": label, "file": file, "group": group, "lines": lines, "what": what})
        for dep in sorted(imports_of(path, name, known)):
            links.append([name, dep])
    for _, steps, _ in PATHS:
        bad = [s for s in steps if s not in known]
        if bad:
            raise SystemExit(f"path uses unknown files: {bad}")
    return {"groups": {k: {"name": n, "color": c} for k, (n, c) in GROUPS.items()},
            "nodes": nodes, "links": links,
            "paths": [{"name": n, "steps": s, "text": t} for n, s, t in PATHS]}


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "code-map-data.js")
    data = build()
    text = "// made by tools/make_code_map.py from the real code (do not edit by hand)\n" \
           "window.CODE_MAP = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, out)
    print(out, len(data["nodes"]), "files", len(data["links"]), "links")


if __name__ == "__main__":
    main()
