"""Excel product / set-menu import (§15) and the blank template.

openpyxl is imported lazily so app start-up stays fast.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import db, models

PRODUCT_SHEET = "상품"
SET_SHEET = "세트"
HELP_SHEET = "사용법"

EXAMPLE_PRODUCTS = [("콜라(예시)", 1500, "음료", "O"), ("사이다(예시)", 1500, "음료", "O"),
                    ("감자칩(예시)", 1000, "과자", "O")]
# 구성상품: products separated by commas; "/" = the customer picks one; "*2" = two of it
EXAMPLE_SET = [("감자칩세트(예시)", 2200, "감자칩(예시), 콜라(예시)/사이다(예시)")]
EXAMPLE_NAMES = {r[0] for r in EXAMPLE_PRODUCTS} | {r[0] for r in EXAMPLE_SET}

COMMA_RE = re.compile(r"[,，、]")
CHOICE_RE = re.compile(r"[/／|]")
QTY_RE = re.compile(r"^(.*?)\s*(?:[*×xX]\s*(\d+)|(\d+)\s*개)$")

# header aliases (compared after removing spaces and lower-casing)
PRODUCT_HEADERS = {
    "name": {"상품명", "이름", "상품이름", "품명", "품목", "제품명"},
    "price": {"가격", "금액", "단가", "판매가", "값"},
    "category": {"분류", "카테고리", "종류"},
    "quick": {"빠른버튼(o/x)", "빠른버튼", "빠른버튼o/x", "버튼", "빠른버튼(ox)"},
}
SET_HEADERS = {
    "set": {"세트이름", "세트명", "세트", "세트상품"},
    "price": {"세트가격", "세트금액", "가격", "금액"},
    "item": {"구성상품", "구성품", "상품명", "상품", "구성상품명", "구성"},
    "qty": {"수량", "개수", "갯수"},
    "category": {"분류", "카테고리", "종류"},
}

STATUS_TEXT = {"new": "새로 추가", "changed": "가격 바뀜", "same": "같음", "error": "문제 있음"}


def _norm(h) -> str:
    return "".join(str(h or "").split()).lower()


def _find_header(rows, aliases, required):
    """Return (header_row_index, {key: col}) for the first row that has all required keys."""
    for idx, row in enumerate(rows[:10]):
        cols = {}
        for c, val in enumerate(row):
            n = _norm(val)
            for key, names in aliases.items():
                if key not in cols and n in names:
                    cols[key] = c
                    break
        if all(k in cols for k in required):
            return idx, cols
    return None, {}


def _cell(row, col):
    if col is None or col >= len(row):
        return None
    v = row[col]
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _parse_quick(v) -> bool:
    if v is None:
        return True
    s = _norm(v)
    return s not in {"x", "×", "아니오", "아니요", "n", "no", "false", "0", "안함"}


def _parse_qty(v) -> int:
    if isinstance(v, bool) or v is None:
        raise ValueError
    if isinstance(v, float):
        if not v.is_integer():
            raise ValueError
        v = int(v)
    if isinstance(v, str):
        s = v.replace(",", "").replace("개", "").strip()
        if not s.isdigit():
            raise ValueError
        v = int(s)
    if not isinstance(v, int) or v < 1:
        raise ValueError
    return v


def _is_blank(row) -> bool:
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in row)


@dataclass
class ProductRow:
    row: int
    name: str
    price: int | None
    category: str
    quick: bool
    status: str = "new"
    message: str = ""
    old_price: int | None = None


@dataclass
class SetPlan:
    row: int
    name: str
    price: int | None
    category: str = models.SET_CATEGORY
    components: list = field(default_factory=list)   # [(tuple of names, qty)] one per slot
    status: str = "new"
    message: str = ""
    old_price: int | None = None


@dataclass
class ImportPlan:
    products: list = field(default_factory=list)
    sets: list = field(default_factory=list)
    errors: list = field(default_factory=list)   # file-level problems

    def count(self, status, kind="product") -> int:
        items = self.products if kind == "product" else self.sets
        return sum(1 for x in items if x.status == status)

    @property
    def problem_count(self) -> int:
        return self.count("error") + self.count("error", "set") + len(self.errors)

    def summary_text(self) -> str:
        parts = [f"새 상품 {self.count('new')}개", f"바뀔 상품 {self.count('changed')}개"]
        if self.sets:
            parts.append(f"새 세트 {self.count('new', 'set')}개")
            if self.count("changed", "set"):
                parts.append(f"바뀔 세트 {self.count('changed', 'set')}개")
        parts.append(f"문제 {self.problem_count}개")
        return ", ".join(parts)

    def messages(self) -> list[str]:
        out = list(self.errors)
        out += [p.message for p in self.products if p.status == "error"]
        out += [s.message for s in self.sets if s.status == "error"]
        return out


# ------------------------------------------------------------ template ---

def make_template(path: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = Workbook()
    ws = wb.active
    ws.title = PRODUCT_SHEET
    head_font = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="DDE6F5")
    example_font = Font(italic=True, color="808080")

    def setup(ws, headers, widths, examples):
        ws.append(headers)
        for c in ws[1]:
            c.font, c.fill = head_font, head_fill
            c.alignment = Alignment(horizontal="center")
        for row in examples:
            ws.append(list(row))
            for c in ws[ws.max_row]:
                c.font = example_font
        for i, w in enumerate(widths):
            ws.column_dimensions[chr(65 + i)].width = w
        ws.freeze_panes = "A2"

    setup(ws, ["상품명", "가격", "분류", "빠른버튼(O/X)"], [22, 12, 12, 16], EXAMPLE_PRODUCTS)
    ws2 = wb.create_sheet(SET_SHEET)
    setup(ws2, ["세트이름", "세트가격", "구성상품"], [24, 12, 50], EXAMPLE_SET)
    ws3 = wb.create_sheet(HELP_SHEET)
    guide = [
        "상품을 엑셀로 한꺼번에 넣는 방법",
        "",
        "1. '상품' 시트에 한 줄에 상품 하나씩 적어요.",
        "   - 상품명: 꼭 적어야 해요.",
        "   - 가격: 숫자만 적어요. (예: 1500)",
        "   - 분류: 음료, 과자처럼 적어요. 비워 두면 '기타'가 돼요.",
        "   - 빠른버튼: 판매 화면에 버튼으로 보이게 하려면 O, 아니면 X",
        "2. '세트' 시트에는 한 줄에 세트 하나씩 적어요.",
        "   - 구성상품: 세트에 들어가는 상품을 쉼표( , )로 나눠서 적어요.  예) 버거, 콜라",
        "   - 손님이 고르는 메뉴는 빗금( / )으로 나눠요.  예) 버거, 콜라/사이다/환타",
        "     → 팔 때 세트 버튼을 누르면 콜라·사이다·환타 중에서 고르는 창이 떠요.",
        "   - 같은 상품이 2개면 *2 를 붙여요.  예) 버거, 감자튀김*2",
        "   - 상품 이름은 '상품' 시트나 프로그램에 있는 이름과 글자 하나까지 똑같아야 해요.",
        "     (다르면 '혹시 ○○ 인가요?' 하고 알려 줘요.)",
        "   - 세트 안에는 상품이 2개 이상 들어가야 해요.",
        "3. 회색 글씨로 된 예시 줄은 지우거나 바꿔서 쓰세요. (그대로 두면 넣지 않아요.)",
        "4. 저장한 뒤 프로그램에서 [엑셀로 상품 넣기]를 눌러요.",
    ]
    for line in guide:
        ws3.append([line])
    ws3["A1"].font = Font(bold=True, size=14)
    ws3.column_dimensions["A"].width = 80
    wb.save(path)
    return path


# ------------------------------------------------------------- reading ---

def _read_sheet(wb, title):
    if title not in wb.sheetnames:
        return None
    ws = wb[title]
    return [list(r) for r in ws.iter_rows(min_row=1, values_only=True)]


def read_file(path: str, conn) -> ImportPlan:
    """Read and validate an Excel file. Nothing is saved."""
    from openpyxl import load_workbook

    plan = ImportPlan()
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception:
        plan.errors.append("엑셀 파일을 열 수 없어요. (.xlsx 파일인지 확인해 주세요.)")
        return plan
    try:
        prod_rows = _read_sheet(wb, PRODUCT_SHEET)
        if prod_rows is None:  # fall back to the first sheet if it is not named '상품'
            first = wb.sheetnames[0]
            prod_rows = _read_sheet(wb, first) if first != SET_SHEET else []
        set_rows = _read_sheet(wb, SET_SHEET) or []
    finally:
        wb.close()

    _validate_products(conn, prod_rows or [], plan)
    _validate_sets(conn, set_rows, plan)
    if not plan.products and not plan.sets and not plan.errors:
        plan.errors.append("넣을 상품이 없어요. 양식에 상품을 적었는지 확인해 주세요.")
    return plan


def _validate_products(conn, rows, plan: ImportPlan):
    if not rows:
        return
    hidx, cols = _find_header(rows, PRODUCT_HEADERS, ("name", "price"))
    if hidx is None:
        plan.errors.append("'상품' 시트에서 '상품명'과 '가격' 칸을 찾을 수 없어요.")
        return
    seen = set()
    for i in range(hidx + 1, len(rows)):
        row = rows[i]
        rn = i + 1  # Excel row number
        if _is_blank(row):
            continue
        raw_name = _cell(row, cols.get("name"))
        name = " ".join(str(raw_name).split()) if raw_name is not None else ""
        raw_price = _cell(row, cols.get("price"))
        cat = _cell(row, cols.get("category"))
        category = " ".join(str(cat).split()) if cat is not None else models.DEFAULT_CATEGORY
        quick = _parse_quick(_cell(row, cols.get("quick")))
        if name in EXAMPLE_NAMES:
            continue
        pr = ProductRow(rn, name, None, category or models.DEFAULT_CATEGORY, quick)
        plan.products.append(pr)
        if not name:
            pr.status, pr.message = "error", f"{rn}번째 줄: 상품 이름이 비어 있어요."
            continue
        if len(name) > 40:
            pr.status, pr.message = "error", f"{rn}번째 줄: 상품 이름이 너무 길어요. (40글자까지)"
            continue
        if models.BAD_NAME_RE.search(name):
            pr.status, pr.message = "error", f"{rn}번째 줄: 상품 이름에는 쉼표( , )와 빗금( / )을 쓸 수 없어요."
            continue
        try:
            pr.price = models.parse_price(raw_price)
        except ValueError:
            pr.status, pr.message = "error", f"{rn}번째 줄: 가격은 0 이상 숫자만 넣어 주세요."
            continue
        if name in seen:
            pr.status, pr.message = "error", f"{rn}번째 줄: '{name}' 이(가) 파일에 두 번 있어요."
            continue
        seen.add(name)
        existing = models.get_product_by_name(conn, name)
        if existing is not None:
            if existing["is_set"]:
                pr.status = "error"
                pr.message = f"{rn}번째 줄: '{name}' 은(는) 이미 세트 이름으로 쓰고 있어요."
            elif existing["price"] == pr.price:
                pr.status = "same"
            else:
                pr.status, pr.old_price = "changed", existing["price"]


def _split_components(text: str, row_qty):
    """'버거, 콜라/사이다, 감자칩*2' -> [(('버거',), 1), (('콜라','사이다'), 1), (('감자칩',), 2)].
    ``row_qty`` (old 수량 column) applies when the cell has one component
    without its own *N. Raises ValueError('qty') for a bad quantity."""
    pieces = [p.strip() for p in COMMA_RE.split(text)]
    pieces = [p for p in pieces if p]
    out = []
    for piece in pieces:
        qty = None
        m = QTY_RE.match(piece)
        if m and m.group(1).strip():
            piece, qty = m.group(1).strip(), int(m.group(2) or m.group(3))
            if qty < 1:
                raise ValueError("qty")
        names = tuple(" ".join(n.split()) for n in CHOICE_RE.split(piece) if n.strip())
        if not names:
            continue
        if qty is None:
            qty = row_qty if (row_qty is not None and len(pieces) == 1) else 1
        out.append((names, qty))
    return out


def _edit_distance(a: str, b: str) -> int:
    """Levenshtein distance (letters to add / remove / change)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i]
        for j, cb in enumerate(b, start=1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _suggest(name: str, known: list[str]) -> str | None:
    """Closest real product name for a mistyped one ('콜나' -> '콜라').
    Only close matches: same letters with other spaces, one letter off for
    short names (two for names of 5+ letters), or one name inside the other."""
    squash = "".join(name.split()).lower()
    if not squash:
        return None
    best, best_d = None, None
    for k in known:
        ks = "".join(k.split()).lower()
        if ks == squash:
            return k
        d = _edit_distance(squash, ks)
        if d <= (1 if len(squash) <= 4 else 2) and (best_d is None or d < best_d):
            best, best_d = k, d
    if best is not None:
        return best
    for k in known:
        ks = "".join(k.split()).lower()
        if len(ks) >= 2 and len(squash) >= 2 and (squash in ks or ks in squash):
            return k
    return None


def _unknown_message(rn: int, names: list[str], known: list[str]) -> str:
    hints = []
    for n in names:
        s = _suggest(n, known)
        hints.append(f"'{n}' → 혹시 '{s}' 인가요?" if s else f"'{n}'")
    if all("혹시" in h for h in hints):
        tail = "상품 이름과 똑같이 적어 주세요."
    else:
        tail = "먼저 '상품' 시트나 [상품 관리]에 그 상품을 넣어 주세요."
    return f"{rn}번째 줄: 상품 목록에 없는 이름이에요. " + ", ".join(hints) + " " + tail


def _validate_sets(conn, rows, plan: ImportPlan):
    if not rows:
        return
    hidx, cols = _find_header(rows, SET_HEADERS, ("set", "item"))
    if hidx is None:
        if any(not _is_blank(r) for r in rows[1:]) or (rows and not _is_blank(rows[0])):
            plan.errors.append("'세트' 시트에서 '세트이름', '구성상품' 칸을 찾을 수 없어요.")
        return
    file_products = {p.name: p for p in plan.products if p.status != "error"}
    file_product_names_all = {p.name for p in plan.products}
    db_normal = [r["name"] for r in conn.execute(
        "SELECT name FROM products WHERE is_set = 0 AND active = 1 ORDER BY id")]
    known = list(dict.fromkeys(list(file_products) + db_normal))
    sets: dict[str, SetPlan] = {}
    order: list[str] = []
    for i in range(hidx + 1, len(rows)):
        row = rows[i]
        rn = i + 1
        if _is_blank(row):
            continue
        raw_set = _cell(row, cols.get("set"))
        sname = " ".join(str(raw_set).split()) if raw_set is not None else ""
        if sname in EXAMPLE_NAMES:
            continue
        if not sname:
            sp = SetPlan(rn, "", None, status="error",
                         message=f"{rn}번째 줄: 세트 이름이 비어 있어요.")
            plan.sets.append(sp)
            continue
        sp = sets.get(sname)
        if sp is None:
            sp = SetPlan(rn, sname, None)
            sets[sname] = sp
            order.append(sname)
        cat = _cell(row, cols.get("category"))
        if cat is not None and " ".join(str(cat).split()):
            sp.category = " ".join(str(cat).split())
        raw_price = _cell(row, cols.get("price"))
        if raw_price is not None:
            try:
                price = models.parse_price(raw_price)
            except ValueError:
                _set_error(sp, f"{rn}번째 줄: 세트 가격은 0 이상 숫자만 넣어 주세요.")
                continue
            if sp.price is not None and sp.price != price:
                _set_error(sp, f"{rn}번째 줄: '{sname}' 세트 가격이 줄마다 달라요.")
                continue
            sp.price = price
        raw_item = _cell(row, cols.get("item"))
        item_text = str(raw_item).strip() if raw_item is not None else ""
        if not item_text:
            _set_error(sp, f"{rn}번째 줄: 구성상품이 비어 있어요.")
            continue
        row_qty = None
        if "qty" in cols and _cell(row, cols["qty"]) is not None:
            try:
                row_qty = _parse_qty(_cell(row, cols["qty"]))
            except ValueError:
                _set_error(sp, f"{rn}번째 줄: 수량은 1 이상 숫자만 넣어 주세요.")
                continue
        try:
            slots = _split_components(item_text, row_qty)
        except ValueError:
            _set_error(sp, f"{rn}번째 줄: 수량은 1 이상 숫자만 넣어 주세요. (예: 감자칩*2)")
            continue
        if not slots:
            _set_error(sp, f"{rn}번째 줄: 구성상품이 비어 있어요.")
            continue
        unknown, bad = [], None
        for names, _q in slots:
            if len(set(names)) != len(names):
                bad = f"{rn}번째 줄: 고르는 메뉴( / )에 같은 상품이 두 번 있어요."
                break
            for item in names:
                # component must be a normal product (in DB or this file), never a set
                dbp = models.get_product_by_name(conn, item)
                if item in sets or (dbp is not None and dbp["is_set"]):
                    bad = f"{rn}번째 줄: 세트 안에 다른 세트는 넣을 수 없어요. ('{item}')"
                    break
                if item in file_products:
                    continue
                if item in file_product_names_all:
                    bad = f"{rn}번째 줄: '{item}' 상품 줄에 문제가 있어서 세트에 넣을 수 없어요."
                    break
                if dbp is None:
                    unknown.append(item)
                elif not dbp["active"]:
                    bad = f"{rn}번째 줄: '{item}' 은(는) 숨긴 상품이라 세트에 넣을 수 없어요."
                    break
            if bad:
                break
        if bad:
            _set_error(sp, bad)
            continue
        if unknown:
            _set_error(sp, _unknown_message(rn, unknown, known))
            continue
        sp.components.extend(slots)

    for sname in order:
        sp = sets[sname]
        plan.sets.append(sp)
        if sp.status == "error":
            continue
        if sp.price is None:
            _set_error(sp, f"{sp.row}번째 줄: '{sname}' 세트 가격이 비어 있어요.")
            continue
        merged: list[list] = []          # fixed slots of the same product are added up
        fixed: dict[str, int] = {}
        for names, q in sp.components:
            if len(names) == 1 and names[0] in fixed:
                merged[fixed[names[0]]][1] += q
                continue
            if len(names) == 1:
                fixed[names[0]] = len(merged)
            merged.append([names, q])
        sp.components = [(n, q) for n, q in merged]
        if sum(q for _, q in sp.components) < 2:
            _set_error(sp, f"{sp.row}번째 줄: '{sname}' 세트에는 상품이 2개 이상 들어가야 해요.")
            continue
        if sname in file_product_names_all:
            _set_error(sp, f"{sp.row}번째 줄: '{sname}' 은(는) 상품 시트에도 있는 이름이에요.")
            continue
        existing = models.get_product_by_name(conn, sname)
        if existing is not None:
            if not existing["is_set"]:
                _set_error(sp, f"{sp.row}번째 줄: '{sname}' 은(는) 이미 일반 상품 이름으로 쓰고 있어요.")
                continue
            old = [(tuple(o["name"] for o in s["options"]), s["qty"])
                   for s in models.get_set_slots(conn, existing["id"])]
            if existing["price"] == sp.price and sorted(old) == sorted(sp.components):
                sp.status = "same"
            else:
                sp.status, sp.old_price = "changed", existing["price"]


def components_text(components) -> str:
    """[(('버거',), 1), (('콜라','사이다'), 1)] -> '버거, 콜라/사이다' (preview)."""
    return ", ".join("/".join(n) + (f"*{q}" if q != 1 else "") for n, q in components)


def _set_error(sp: SetPlan, msg: str):
    if sp.status != "error":  # keep the first problem
        sp.status, sp.message = "error", msg


# ------------------------------------------------------------ applying ---

def apply_plan(conn, plan: ImportPlan, update_existing: bool = False,
               backup: bool = True) -> dict:
    """Save the plan in ONE transaction. Rows with problems are never saved.

    update_existing=False: products/sets that already exist are skipped.
    update_existing=True : they get the new price (sets also new contents).
    Returns counts {added, updated, sets_added, sets_updated, backup}.
    """
    result = {"added": 0, "updated": 0, "sets_added": 0, "sets_updated": 0, "backup": None}
    if backup:
        result["backup"] = db.make_backup(conn, "before_import")
    with db.transaction(conn):
        order = conn.execute("SELECT COALESCE(MAX(quick_order),0) FROM products").fetchone()[0]
        for p in plan.products:
            if p.status == "new":
                models.ensure_category(conn, p.category)
                order += 1
                conn.execute(
                    "INSERT INTO products(name, price, category, is_set, is_quick, quick_order) "
                    "VALUES (?,?,?,0,?,?)", (p.name, p.price, p.category, int(p.quick), order))
                result["added"] += 1
            elif p.status == "changed" and update_existing:
                conn.execute("UPDATE products SET price = ? WHERE name = ? AND is_set = 0",
                             (p.price, p.name))
                result["updated"] += 1
        for s in plan.sets:
            if s.status not in ("new", "changed"):
                continue
            if s.status == "changed" and not update_existing:
                continue
            slots = []
            for names, q in s.components:
                ids = []
                for n in names:
                    row = conn.execute("SELECT id, is_set FROM products WHERE name = ?", (n,)).fetchone()
                    if row is None or row["is_set"]:
                        raise models.UserError(f"'{n}' 상품을 찾을 수 없어요.")
                    ids.append(row["id"])
                slots.append((ids, q))
            if s.status == "new":
                models.ensure_category(conn, s.category)
                order += 1
                cur = conn.execute(
                    "INSERT INTO products(name, price, category, is_set, is_quick, quick_order) "
                    "VALUES (?,?,?,1,1,?)", (s.name, s.price, s.category, order))
                set_id = cur.lastrowid
                result["sets_added"] += 1
            else:
                set_id = conn.execute("SELECT id FROM products WHERE name = ?", (s.name,)).fetchone()[0]
                conn.execute("UPDATE products SET price = ? WHERE id = ?", (s.price, set_id))
                result["sets_updated"] += 1
            models._write_set_items(conn, set_id, slots)
    return result


def result_text(res: dict) -> str:
    n = res["added"] + res["updated"] + res["sets_added"] + res["sets_updated"]
    if n == 0:
        return "새로 넣은 상품이 없어요."
    return f"상품 {n}개를 넣었어요!"
