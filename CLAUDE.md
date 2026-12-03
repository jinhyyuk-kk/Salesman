# Local Sales Slip App — Development Instructions for Claude Code

> Put this file in the project root as `CLAUDE.md` and tell Claude Code: "Build the app as described in CLAUDE.md."
> Every step must be **actually run and verified**. Unverified code does not count as done.

---

## 0. Working Rules (mandatory)

1. **No guessing.** Do not write library APIs from memory. After installing a package, check the real signatures with `help()`, `dir()`, the official docs, or the project's `llms.txt`.
2. **Verify every step.** After each feature, run it and pass the tests (`pytest`) before moving on.
3. **Offline only.** The app must work with no internet connection. No external servers or cloud services.
4. **The user is a 7th-grade (middle school year 1) student.** Never expose technical terms (database, record, query, etc.) in the UI.
5. **All UI text must be in Korean.** This document is in English, but every label, button, message, and exported document the user sees must be in natural, simple Korean.
6. **Low-spec first.** The app must stay responsive on an old school PC (e.g., dual-core CPU, 4 GB RAM, HDD, 1024×768 screen). See §13.
7. **Never lose a sale.** Anything the user has typed or added must survive a freeze, crash, or power cut. See §14.
8. After each stage, briefly report what you built and what you verified.
9. **You are running in Claude Code on the web (a Linux cloud container), not on Windows.** You cannot run or build the Windows exe here. Follow §17: develop and test on Linux, build and test the exe on a GitHub Actions Windows runner.
10. **Show screenshots now and then.** At the checkpoints listed in §17-3, take a screenshot of the real running app, commit it, and tell the user where to see it.
11. **Commit and push to GitHub** after every stage in §12 (§17-4). Never finish a stage with uncommitted work.

---

## 1. Overview

| Item | Details |
|---|---|
| App name | 매출 전표기 (folder name: `sales-slip`) |
| Purpose | An admin records and summarizes sales at events, school stores, booths, etc. |
| Users | One admin, one local PC |
| Platform | Windows 10 / 11, runs by double-clicking an `exe` with no installation |
| Outputs | Excel (`.xlsx`), Hangul (`.hwpx`), PDF (`.pdf`) |
| Inputs | Excel (`.xlsx`) product / set-menu import |
| Look | Old-style Korean supermarket POS (grey panels, function-key bar, big digital total) |

---

## 2. Tech Stack (fixed)

| Role | Technology | Reason |
|---|---|---|
| Language | Python 3.11+ | python-hwpx requires 3.10+ |
| UI | `tkinter` (classic `tk` widgets for the POS look; `ttk` only for `Treeview`/`Notebook`) | Nothing extra to install, very light |
| Storage | `sqlite3` (standard library), WAL mode | Single-file storage, crash-safe |
| Excel | `openpyxl` | xlsx export and import |
| Hangul | `python-hwpx` (`pip install python-hwpx`) | Creates HWPX without Hangul installed |
| PDF | `reportlab` | PDF generation with embedded Korean TTF font |
| Logo / icon | `Pillow` | Generate logo PNG and multi-size ICO |
| exe build | `PyInstaller` (`--onefile --windowed`) | Single exe |
| Tests | `pytest` | Logic verification |

- Do not use any other GUI framework (PyQt, Electron, etc.).
- Do not use the `vista` theme for the main screens — the retro look is built with plain `tk` widgets (§6-0). For `ttk.Treeview`, use the `clam` or `default` theme so colors can be customized. Check `ttk.Style().theme_names()` before calling `theme_use()`.
- Do not add heavy libraries (pandas, numpy, matplotlib). Aggregation is done in SQL.

---

## 3. Folder Structure

```
sales-slip/
├─ CLAUDE.md
├─ requirements.txt
├─ main.py                 # entry point
├─ assets/
│  ├─ logo.png             # 512x512 logo (generated)
│  ├─ logo_small.png       # 64x64 for window/login screen
│  ├─ icon.ico             # multi-size exe/window icon (generated)
│  └─ fonts/
│     ├─ NanumGothic.ttf       # fallback PDF font (SIL OFL, redistributable)
│     ├─ NanumGothicBold.ttf
│     └─ OFL.txt               # font license file (must ship with the font)
├─ app/
│  ├─ paths.py             # resource/data path helpers (dev vs. exe)
│  ├─ db.py                # SQLite connection, table creation, PRAGMAs, backup
│  ├─ models.py            # product / set menu / slip data functions
│  ├─ cart.py              # cart logic (pure Python, no tkinter) + draft autosave
│  ├─ report.py            # sales aggregation (daily, monthly, by product, sets)
│  ├─ importer.py          # Excel product / set-menu import + template
│  ├─ export_excel.py      # xlsx export
│  ├─ export_hwpx.py       # hwpx export
│  ├─ export_pdf.py        # pdf export
│  ├─ worker.py            # background thread runner (keeps UI responsive)
│  ├─ guard.py             # freeze watchdog, crash handlers, error log
│  └─ ui/
│     ├─ retro.py          # colors, fonts, retro widget helpers (one place)
│     ├─ main_window.py    # main window, top status bar, F-key bar
│     ├─ tab_sell.py       # ① Sell (quick-add buttons)
│     ├─ tab_products.py   # ② Products (+ set menus)
│     ├─ tab_slips.py      # ③ Slips
│     ├─ tab_report.py     # ④ Sales summary
│     └─ tab_settings.py   # ⑤ Settings
├─ .github/
│  └─ workflows/
│     └─ build-windows.yml # Windows runner: test, build exe, smoke test, screenshots
├─ .gitignore
├─ docs/
│  └─ screenshots/         # PNG screenshots committed at checkpoints (§17-3)
├─ tools/
│  ├─ make_logo.py         # script that generates all logo files
│  ├─ screenshot.py        # open the app, capture a tab, save PNG, exit
│  └─ seed_demo.py         # fill a throwaway DB with demo products/sets/slips
├─ tests/
│  ├─ test_models.py
│  ├─ test_sets.py
│  ├─ test_cart.py
│  ├─ test_report.py
│  ├─ test_import.py
│  ├─ test_export.py
│  ├─ test_pdf.py
│  ├─ test_recovery.py
│  └─ test_logo.py
└─ build.bat               # exe build script
```

Data lives in `data/sales.db` next to the exe.
PyInstaller onefile extracts to a temporary folder, so:
- **User data** (db, backups, logs) → path based on `sys.executable` when frozen. Never `__file__`.
- **Bundled resources** (logo, icon, fonts, templates) → path based on `sys._MEIPASS` when frozen.
Put both helpers in `app/paths.py`.

---

## 4. Logo (create it yourself)

Design an **original** logo for the app on your own. No user input is needed.

Requirements:
- Must be original. Do not copy or imitate any existing brand, logo, mascot, or character.
- Concept: a simple, friendly symbol of a receipt/sales slip (e.g., a receipt with a zigzag bottom edge and a check mark or coin shape). Flat design, 2–3 colors max, one clear main color. It should fit the retro POS look (§6-0).
- Must stay readable at 16×16 px. No thin lines or small text inside the icon.
- Draw it in code with Pillow in `tools/make_logo.py` (shapes such as rounded rectangles, polygons, ellipses). Draw at a large size (e.g., 1024 px) then downscale with a high-quality filter for smooth edges.
- Transparent background (RGBA).

Outputs (`assets/`):
- `logo.png` — 512×512
- `logo_small.png` — 64×64
- `icon.ico` — containing 16, 24, 32, 48, 64, 128, 256 px sizes. Check Pillow's actual ICO save options (e.g., the `sizes` argument) in the installed version before using them.

Where the logo is used:
- exe file icon: PyInstaller `--icon assets/icon.ico`
- Window title bar icon: `root.iconbitmap()` with the ICO on Windows; fall back to `root.iconphoto()` with the PNG if that fails.
- Login / first-run password screen: show `logo_small.png` above the app name.
- Excel summary sheet: logo image in the top-left corner (`openpyxl.drawing.image.Image`, requires Pillow).
- PDF report: logo at the top-left of page 1.
- HWPX report: logo at the top if the library supports images reliably; otherwise skip it (do not break the export for the logo).

Verification (`tests/test_logo.py`):
- All three files exist, PNGs are RGBA with the right sizes.
- Open `icon.ico` with Pillow and confirm it contains the required sizes.
- Render a 16×16 preview and look at it yourself; redesign if it is an unreadable blob.
- Report the final design concept to the user in one or two sentences.

---

## 5. Data Model (SQLite)

```sql
CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    price       INTEGER NOT NULL CHECK(price >= 0),   -- integer KRW
    category    TEXT    NOT NULL DEFAULT '기타',
    is_set      INTEGER NOT NULL DEFAULT 0,           -- 1 = set menu (see set_items)
    is_quick    INTEGER NOT NULL DEFAULT 1,           -- show as quick-add button
    quick_order INTEGER NOT NULL DEFAULT 0,           -- button order
    active      INTEGER NOT NULL DEFAULT 1,           -- 0 = hidden (instead of delete)
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Components of a set menu. A set's own price is products.price (the set price).
CREATE TABLE IF NOT EXISTS set_items (
    set_id      INTEGER NOT NULL REFERENCES products(id),
    product_id  INTEGER NOT NULL REFERENCES products(id),
    qty         INTEGER NOT NULL CHECK(qty > 0),
    PRIMARY KEY (set_id, product_id)
);

CREATE TABLE IF NOT EXISTS slips (               -- one slip = one receipt
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_no     TEXT    NOT NULL UNIQUE,          -- e.g. 20261128-0001
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    pay_method  TEXT    NOT NULL DEFAULT '현금',  -- 현금 / 카드 / 계좌이체
    total       INTEGER NOT NULL,
    memo        TEXT    DEFAULT '',
    canceled    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS slip_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_id      INTEGER NOT NULL REFERENCES slips(id),
    product_id   INTEGER REFERENCES products(id),
    product_name TEXT    NOT NULL,                -- name at time of sale
    unit_price   INTEGER NOT NULL,                -- price at time of sale
    qty          INTEGER NOT NULL CHECK(qty > 0),
    amount       INTEGER NOT NULL,
    is_set       INTEGER NOT NULL DEFAULT 0
);

-- Snapshot of what was inside a set at the time of sale (so editing a set later
-- never changes past slips). Only written for slip_items with is_set = 1.
CREATE TABLE IF NOT EXISTS slip_item_parts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_item_id  INTEGER NOT NULL REFERENCES slip_items(id),
    product_id    INTEGER REFERENCES products(id),
    product_name  TEXT    NOT NULL,
    qty           INTEGER NOT NULL CHECK(qty > 0),   -- per-set qty × slip_item qty
    alloc_amount  INTEGER NOT NULL                   -- share of the set amount (§5-1)
);

-- Cart that is not finished yet. Written on every cart change (§14).
CREATE TABLE IF NOT EXISTS cart_draft (
    pos         INTEGER PRIMARY KEY,      -- row order in the cart
    product_id  INTEGER NOT NULL,
    qty         INTEGER NOT NULL CHECK(qty > 0),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE INDEX IF NOT EXISTS idx_slips_created   ON slips(created_at);
CREATE INDEX IF NOT EXISTS idx_items_slip      ON slip_items(slip_id);
CREATE INDEX IF NOT EXISTS idx_parts_item      ON slip_item_parts(slip_item_id);
```

Rules:
- Money is stored as **integers (KRW) only**. No floats.
- Removing a product sets `active=0`; slips keep a copy of name and price so past slips never break.
- Slip number format: `YYYYMMDD-NNNN`, restarting at 0001 each day.
- Saving a slip is a single transaction (all or nothing), **including** its `slip_item_parts` and clearing `cart_draft`.
- Canceling sets `canceled=1` instead of deleting. Canceled slips are excluded from all totals.
- Enable foreign keys on every connection: `PRAGMA foreign_keys = ON`.

### 5-1. Set Menu Rules
- A set is a product with `is_set=1` and one or more rows in `set_items`. It has its own name, category (default `세트`), set price, and quick button like any other product.
- A set may contain only normal products (`is_set=0`). **No set inside a set.**
- A set must have at least 2 component units in total (e.g., 1 burger + 1 drink, or 2 of the same item).
- Hiding a component product that is used in an active set → warn: "이 상품은 '○○ 세트'에 들어 있어요. 그래도 숨길까요?" If hidden, the set is hidden too.
- In the product list, show the set's discount: `정가 합계 4,500원 → 세트 4,000원 (500원 할인)`. A set price higher than the component total is allowed but shows a yellow notice.
- **Allocation (for per-product reports):** when a set is sold, split its amount among components in proportion to `component regular price × qty`, using integer math only:
  1. `share_i = amount * weight_i // total_weight`
  2. Give the leftover won (`amount - sum(share_i)`) one by one to components in order of largest remainder (ties: list order).
  3. If all component prices are 0, split by qty instead.
  4. The parts' `alloc_amount` must always sum **exactly** to the set line's `amount`. Test this.
- Reports show sets two ways (toggle in ④): **세트 그대로** (set counted as its own product) and **구성품으로 풀기** (component qty and allocated amounts merged into each product). Grand totals must be identical in both views.

---

## 6. Screens (5 tabs)

### 6-0. Retro POS Look (applies to every screen)

The app should look like an old Korean supermarket counter program (Windows 98/XP-era POS), not a modern flat app. It must be original — do not copy any real POS vendor's screens, names, or logos.

Layout (fixed grid, no scrolling on the main screen at 1024×768):
```
┌──────────────────────────────────────────────────────────────┐
│ [logo] 매출 전표기 │ 행사명 │ 2026-12-03(목) 12:07:33 │ 관리자 │  ← navy status bar
├───────────────────────────────┬──────────────────────────────┤
│                               │  ┌────────────────────────┐  │
│   quick-add button grid       │  │      합계   12,500원    │  │  ← black box, green/amber digits
│   (raised, chunky buttons)    │  └────────────────────────┘  │
│                               │   cart table (striped rows)  │
│                               │   받은 돈 / 거스름돈           │
├───────────────────────────────┴──────────────────────────────┤
│ F1 판매 │ F2 상품 │ F3 전표 │ F4 매출 │ F5 설정 │ F8 수량 │ F9 세트 │ F12 판매완료 │ ← F-key bar
└──────────────────────────────────────────────────────────────┘
```

Style rules (put all of them in `app/ui/retro.py`, nowhere else):
- Background: classic grey `#C0C0C0` / `#D4D0C8`. Panels use `relief="raised"` or `"sunken"` with `bd=2`.
- Top status bar: navy `#000080` background, white text, live clock updated **once per second** with `after(1000, …)` (never faster).
- Total display: black `#000000` box, bright green `#00FF00` or amber `#FFB000` digits, **28pt+** bold. Change shown in the same style, smaller. Received < total → digits turn red `#FF3030`.
- Buttons: plain `tk.Button` with `relief="raised"`, `bd=3`, flat solid colors per category (e.g., 음료 light blue, 과자 light yellow, 세트 light pink). `activebackground` slightly darker. No images, no gradients, no rounded corners.
- Cart / list tables: `ttk.Treeview` with alternating row colors via tags (white / `#E8F0FF`), selected row navy with white text.
- Fonts: `굴림` / `돋움` (Gulim / Dotum) for the retro feel; `굴림체` (fixed-width) for numbers so digits line up. Fall back to `맑은 고딕` then the Tk default if a font is missing — check `tkinter.font.families()` once at startup, never per widget.
- Numbers are always right-aligned with thousands separators + "원".
- Bottom F-key bar: every main action has a function key, shown as a labeled button. Keys work from any tab.
- Message boxes stay simple (`messagebox`), short Korean sentences.

Window: default 1024×768, minimum 800×600, resizable. On 800×600 the button grid shrinks (fewer columns) but the total box and F-key bar stay visible.

### ① 판매하기 / Sell (first screen, F1)
- **Left: quick-add button grid**
  - Products with `is_quick=1` shown as large buttons, two lines: `name / price`. Set buttons have a `[세트]` prefix.
  - One click = add 1 to the cart. Clicking the same product again increments the quantity.
  - Category filter buttons (전체 / 음료 / 과자 / 세트 …).
  - Keyboard shortcuts `1`–`9` for the first nine buttons.
  - Build buttons **once** and show/hide on filter change; do not destroy/recreate the whole grid each click.
- **Right: cart**
  - Table: product | qty | unit price | amount. A set row shows its components as indented sub-lines (`  └ 콜라 ×1`), grey text, not editable.
  - `+` `−` `삭제` buttons for the selected row; qty 0 removes the row. `F8` = type a qty directly.
  - **Total shown in the digital box** (§6-0).
  - Payment radio: 현금 / 카드 / 계좌이체
  - Cash: "받은 돈" input → change calculated automatically (red warning if received < total). Quick buttons `1,000` `5,000` `10,000` `50,000` `딱 맞게`.
  - `[판매 완료]` (Enter / F12) → save, show "판매 완료! 전표번호 ○○○", clear the cart.
  - `[전체 지우기]` (Esc) → "정말 지울까요?" confirmation.
  - Every cart change is saved to `cart_draft` immediately (§14).

### ② 상품 관리 / Products (F2)
- Two sub-pages: `[일반 상품]` `[세트 메뉴]`.
- **일반 상품:** product table + input panel on the right (name, price, category, show as quick button).
  - `[새 상품 추가]` `[고치기]` `[숨기기]` `[다시 보이기]`
  - Reorder quick buttons with `▲` `▼`.
  - Validation: empty or duplicate name, non-numeric or negative price → explain in simple words.
    - e.g. "가격에는 숫자만 넣어 주세요. (예: 1500)"
- **세트 메뉴 (F9):**
  - Left: set list. Right: set name, set price, category, quick-button checkbox, and a component list with `[구성품 추가]` (pick from active normal products), qty `+`/`−`, `[빼기]`.
  - Live line: `정가 합계 ○○원 → 세트 ○○원 (○○원 할인)`.
  - Validation messages, e.g. "세트에는 상품이 2개 이상 들어가야 해요.", "세트 안에 다른 세트는 넣을 수 없어요."
- **엑셀로 상품 넣기:** see §15. Buttons: `[엑셀로 상품 넣기]` `[빈 양식 받기]`.

### ③ 전표 보기 / Slips (F3)
- Date picker (오늘 / 어제 / choose a date) → list of slips for that date.
- Clicking a slip shows its items below (set lines with their components).
- `[전표 취소]` (requires password) — canceled slips shown greyed out and clearly marked.
- `[이 전표 출력하기]` → save that single slip as hwpx / xlsx / **pdf**.
- If a day has many slips, load 200 rows at a time with a `[더 보기]` button (§13).

### ④ 매출 정리 / Sales Summary (F4)
- Period: 오늘 / 이번 주 / 이번 달 / custom range (start–end).
- Summary cards on top (retro sunken boxes): **total sales / number of sales / average sale / best-selling product**.
- View toggle: `날짜별` `상품별` `분류별` `결제방법별` `시간대별` `세트별`
- Set display toggle: `세트 그대로` / `구성품으로 풀기` (§5-1).
- Below the table: `[엑셀로 저장]` `[한글로 저장]` `[PDF로 저장]`
- Canceled slips excluded from every total.
- Aggregation runs in a background thread (§13); show "정리하는 중…" in the status bar while it runs.

### ⑤ 설정 / Settings (F5)
- Shop/event name (used as the title of exported documents).
- Change admin password (store as a hash: `hashlib.pbkdf2_hmac` + salt. Never plaintext).
- `[데이터 백업]` → copy to `data/backup/sales_YYYYMMDD_HHMMSS.db` (use sqlite's `backup()` API).
- `[백업 불러오기]` → restore after two confirmations.
- Automatic backup on exit (keep only the latest 10).
- Auto-save interval display (read-only): "자동 저장: 켜짐".

### Common
- Password prompt on startup (with logo). First run shows a "create password" screen.
- All error messages in simple Korean. Never show raw Python errors to the user (log them to `data/error.log` only).
- Any hard-to-undo action (delete, cancel, restore, overwrite on import) always asks for confirmation.
- All amounts shown with thousands separators + "원".

---

## 7. Excel Export (`openpyxl`)

Sales summary workbook:
- Sheet 1 `요약`: logo, title (shop name + period), total sales, count, average, export time
- Sheet 2 `전표목록`: slip no | time | payment | total | memo
- Sheet 3 `품목상세`: slip no | time | product | unit price | qty | amount (set lines followed by their components, indented, components' amount column left empty so totals are not doubled)
- Sheet 4 `상품별`: product | category | qty sold | sales | share (%) — set view
- Sheet 5 `구성품별`: product | category | qty sold | allocated sales | share (%) — components-unpacked view

Formatting:
- Bold header row with a light fill, borders, auto column widths (count a Korean character as about 2 columns).
- Amount cells `number_format = '#,##0'`.
- Total row at the bottom uses **SUM formulas** so it recalculates if values are edited.
- Freeze the header row (`freeze_panes`).

Verification: reopen the saved file with `openpyxl.load_workbook` and check sheet names, row counts, and that totals match the database aggregation (both set views).

---

## 8. Hangul (HWPX) Export

### Verified facts
- HWPX is based on the Korean national standard KS X 6101 (OWPML) and is a **ZIP container of XML files**.
- Main parts: `mimetype`, `version.xml`, `settings.xml`, `Contents/content.hpf`, `Contents/header.xml` (fonts, paragraph/char shapes), `Contents/section0.xml` (body), `META-INF/…`
- `python-hwpx` is a pure-Python library that creates HWPX without Hangul installed and needs Python 3.10+. Entry point: `from hwpx import HwpxDocument` → `HwpxDocument.new()`.

### Implementation
1. After `pip install python-hwpx`, **inspect the installed version's real API first**:
   - `python -c "import hwpx; from hwpx import HwpxDocument; print(getattr(hwpx,'__version__','')); print([m for m in dir(HwpxDocument) if not m.startswith('_')])"`
   - Confirm the method names for adding paragraphs, tables, and saving, using the repo README / `llms.txt`. Do not write method names from memory.
2. Document contents (all in Korean):
   - Title: `{shop name} 매출 보고서` (bold, large)
   - Period and export time
   - Summary table: total / count / average / best seller
   - Sales-by-product table: product | qty | sales | share
   - Sales-by-set table: set name | qty | sales
   - Sales-by-date table
   - Signature line at the bottom: "작성자: ________ (서명)"
   - Single-slip mode: slip no, time, payment, item table (with set components), total
3. **Fallback (if the library cannot build tables reliably):**
   Ship a `template.hwpx` made in Hangul with tables and placeholders like `{{TOTAL}}`. Unzip it, replace placeholders in `Contents/section0.xml`, and zip it again.
   - When re-zipping, `mimetype` must be the **first entry and uncompressed (`ZIP_STORED`)**; everything else `ZIP_DEFLATED`.
   - XML-escape every inserted value (`xml.sax.saxutils.escape`).
   - Do not touch style reference attributes such as `charPrIDRef`.
4. Verification:
   - Open the output with `zipfile`: `mimetype` is the first entry, `Contents/section0.xml` exists and parses as XML.
   - Reopen the output with `HwpxDocument` and check the text contains the total amount string.
   - Opening it in real Hangul / Hancom viewer must be confirmed by a human — report this as a manual check request to the user.

---

## 9. PDF Export (`reportlab`) — NEW

### Purpose
Save the sales summary (and a single slip) as a PDF that opens on any PC and prints cleanly on A4.

### Korean font (most important part)
- reportlab's built-in fonts (Helvetica, etc.) **cannot draw Korean** — text becomes black boxes. A Korean TrueType font must be registered and embedded.
- Font search order (first one that exists wins):
  1. `C:\Windows\Fonts\malgun.ttf` / `malgunbd.ttf` (맑은 고딕, present on Windows 10/11) — load from the system at runtime only. **Do not copy Malgun Gothic into the project or the exe** (it is not licensed for redistribution).
  2. Bundled `assets/fonts/NanumGothic.ttf` / `NanumGothicBold.ttf` (SIL Open Font License — redistributable; ship `OFL.txt` alongside). Download the font files once during development and commit them; the app itself never downloads anything.
- Before writing code, **check the installed reportlab's real API** (`reportlab.Version`, `help(reportlab.pdfbase.ttfonts.TTFont)`, `help(reportlab.pdfbase.pdfmetrics.registerFont)`, `help(reportlab.lib.fonts.addMapping)` or `pdfmetrics.registerFontFamily`). Typical flow to confirm: register regular + bold `TTFont`, map them as one family so `<b>` in `Paragraph` uses the bold file.
- `.ttc` collections need a sub-font index argument — prefer `.ttf` files to avoid this.
- Register fonts **once per process** (cache in a module-level flag), not on every export.

### Document contents (A4 portrait, all Korean)
- Header: logo (small) + `{shop name} 매출 보고서`, period, export time.
- Summary box: total sales / count / average / best seller.
- Tables: by product (set view), by set, by date, by payment method. Header row bold with light grey fill, grid lines, amounts right-aligned with `#,##0원` formatting done in Python (integers only).
- Long tables must break across pages with the header row repeated (`Table(..., repeatRows=1)` — confirm the argument name in the installed version).
- Footer on every page: `- 쪽번호 / 전체쪽수 -` and shop name. If total page count is hard, use `- N쪽 -` only.
- Signature line at the end: "작성자: ________ (서명)".
- Single-slip mode: receipt-style one page — slip no, time, payment, items (set components indented), total in large bold.

### Rules
- Run PDF generation in a background thread (§13). The UI shows "PDF 만드는 중…" and stays clickable.
- If the file is open in another program (Windows `PermissionError`), show: "그 파일이 다른 프로그램에서 열려 있어요. 닫고 다시 저장해 주세요."
- Write to a temp file in the same folder first, then `os.replace()` to the final name, so a crash never leaves a half-written PDF.

### Verification (`tests/test_pdf.py`)
- File exists, starts with `%PDF-`, size > 0.
- Extract text (install `pypdf` as a **dev-only** dependency, not in the exe) and confirm it contains the shop name, `매출 보고서`, and the exact total amount string (e.g., `12,500원`). If Korean text extraction fails, the font is not embedded correctly — fix it, do not skip the test.
- A dataset with 300+ product rows produces a multi-page PDF without errors.
- Render page 1 to an image (if a renderer is available) and look at it yourself: no black boxes, no overlapping text.
- Ask the user to open one PDF on the real Windows PC and print it — report as a manual check.

---

## 10. exe Build

`build.bat`:
```bat
@echo off
python tools\make_logo.py
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed ^
  --name "SalesSlip" ^
  --icon assets\icon.ico ^
  --add-data "assets;assets" ^
  main.py
echo.
echo Done: dist\SalesSlip.exe
pause
```

- If `python-hwpx` uses bundled data files (XML templates, etc.), PyInstaller may miss them. After building, **run the exe and confirm hwpx export works**. If it fails, add `--collect-data hwpx` (or `--collect-all hwpx`).
- reportlab: after building, **run the exe and confirm PDF export works with Korean text**. If modules are missing, add the needed `--hidden-import` / `--collect-submodules reportlab` (only what is actually missing).
- If the fallback `template.hwpx` is used, add `--add-data "template.hwpx;."` and load it via `sys._MEIPASS`.
- Exclude unused heavy modules to keep the exe small and startup fast (e.g., `--exclude-module numpy --exclude-module pandas --exclude-module matplotlib` if PyInstaller pulls them in). Check the build log.
- Confirm the exe shows the custom icon in Explorer and on the window title bar.
- Output: a single `dist/SalesSlip.exe`. On first run it creates a `data/` folder next to itself.
- **This `build.bat` is for the user's own Windows PC.** In Claude Code on the web, the exe is built by `.github/workflows/build-windows.yml` (§17-2), which runs the same PyInstaller options. Keep both in sync.
- **Low-spec note:** a onefile exe unpacks itself on every start, which can take several seconds on an old HDD. Measure the cold start time on the slowest PC available. If it is over ~8 seconds, also provide `build_fast.bat` using `--onedir` (a folder with `SalesSlip.exe` inside) and explain the difference to the user in the README in one sentence.

---

## 11. Test Checklist (all must pass)

- [ ] Add / edit / hide product; reject duplicate names and negative prices
- [ ] Adding the same product repeatedly increments qty in the cart
- [ ] Saved slip total = sum of item amounts
- [ ] Slip numbers restart at 0001 on a new day
- [ ] Canceled slips are excluded from totals
- [ ] Changing a product's price does not change past slip amounts
- [ ] Period / product / category / payment aggregations match hand-calculated values
- [ ] **Set:** create, edit, hide; reject set-in-set and sets with fewer than 2 units
- [ ] **Set:** selling a set writes `slip_item_parts`; parts' `alloc_amount` sum exactly to the set amount (test odd amounts like 4,001원 and 3 components)
- [ ] **Set:** editing a set's components or price later does not change past slips
- [ ] **Set:** grand total is identical in "세트 그대로" and "구성품으로 풀기" views
- [ ] **Import:** valid template imports all rows; bad rows are reported with row numbers and not imported; duplicates follow the chosen option (§15)
- [ ] **Import:** a 1,000-row file imports in a single transaction without freezing the UI
- [ ] Reopened xlsx values match; total cells are SUM formulas
- [ ] hwpx structure check passes (mimetype first and uncompressed, section0.xml parses)
- [ ] **PDF:** starts with `%PDF-`, extracted text contains Korean title and exact total; multi-page works
- [ ] **Recovery:** kill the process mid-cart (`os._exit` in a test subprocess) → restart → draft cart is offered and restored exactly (§14)
- [ ] **Recovery:** freeze watchdog writes a stack dump to `error.log` when the UI thread is blocked > 5 s (simulate with `time.sleep` in a test)
- [ ] Logo files exist with correct sizes; ICO contains all required sizes
- [ ] Password is never stored in plaintext
- [ ] Backup → restore yields identical data
- [ ] **Performance:** with 50,000 slips in the DB, opening ④ for "이번 달" returns in under 2 s on the dev PC and the UI stays clickable while it loads (§13)
- [ ] Running the exe: sell (incl. a set) → save Excel → save Hangul → save PDF works end to end, with the custom icon shown
- [ ] **CI:** the GitHub Actions Windows job is green: tests pass on Windows, exe builds, `SalesSlip.exe --selftest` exits 0, screenshots uploaded (§17-2)
- [ ] **Screenshots:** every checkpoint in §17-3 has a PNG in `docs/screenshots/`, Korean text readable (no boxes)
- [ ] All work committed and pushed; final pull request opened (§17-4)

---

## 12. Build Order

0. Environment setup (§17-1): `.gitignore`, Xvfb + Korean fonts, first commit and push
1. `paths.py`, `db.py` (PRAGMAs, indexes), `models.py` + tests
2. Set menus in `models.py` + allocation + `test_sets.py`
3. `cart.py` + `cart_draft` autosave + `test_cart.py`, `test_recovery.py`
4. `report.py` aggregation (both set views) + tests
5. Logo: `tools/make_logo.py` → assets + `test_logo.py`
6. `importer.py` + template + `test_import.py`
7. `export_excel.py` + tests
8. `export_hwpx.py` (inspect API → implement → test; fall back to template if needed)
9. `export_pdf.py` (check reportlab API → font registration → implement → `test_pdf.py`)
10. `worker.py`, `guard.py` (background jobs, watchdog, crash handlers)
11. UI: `retro.py` first, then Sell → Products (+ sets, import) → Slips → Sales Summary → Settings (apply logo/icon, F-keys)
12. Password, backup, error log
13. Seed 50,000 fake slips in a throwaway DB and run the performance checks (§13)
14. Windows build in GitHub Actions (§17-2): exe, `--selftest`, Windows screenshots → download and check the screenshots
15. Write a `README.md` in **Korean** with usage steps a 7th grader can follow (5 steps or fewer, no images)

---

## 13. Low-Spec Performance — NEW

Target: stays smooth on an old school PC. **The UI thread must never block for more than ~0.2 s.**

### Threading rules (tkinter is single-threaded)
- Only the main thread may touch tkinter widgets. Worker threads **never** call widget methods.
- Anything that can take longer than ~0.2 s runs in `app/worker.py`: report aggregation, Excel/HWPX/PDF export, Excel import, backup/restore.
- Pattern: worker puts its result (or exception) into a `queue.Queue`; the main thread polls it with `root.after(100, poll)` and then updates widgets. Confirm this works with the installed Tk before building on it.
- While a job runs: show a status message and disable only the button that started it (prevent double-clicks). The rest of the app stays usable.
- Each worker thread opens **its own** `sqlite3` connection (connections are not shared across threads by default).
- Only one write job at a time (use a single worker thread for writes, or a lock).

### Database
- On every connection: `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=3000`. Verify each PRAGMA returns the expected value.
- Use the indexes in §5. All totals are computed with SQL `SUM`/`COUNT`/`GROUP BY`, never by loading every row into Python.
- Date filters use range comparisons on `created_at` (`>= start AND < next_day`) so the index is used — not `date(created_at) = ?`. Check with `EXPLAIN QUERY PLAN`.

### UI
- Build each tab's widgets once. Load a tab's data the first time it is opened (lazy), then only refresh when data changed.
- Treeview: insert rows in one batch; for large lists show 200 rows + `[더 보기]`. Never insert 10,000+ rows at once.
- No animations, no image backgrounds, no per-second work except the clock.
- Cache fonts and colors in `retro.py`; do not create new `Font` objects per widget.
- Startup: show the login window as early as possible; import `openpyxl`, `reportlab`, and `hwpx` **lazily** inside the export/import functions (not at the top of `main.py`), so startup stays fast.

### Verification
- Seed script makes 50,000 slips / ~150,000 items in a test DB. Time each report query; all under 2 s on the dev PC.
- While a big export runs, click other buttons — they must respond.
- Report measured numbers (startup time, report time, export time) to the user.

---

## 14. Freeze & Crash Protection (auto-save) — NEW

Goal: "멈춰도, 꺼져도, 정전이 나도 팔던 내용이 사라지지 않는다."

### 14-1. Always saved (main protection)
- Saved slips are already safe (committed transaction + WAL).
- The **unfinished cart** is written to `cart_draft` on **every** cart change (add, +, −, delete, clear), in a small transaction. This is fast (a few rows) and means a freeze or crash loses at most the very last click.
- `[판매 완료]` saves the slip and empties `cart_draft` in the **same** transaction.
- Unsaved form input in Products / Settings is not auto-saved (it is cheap to retype), but closing the window with unsaved changes asks "저장하지 않은 내용이 있어요. 그냥 닫을까요?"

### 14-2. Recovery on next start
- On startup (after the password), if `cart_draft` is not empty:
  "지난번에 판매 완료하지 못한 장바구니가 있어요. (상품 3개, 합계 7,500원) 불러올까요?" → `[불러오기]` / `[버리기]` (버리기 asks once more).
- Products that were hidden or deleted since then are skipped with a short notice.
- Prices are re-read from the current product table; if any price changed, say so before loading.

### 14-3. Freeze watchdog (`app/guard.py`)
- The main thread updates a heartbeat timestamp every 500 ms via `after()`.
- A daemon thread checks it every second. If the heartbeat is older than **5 s**:
  1. Write the main thread's stack to `data/error.log` using `faulthandler.dump_traceback(file=…, all_threads=True)` (check the signature in the installed Python).
  2. Write a "freeze detected" line with the time.
  3. The watchdog does **not** touch tkinter and does **not** need to save the cart (it is already saved by 14-1).
- `faulthandler.enable(file=…)` at startup so hard crashes also leave a trace. Keep the log file object open for the life of the process.
- If the app is restarted after a freeze/crash, the normal recovery flow (14-2) handles the cart.

### 14-4. Error handlers
- `sys.excepthook` and `threading.excepthook` → log to `error.log`, show a simple Korean message.
- Override `root.report_callback_exception` so errors inside button callbacks are logged and shown as: "앗, 문제가 생겼어요. 방금 하던 내용은 저장되어 있어요. 다시 해 보세요." — never the raw traceback.
- `WM_DELETE_WINDOW` handler: finish any running write job (wait up to 5 s), run the auto-backup, close the DB cleanly.
- Rotate `error.log` at ~1 MB (keep 3 files) so it never fills an old disk (`logging.handlers.RotatingFileHandler`).

### 14-5. Periodic safety backup
- Every 30 minutes while the app is open (and only if new slips were saved since the last one), make a background backup to `data/backup/auto_YYYYMMDD_HHMMSS.db` with the sqlite `backup()` API in a worker thread. Keep the latest 10 auto backups (separate from manual ones).

### Verification (`tests/test_recovery.py`)
- Subprocess test: start a script that adds items to the cart via `cart.py`, then calls `os._exit(1)` without cleanup → reopen the DB → `cart_draft` has exactly those items.
- Watchdog test: block the "main" loop with `time.sleep(7)` in a test harness → `error.log` contains a freeze entry and a stack dump.
- Callback error test: a button callback raises → logged, no raw traceback shown, app keeps running.
- Report to the user how to try it manually: add items, end the process in Task Manager, reopen.

---

## 15. Excel Product Import — EXPANDED

### Template (`[빈 양식 받기]`)
Generate `상품_양식.xlsx` with openpyxl (do not ship a binary file):
- Sheet `상품`: headers `상품명 | 가격 | 분류 | 빠른버튼(O/X)` + 2 example rows in grey italic, a short Korean guide row above or a note on a second sheet `사용법`.
- Sheet `세트`: headers `세트이름 | 세트가격 | 구성상품 | 수량` — one row per component; rows with the same 세트이름 form one set. 1 example set.
- Bold headers, column widths set, header row frozen.

### Reading
- Lazily import openpyxl; open with `load_workbook(path, read_only=True, data_only=True)` and read with `iter_rows(min_row=2, values_only=True)` (confirm these arguments in the installed version). Close the workbook afterwards (read-only mode keeps the file open).
- Find columns by **header name**, not position (users may reorder columns). Accept small variations: strip spaces, `이름`/`상품 이름` → 상품명, `금액` → 가격, `카테고리` → 분류.
- Skip completely empty rows and the example rows if unchanged.
- Run in a background thread (§13).

### Validation (per row, collect all problems before saving anything)
- 상품명 empty → "3번째 줄: 상품 이름이 비어 있어요."
- 가격 not a whole number ≥ 0 (accept `1500`, `1,500`, `1500원`, and float cells like `1500.0` that are whole; reject `1500.5`, text, negatives) → "5번째 줄: 가격은 0 이상 숫자만 넣어 주세요."
- 분류 empty → `기타`.
- Same name appears twice in the file → error on the second one.
- 세트 sheet: component must exist (in DB or in the same file's 상품 sheet), no set-in-set, ≥ 2 units total.

### Preview & confirm
- Show a preview window (Treeview): status column `새로 추가` / `가격 바뀜` / `같음` / `문제 있음` (red).
- Duplicate-name option (radio): `이미 있는 상품은 건너뛰기` (default) / `이미 있는 상품은 새 가격으로 바꾸기`.
- Summary line: "새 상품 12개, 바뀔 상품 3개, 문제 2개". Rows with problems are never imported; if any exist, offer `[문제 있는 줄 빼고 넣기]` and `[취소]`.
- Import is **one transaction** (all or nothing). Before importing, make an automatic backup (`data/backup/before_import_YYYYMMDD_HHMMSS.db`).
- After import: "상품 12개를 넣었어요!" and refresh the Sell buttons.

### Verification (`tests/test_import.py`)
- Generated template round-trips (generate → fill with test data → import → DB matches).
- Each bad-value case above produces the right Korean message with the right row number.
- Reordered columns and header variations still import.
- Duplicate options behave as described; a failure mid-import leaves the DB unchanged.
- 1,000-row file imports correctly; time it.

---

## 16. Do Not
- Force-push, push directly to `main`, or rewrite pushed history
- Commit `data/`, `*.db`, `dist/`, `build/`, `*.spec` output, logs, or any secret/token
- Add internet features, auto-update, or login servers
- Download anything at runtime (fonts, templates, updates)
- Use floats for money (including set allocation and percentages stored in the DB — percentages are display-only)
- Show raw error text in message boxes
- Delete data without confirmation
- Touch tkinter widgets from a background thread
- Bundle Malgun Gothic or any font whose license forbids redistribution
- Copy or imitate any existing logo, brand, or real POS product's screens
- Report unverified code as "done"

---

## 17. Claude Code on the Web: Windows exe Porting, Screenshots, GitHub — NEW

You run in a **Linux** cloud container with the repository cloned. The user cannot see your screen. PyInstaller **cannot cross-compile**: an exe built on Linux is a Linux binary, not a Windows exe. So:

| Work | Where |
|---|---|
| Logic, tests, exports, UI development | Linux container (this session) |
| Screenshots during development | Linux container, virtual display (Xvfb) |
| Windows exe build, Windows tests, exe smoke test, Windows screenshots | GitHub Actions `windows-latest` runner |
| Opening the exe / hwpx / pdf on a real school PC | The user (manual check) |

### 17-1. Container setup (do this first)
1. Check what exists: `python3 --version`, `which Xvfb xvfb-run`, `python3 -c "import tkinter; print(tkinter.TkVersion)"`, `fc-list :lang=ko`.
2. Install what is missing (if `apt-get` is allowed in this environment): `python3-tk`, `xvfb`, `fonts-nanum` (Korean font so screenshots don't show boxes). If network or apt is blocked, say so to the user in one line; as a fallback for fonts, copy the bundled `assets/fonts/NanumGothic*.ttf` into `~/.fonts/` and run `fc-cache -f`.
3. Run GUI code only through a virtual display: `xvfb-run -a -s "-screen 0 1024x768x24" python …`.
4. Windows-only code paths must not crash on Linux: guard them (`sys.platform == "win32"`), e.g. `iconbitmap` with `.ico`, Windows font paths (`C:\Windows\Fonts\malgun.ttf`), `os.startfile`. These paths are verified only on the Windows runner — say so honestly in reports, never claim they were tested on Linux.
5. On Linux the font fallback chain (§6-0) will pick NanumGothic instead of 굴림/돋움. That is expected; the Windows screenshots show the real look.

### 17-2. Windows build in GitHub Actions (`.github/workflows/build-windows.yml`)
Triggers: `push` to any branch, `pull_request`, and `workflow_dispatch`.

Job on `runs-on: windows-latest`:
1. Checkout, set up Python 3.11 (check the current major versions of `actions/checkout`, `actions/setup-python`, `actions/upload-artifact` in their official READMEs before writing them — do not guess version tags).
2. `pip install -r requirements.txt pyinstaller pytest pypdf`
3. `python tools/make_logo.py`
4. `pytest -q` (Windows run of the full test suite)
5. PyInstaller with **exactly the same options as `build.bat`** (§10), plus any `--collect-data` found necessary.
6. **Smoke test the exe:** `dist\SalesSlip.exe --selftest --data-dir "$env:RUNNER_TEMP\selftest"`
   - Add a `--selftest` flag to `main.py`: no login window; create a fresh DB in the given folder; add products and one set; save a slip including the set; export xlsx, hwpx, and pdf; reopen and check each file (same checks as the tests); write `selftest.log`; exit code 0 on success, 1 on failure. Never show message boxes in this mode.
   - A `--windowed` exe has no console, so check the **exit code** and the log file, not printed output. Use `Start-Process -Wait -PassThru` in PowerShell and fail the step if `ExitCode -ne 0`. Add a timeout (e.g., 120 s) so a hang fails the job instead of running forever.
7. **Windows screenshots:** `dist\SalesSlip.exe --screenshot --data-dir … --out screenshots` — opens the real window with demo data (`tools/seed_demo.py` logic), visits each tab, saves one PNG per tab with `PIL.ImageGrab.grab(bbox=…)` (bbox from `winfo_rootx/rooty/width/height`; call `update()` and wait ~1 s before grabbing), then exits. If the runner's desktop session gives blank/black images, report that to the user instead of pretending it worked; the Linux screenshots remain the fallback.
8. Upload artifacts: `SalesSlip.exe`, `screenshots/*.png`, `selftest.log`, and `data/error.log` if it exists (upload logs with `if: always()` so failures can be diagnosed).

After pushing, check the run result. If the `gh` CLI is available and authenticated, use `gh run list` / `gh run view --log-failed` and fix failures yourself. If not, tell the user: "GitHub 저장소의 **Actions** 탭에서 결과를 봐 주세요. 초록색이면 성공이고, 맨 아래 **Artifacts**에서 SalesSlip.exe를 받을 수 있어요." Do not report the Windows build as done until a run is green.

### 17-3. Screenshots — show the user now and then
`tools/screenshot.py` (Linux, runs under `xvfb-run`):
- Seeds a throwaway DB in a temp folder (never the real `data/`), opens the app at 1024×768, switches to the requested tab, waits for the UI to settle (`update()` + short `after` delay), captures the window, saves PNG, exits.
- Capture with `PIL.ImageGrab.grab(xdisplay=…)` or the `import` / `xwd` tools — check which one actually works in this container first (`ImageGrab` on Linux needs X support in the installed Pillow build).
- Usage: `xvfb-run -a -s "-screen 0 1024x768x24" python tools/screenshot.py --tab sell --out docs/screenshots/01_sell.png`

Take screenshots at these checkpoints (and look at each image yourself before committing — redo if text is boxes, cut off, or overlapping):

| # | When | File |
|---|---|---|
| 1 | After `retro.py` + Sell tab layout | `01_sell.png` |
| 2 | Sell tab with a set in the cart + cash change shown | `02_sell_set.png` |
| 3 | Products tab, set menu page | `03_sets.png` |
| 4 | Excel import preview window with an error row | `04_import.png` |
| 5 | Sales summary tab | `05_report.png` |
| 6 | Generated PDF page 1, rendered to PNG (e.g., `pdftoppm` if installed) | `06_pdf.png` |
| 7 | Login screen and window at 800×600 | `07_login.png`, `08_small.png` |
| 8 | Windows runner screenshots (from Actions artifacts) | linked in the report |

How to show them to the user:
- Commit them to `docs/screenshots/` and push.
- In your stage report, list each screenshot with one Korean sentence about what it shows, and the GitHub path (e.g., "GitHub 저장소 → docs/screenshots/01_sell.png"). If you can put the images in the pull request description (Markdown image links to the files on the branch), do that too.
- Keep the PNGs small (optimize with Pillow, `optimize=True`), and overwrite the same file names when re-taking them instead of adding new ones.

### 17-4. Git and GitHub
- First commit: `.gitignore` containing at least `data/`, `*.db`, `*.db-wal`, `*.db-shm`, `dist/`, `build/`, `__pycache__/`, `.pytest_cache/`, `*.log`, `*.spec` (unless a custom spec is used on purpose).
- Work on the branch Claude Code on the web gives you (or a new `feature/…` branch). Never push directly to `main`, never force-push.
- After **each stage in §12**: run `pytest`, then commit with a clear message (English or Korean, e.g., `feat: 세트 메뉴 저장 및 금액 배분`, `test: 장바구니 복구 테스트`), then `git push`. One stage = at least one commit.
- Commit generated assets that the build needs (`assets/logo.png`, `logo_small.png`, `icon.ico`, the Nanum fonts + `OFL.txt`). Never commit test databases or exported sample files except the screenshots.
- If a push is rejected or fails, show the user the error in one simple line and stop — do not try workarounds that rewrite history.
- At the end, open a pull request to `main` with: summary of features, checklist (§11) with each item ticked or marked "수동 확인 필요", screenshots, and the Actions run result. Then tell the user how to download the exe from Actions.

### 17-5. What the user must check by hand (report this list at the end, in Korean)
- Download `SalesSlip.exe` from Actions → run it on the school PC → icon shows, login works.
- Sell one item and one set → save Excel, 한글, PDF → open each file (한글 file in Hangul/Hancom viewer).
- End the program in Task Manager while items are in the cart → reopen → the cart comes back.
- Windows SmartScreen may warn because the exe is unsigned: "추가 정보 → 실행" — mention this in the README.
