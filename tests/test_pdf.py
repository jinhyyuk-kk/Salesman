import datetime as dt
import os
import shutil
import subprocess

import pytest
from pypdf import PdfReader

from app import export_pdf as ep, models as m, report as r

ALL = (dt.date(2026, 11, 1), dt.date(2026, 12, 31))


def test_font_registered_once():
    a = ep.register_fonts()
    b = ep.register_fonts()
    assert a is b
    assert os.path.exists(a["regular"])


def test_pdf_report(tmp_path, conn, sales):
    rep = r.build_report(conn, *ALL, shop="우리 반 장터")
    path = ep.export_report(rep, str(tmp_path / "report.pdf"))
    assert os.path.getsize(path) > 0
    with open(path, "rb") as f:
        assert f.read(5) == b"%PDF-"
    text = ep.check_file(path, ["우리 반 장터", "매출 보고서", "20,500원", "버거세트", "작성자:"])
    assert "5,125원" in text and "계좌이체" not in text  # canceled slip excluded
    reader = PdfReader(path)
    fonts = set()
    for page in reader.pages:
        res = page["/Resources"].get("/Font", {})
        for f in res.values():
            fonts.add(str(f.get_object()["/BaseFont"]))
    assert any("KFont" in f or "Nanum" in f or "Malgun" in f for f in fonts), fonts
    assert "1 / 1" in text


def test_pdf_multi_page_300_rows(tmp_path, conn):
    ids = [m.add_product(conn, f"테스트상품{i:03d}", 100 + i, "과자") for i in range(320)]
    day = dt.datetime(2026, 12, 2, 10, 0, 0)
    for i in range(0, 320, 40):
        m.save_slip(conn, [(pid, 1) for pid in ids[i:i + 40]], now=day + dt.timedelta(minutes=i))
    rep = r.build_report(conn, day.date(), day.date(), shop="큰 가게")
    assert len(rep.by_product) == 320
    path = ep.export_report(rep, str(tmp_path / "big.pdf"))
    reader = PdfReader(path)
    n = len(reader.pages)
    assert n >= 5
    total = sum(100 + i for i in range(320))
    text = ep.check_file(path, ["큰 가게 매출 보고서", m.won(total)])
    assert f"1 / {n}" in text and f"{n} / {n}" in text
    # header row repeated on page 2
    assert "상품" in (reader.pages[1].extract_text() or "")


def test_pdf_single_slip(tmp_path, conn, shop):
    sid, no, total = m.save_slip(conn, [(shop["버거세트"], 2), (shop["콜라"], 1)], "카드")
    path = ep.export_slip(conn, sid, str(tmp_path / "slip.pdf"))
    text = ep.check_file(path, [no, "[세트] 버거세트", "버거 ×2", "합계 9,500원"])
    assert len(PdfReader(path).pages) == 1


def test_pdf_page1_render(tmp_path, conn, sales):
    """Render page 1 to PNG (if pdftoppm exists) so a human can look at it."""
    if not shutil.which("pdftoppm"):
        pytest.skip("pdftoppm not installed")
    rep = r.build_report(conn, *ALL, shop="우리 반 장터")
    path = ep.export_report(rep, str(tmp_path / "report.pdf"))
    out = tmp_path / "page"
    subprocess.run(["pdftoppm", "-png", "-r", "60", "-f", "1", "-l", "1", path, str(out)], check=True)
    pngs = list(tmp_path.glob("page*.png"))
    assert pngs and pngs[0].stat().st_size > 1000
