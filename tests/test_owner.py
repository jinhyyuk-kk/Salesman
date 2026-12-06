"""Owner data (app/owner.py): the shop's real menu/prices/settings/ads live only
in the owner's repository as one file locked with the owner password."""
from __future__ import annotations

import io
import json
import os
import time
import urllib.error
import zipfile

import pytest

from app import models as m
from app import owner, presets

PW = "test-owner-pw"
FAST = 10_000          # fewer key rounds so the tests are quick (the real file uses owner.ITERATIONS)

MENU = {
    "version": 1, "shop_name": "  테스트   가게 ",
    "products": [
        {"name": "붕어빵", "price": 1200, "category": "간식", "quick": True},
        {"name": "어묵", "price": 800, "category": "간식", "quick": True},
        {"name": "식혜", "price": 900, "category": "음료", "quick": True},
        {"name": "수정과", "price": 1100, "category": "음료", "quick": False},
    ],
    "sets": [{"name": "간식 세트", "price": 2500, "category": "세트", "quick": True,
              "parts": [[["붕어빵"], 1], [["어묵"], 1], [["식혜", "수정과"], 1]]}],
    "settings": {"group_sets": "0", "cash_hundreds": "0", "admin_password": "hacked",
                 "link_code": "9999"},
}
ADS = {"가게광고_1.jpg": b"\xff\xd8 one", "가게광고_2.png": b"\x89PNG two"}


def _pack(menu=MENU, ads=ADS, pw=PW, extra=None):
    return owner.seal(owner.build_zip(menu, ads, extra), pw, iterations=FAST)


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def opener_for(data=None, err=None):
    seen = []

    def op(req, timeout=None):
        seen.append((req.full_url, timeout, req.get_header("User-agent")))
        if err is not None:
            raise err
        return FakeResp(data)
    op.seen = seen
    return op


# ------------------------------------------------------------------ address
def test_git_link_becomes_the_file_address():
    assert owner.GIT_URL == "https://github.com/jinhyyuk-kk/jihye-s-22.git"
    assert owner.raw_url() == "https://raw.githubusercontent.com/jinhyyuk-kk/jihye-s-22/HEAD/jihye22.pack"
    assert owner.raw_url("https://github.com/a/b/", "x.pack") == \
        "https://raw.githubusercontent.com/a/b/HEAD/x.pack"
    for bad in ("https://example.com/a/b.git", "https://github.com/a", "https://github.com/a/b/c"):
        with pytest.raises(ValueError):
            owner.raw_url(bad)


# --------------------------------------------------------------------- lock
def test_lock_round_trip_and_wrong_password():
    data = os.urandom(200_000) + "한글".encode()          # several 64 KiB blocks + a tail
    blob = owner.seal(data, PW, iterations=FAST)
    assert blob.startswith(owner.MAGIC) and data[:1000] not in blob
    assert owner.unseal(blob, PW) == data
    with pytest.raises(owner.OwnerError) as e:
        owner.unseal(blob, "000000")
    assert str(e.value) == owner.WRONG
    assert owner.seal(data, PW, iterations=FAST) != blob             # new salt/nonce every time
    assert owner.unseal(owner.seal(b"", PW, iterations=FAST), PW) == b""


def test_damaged_file_is_never_used():
    blob = bytearray(owner.seal(b"menu data", PW, iterations=FAST))
    blob[-40] ^= 1                                       # one bit changed in the locked part
    with pytest.raises(owner.OwnerError):
        owner.unseal(bytes(blob), PW)
    for bad in (b"", b"not a pack", owner.MAGIC + b"\x00" * 10):
        with pytest.raises(owner.OwnerError) as e:
            owner.unseal(bad, PW)
        assert str(e.value) == owner.BROKEN


def test_real_key_rounds_are_slow_enough_but_not_too_slow():
    t = time.perf_counter()
    owner._keys("x", b"s" * 16, owner.ITERATIONS)
    took = time.perf_counter() - t
    assert owner.ITERATIONS >= 300_000 and took < 10


# ---------------------------------------------------------------- the data
def test_zip_keeps_only_plain_picture_names():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("menu.json", json.dumps(MENU))
        z.writestr("ads/ok.jpg", b"1")
        z.writestr("ads/../../evil.jpg", b"2")
        z.writestr("ads/sub/x.jpg", b"3")
        z.writestr("ads/.hidden.jpg", b"4")
        z.writestr("ads/run.exe", b"5")
        z.writestr("source/big.webp", b"6")
    menu, ads = owner.read_zip(buf.getvalue())
    assert menu["shop_name"] == MENU["shop_name"] and ads == {"ok.jpg": b"1"}
    with pytest.raises(owner.OwnerError):
        owner.read_zip(b"not a zip")


def test_download_errors_are_simple_messages():
    with pytest.raises(owner.OwnerError) as e:
        owner.download(opener=opener_for(err=urllib.error.HTTPError("u", 404, "nf", {}, None)))
    assert str(e.value) == owner.NOT_FOUND           # e.g. the repository is still private
    with pytest.raises(owner.OwnerError) as e:
        owner.download(opener=opener_for(err=urllib.error.URLError("no dns")))
    assert str(e.value) == owner.NO_NET
    with pytest.raises(owner.OwnerError) as e:
        owner.download(opener=opener_for(err=urllib.error.HTTPError("u", 500, "x", {}, None)))
    assert str(e.value) == owner.FAILED
    op = opener_for(b"abc")
    assert owner.download(opener=op) == b"abc"
    assert op.seen == [(owner.raw_url(), owner.TIMEOUT, "SalesSlip-owner")]


def test_fetch_downloads_and_unlocks():
    menu, ads = owner.fetch(PW, opener=opener_for(_pack()))
    assert [p["name"] for p in menu["products"]] == ["붕어빵", "어묵", "식혜", "수정과"] and ads == ADS
    with pytest.raises(owner.OwnerError) as e:
        owner.fetch("wrong", opener=opener_for(_pack()))
    assert str(e.value) == owner.WRONG


# ------------------------------------------------------------------- apply
def test_apply_replaces_the_example_menu(conn, tmp_path):
    presets.apply_festival_menu(conn)                     # the example menu was there
    sold = m.get_product_by_name(conn, "떡볶이")["id"]
    m.save_slip(conn, [(sold, 1)])
    folder = tmp_path / "ads"
    folder.mkdir()
    (folder / "기본광고_01.jpg").write_bytes(b"basic")
    (folder / "내사진.jpg").write_bytes(b"mine")
    res = owner.apply(conn, MENU, ADS, str(folder), remove_ads=["기본광고_01.jpg", "기본광고_02.jpg"])
    assert res == {"products": 4, "sets": 1, "ads": 2, "shop": "테스트 가게"}
    active = [(p["name"], p["price"]) for p in m.list_products(conn)]
    assert active == [("붕어빵", 1200), ("어묵", 800), ("식혜", 900), ("수정과", 1100), ("간식 세트", 2500)]
    assert m.get_product_by_name(conn, "수정과")["is_quick"] == 0
    # the example menu is hidden, not deleted: the old sale still shows its name and price
    assert m.get_product_by_name(conn, "떡볶이")["active"] == 0
    assert m.get_slip_items(conn, 1)[0]["product_name"] == "떡볶이"
    s = m.get_product_by_name(conn, "간식 세트")
    assert [[o["name"] for o in sl["options"]] for sl in m.get_set_slots(conn, s["id"])] == \
        [["붕어빵"], ["어묵"], ["식혜", "수정과"]]
    # only the allowed settings; never the password or the link code
    assert m.get_setting(conn, "group_sets") == "0" and m.get_setting(conn, "cash_hundreds") == "0"
    assert m.get_setting(conn, "admin_password") is None and m.get_setting(conn, "link_code") is None
    assert m.shop_name(conn) == "테스트 가게"
    assert sorted(os.listdir(folder)) == ["가게광고_1.jpg", "가게광고_2.png", "내사진.jpg"]
    assert (folder / "가게광고_1.jpg").read_bytes() == ADS["가게광고_1.jpg"]
    # doing it again (e.g. new prices in the owner file) updates in place
    menu2 = json.loads(json.dumps(MENU))
    menu2["products"][0]["price"] = 1500
    owner.apply(conn, menu2)
    assert m.get_product_by_name(conn, "붕어빵")["price"] == 1500
    assert conn.execute("SELECT COUNT(*) FROM products WHERE name = '붕어빵'").fetchone()[0] == 1


def test_apply_is_all_or_nothing(conn):
    presets.apply_festival_menu(conn)
    bad = json.loads(json.dumps(MENU))
    bad["sets"][0]["parts"][0][0] = ["없는메뉴"]
    with pytest.raises(Exception):
        owner.apply(conn, bad)
    assert [p["name"] for p in m.list_products(conn, kind="normal")] == ["떡볶이", "김밥", "콜라", "사이다"]
    assert m.get_product_by_name(conn, "붕어빵") is None
    bad = json.loads(json.dumps(MENU))
    bad["products"][1]["price"] = "800"                  # numbers must be numbers
    with pytest.raises(owner.OwnerError):
        owner.apply(conn, bad)
    assert m.get_product_by_name(conn, "붕어빵") is None


def test_export_then_apply_gives_the_same_menu(conn, tmp_path):
    owner.apply(conn, MENU)
    out = owner.export_menu(conn)
    assert out["shop_name"] == "테스트 가게" and out["products"] == MENU["products"]
    assert out["sets"] == MENU["sets"]
    assert out["settings"]["group_sets"] == "0"


def test_tool_builds_and_opens_the_file(tmp_path, monkeypatch, capsys):
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "tools"))
    import make_owner_pack as tool
    src = tmp_path / "src"
    (src / "ads").mkdir(parents=True)
    (src / "source").mkdir()
    (src / "menu.json").write_text(json.dumps(MENU, ensure_ascii=False), encoding="utf-8")
    for n, b in ADS.items():
        (src / "ads" / n).write_bytes(b)
    (src / "source" / "원본.webp").write_bytes(b"orig")
    monkeypatch.setenv("OWNER_PASSWORD", PW)
    monkeypatch.setattr(owner, "ITERATIONS", FAST)
    pack = tmp_path / "x.pack"
    assert tool.main(["build", str(src), str(pack)]) == 0
    blob = pack.read_bytes()
    assert "붕어빵".encode() not in blob and b"menu.json" not in blob
    assert tool.main(["unpack", str(pack), str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / "source" / "원본.webp").read_bytes() == b"orig"
    assert json.loads((tmp_path / "out" / "menu.json").read_text(encoding="utf-8")) == MENU
    monkeypatch.setenv("OWNER_PASSWORD", "wrong")
    assert tool.main(["unpack", str(pack), str(tmp_path / "out2")]) == 1
    assert owner.WRONG in capsys.readouterr().out


# ----------------------------------------------------------------- screen
def test_first_run_screen_owner_button(data_dir, monkeypatch):
    from conftest import new_tk_root
    from app import db, paths
    from app.ui import dialogs, login, retro
    root = new_tk_root()
    retro.init(root)
    conn = db.connect(paths.db_path())
    try:
        lf = login.LoginFrame(root, conn, lambda: None)
        assert lf.owner_btn.cget("text") == "혹시 오너이신가요?"
        asked = []
        monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: asked.append(kw) or PW)
        packed = _pack()
        monkeypatch.setattr(owner, "fetch", lambda pw: owner.read_zip(owner.unseal(packed, pw)))
        lf.owner_btn.invoke()
        assert asked == [{"show": "*"}]
        end = time.time() + 10
        while "넣었어요" not in lf.msg.cget("text") and time.time() < end:
            root.update()
            time.sleep(0.02)
        assert "'테스트 가게' 오너 데이터를 넣었어요! (메뉴 4개, 세트 1개, 광고 사진 2장)" in lf.msg.cget("text")
        assert lf.shop.get() == "테스트 가게"
        assert [p["name"] for p in m.list_products(conn)][0] == "붕어빵"
        from app.ui import customer
        names = os.listdir(customer.ads_dir())
        assert "가게광고_1.jpg" in names and not [n for n in names if n.startswith("기본광고_")]
        assert m.has_password(conn) is False               # the admin password is still made by hand
        # a wrong password: a simple message, nothing changes
        monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: "000000")
        lf.owner_btn.invoke()
        end = time.time() + 10
        while lf.msg.cget("text") != owner.WRONG and time.time() < end:
            root.update()
            time.sleep(0.02)
        assert lf.msg.cget("text") == owner.WRONG and str(lf.owner_btn.cget("state")) == "normal"
        # canceled: nothing happens
        monkeypatch.setattr(dialogs, "ask_text", lambda parent, prompt, **kw: None)
        lf.owner_btn.invoke()
        assert lf.msg.cget("text") == owner.WRONG
        # after the first run the button is not there
        m.set_password(conn, "pass1234")
        lf.destroy()
        lf2 = login.LoginFrame(root, conn, lambda: None)
        assert not hasattr(lf2, "owner_btn")
    finally:
        conn.close()
        root.destroy()
