"""Owner data (app/owner.py): the shop's real menu/prices/settings/ads live only
on the owner's server (Cloudflare Worker, Salesman-admin). The app sends the
owner ID and password; the server answers with the data (a zip)."""
from __future__ import annotations

import io
import json
import os
import time
import urllib.error
import zipfile

import pytest

from app import models as m
from app import owner, plugins, presets

UID, PW = "owner22", "test-owner-pw"
BASE = "https://owner.example.workers.dev"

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


def _zip(menu=MENU, ads=ADS, extra=None):
    return owner.build_zip(menu, ads, extra)


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def http_error(code):
    return urllib.error.HTTPError("u", code, "x", {}, None)


def fake_server(data=None, err=None, accounts=None):
    """Acts like the Worker: checks the ID and password like /api/owner."""
    seen = []

    def op(req, timeout=None):
        body = json.loads(req.data.decode("utf-8"))
        seen.append((req.full_url, req.get_method(), req.get_header("Content-type"), body, timeout))
        if err is not None:
            raise err
        if accounts is not None and accounts.get(body["id"]) != body["password"]:
            raise http_error(401)
        return FakeResp(data)
    op.seen = seen
    return op


# ------------------------------------------------------------------ address
def test_server_address():
    assert owner.api_url(BASE + "/") == BASE + "/api/owner"
    assert owner.api_url("  " + BASE + "  ") == BASE + "/api/owner"
    for bad in ("", "http://owner.example.workers.dev", "owner.example.workers.dev"):
        with pytest.raises(owner.OwnerError) as e:      # https only; not set up = a simple message
            owner.api_url(bad)
        assert str(e.value) == owner.NOT_READY


def test_no_server_address_yet(monkeypatch):
    monkeypatch.setattr(owner, "WORKER_URL", "")
    op = fake_server(b"x")
    with pytest.raises(owner.OwnerError) as e:
        owner.fetch(UID, PW, opener=op)
    assert str(e.value) == owner.NOT_READY and op.seen == []     # nothing was sent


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
    for bad in (b"not a zip", b"", _zip_without_menu()):
        with pytest.raises(owner.OwnerError) as e:
            owner.read_zip(bad)
        assert str(e.value) == owner.BROKEN


def _zip_without_menu():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ads/a.jpg", b"1")
    return buf.getvalue()


def test_request_sends_id_and_password_to_the_server():
    op = fake_server(_zip())
    menu, ads = owner.fetch(UID, PW, base=BASE, opener=op)
    assert [p["name"] for p in menu["products"]] == ["붕어빵", "어묵", "식혜", "수정과"] and ads == ADS
    assert op.seen == [(BASE + "/api/owner", "POST", "application/json",
                        {"id": UID, "password": PW, "device": plugins.device_id()}, owner.TIMEOUT)]


def test_server_answers_become_simple_messages():
    cases = {401: owner.WRONG, 429: owner.TOO_MANY, 503: owner.NOT_READY, 404: owner.NOT_READY,
             500: owner.FAILED, 400: owner.FAILED}
    for code, msg in cases.items():
        with pytest.raises(owner.OwnerError) as e:
            owner.download(UID, PW, base=BASE, opener=fake_server(err=http_error(code)))
        assert str(e.value) == msg, code
    with pytest.raises(owner.OwnerError) as e:
        owner.download(UID, PW, base=BASE, opener=fake_server(err=urllib.error.URLError("no dns")))
    assert str(e.value) == owner.NO_NET
    with pytest.raises(owner.OwnerError) as e:
        owner.download(UID, PW, base=BASE, opener=fake_server(err=TimeoutError()))
    assert str(e.value) == owner.NO_NET
    # wrong ID or password (checked by the server)
    op = fake_server(_zip(), accounts={UID: PW})
    for uid, pw in ((UID, "000000"), ("someone", PW)):
        with pytest.raises(owner.OwnerError) as e:
            owner.fetch(uid, pw, base=BASE, opener=op)
        assert str(e.value) == owner.WRONG
    assert owner.fetch(UID, PW, base=BASE, opener=op)[0]["shop_name"] == MENU["shop_name"]
    # not owner data (e.g. a web page) -> broken, nothing used
    with pytest.raises(owner.OwnerError) as e:
        owner.fetch(UID, PW, base=BASE, opener=fake_server(b"<html>hi</html>"))
    assert str(e.value) == owner.BROKEN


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


def test_tool_builds_and_opens_the_file(tmp_path, capsys):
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
    pack = tmp_path / "owner.zip"
    assert tool.main(["build", str(src), str(pack)]) == 0
    menu, ads = owner.read_zip(pack.read_bytes())          # what the server sends
    assert menu == MENU and ads == ADS
    assert tool.main(["unpack", str(pack), str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / "source" / "원본.webp").read_bytes() == b"orig"
    assert json.loads((tmp_path / "out" / "menu.json").read_text(encoding="utf-8")) == MENU
    (tmp_path / "bad.zip").write_bytes(b"nope")
    assert tool.main(["unpack", str(tmp_path / "bad.zip"), str(tmp_path / "out2")]) == 1
    assert owner.BROKEN in capsys.readouterr().out
    assert tool.main(["build"]) == 2


# ----------------------------------------------------------------- screen
def test_first_run_screen_owner_button(data_dir, monkeypatch):
    from conftest import new_tk_root
    from app import db, paths
    from app.ui import dialogs, login, retro
    real_fetch = owner.fetch
    root = new_tk_root()
    retro.init(root)
    conn = db.connect(paths.db_path())
    try:
        lf = login.LoginFrame(root, conn, lambda: None)
        assert lf.owner_btn.cget("text") == "혹시 오너이신가요?"
        asked = []
        monkeypatch.setattr(dialogs, "ask_login", lambda parent, prompt, **kw: asked.append(prompt) or (UID, PW))
        server = fake_server(_zip(), accounts={UID: PW})
        monkeypatch.setattr(owner, "fetch", lambda uid, pw: real_fetch(uid, pw, base=BASE, opener=server))
        lf.owner_btn.invoke()
        assert len(asked) == 1 and "아이디와 비밀번호" in asked[0]
        assert server.seen and server.seen[0][3] == {"id": UID, "password": PW, "device": plugins.device_id()}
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
        monkeypatch.setattr(dialogs, "ask_login", lambda parent, prompt, **kw: (UID, "000000"))
        lf.owner_btn.invoke()
        end = time.time() + 10
        while lf.msg.cget("text") != owner.WRONG and time.time() < end:
            root.update()
            time.sleep(0.02)
        assert lf.msg.cget("text") == owner.WRONG and str(lf.owner_btn.cget("state")) == "normal"
        # canceled: nothing happens
        monkeypatch.setattr(dialogs, "ask_login", lambda parent, prompt, **kw: None)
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


def test_login_dialog_asks_id_and_password(data_dir):
    from conftest import new_tk_root
    from app.ui import dialogs, retro
    root = new_tk_root()
    retro.init(root)
    try:
        def drive(cancel=False, uid="", pw=""):
            def step():
                d = [w for w in root.winfo_children() if hasattr(w, "pw_entry")][-1]
                assert d.pw_entry.cget("show") == "*" and d.id_entry.cget("show") == ""
                d.id_entry.insert(0, uid)
                d.pw_entry.insert(0, pw)
                if cancel:
                    d.cancel()
                else:
                    d.id_entry.focus_force()
                    d.update()
                    d.id_entry.event_generate("<Return>")   # 아이디 -> 비밀번호
                    d.update()
                    assert d.focus_get() is d.pw_entry
                    d.pw_entry.event_generate("<Return>")   # = 확인
                    if d.winfo_exists():                     # empty field: stays open
                        d.cancel()
            root.after(200, step)
        drive(uid="  owner22 ", pw="pw 1")
        assert dialogs.ask_login(root, "오너 아이디와 비밀번호") == ("owner22", "pw 1")
        drive(uid="owner22", pw="")
        assert dialogs.ask_login(root, "x") is None
        drive(cancel=True, uid="a", pw="b")
        assert dialogs.ask_login(root, "x") is None
    finally:
        root.destroy()


# ------------------------------------------------------------ 6-digit code
def code_server(data, good="482913"):
    """Acts like the Worker's /api/code: one right code, used once."""
    seen, used = [], []

    def op(req, timeout=None):
        body = json.loads(req.data.decode("utf-8"))
        seen.append((req.full_url, body))
        if body.get("code") != good or used:
            raise http_error(404)
        used.append(1)
        return FakeResp(data)
    op.seen = seen
    return op


def test_code_cleaning():
    assert owner.clean_code("482 913") == "482913"
    assert owner.clean_code("482-913") == "482913"
    assert owner.clean_code("48291") == "" and owner.clean_code("4829134") == ""
    assert owner.clean_code("abcdef") == ""


def test_code_download_posts_to_api_code():
    op = code_server(_zip())
    menu, ads = owner.fetch_code("482-913", base=BASE, opener=op)
    assert menu["shop_name"].split() == ["테스트", "가게"] and ads == ADS
    assert op.seen == [(BASE + "/api/code", {"code": "482913", "device": plugins.device_id()})]
    with pytest.raises(owner.OwnerError) as e:                 # used once already
        owner.fetch_code("482913", base=BASE, opener=op)
    assert str(e.value) == owner.WRONG_CODE
    with pytest.raises(owner.OwnerError) as e:                 # not 6 digits: never sent
        owner.fetch_code("12", base=BASE, opener=op)
    assert str(e.value) == owner.WRONG_CODE and len(op.seen) == 2
    for code, msg in {429: owner.TOO_MANY, 503: owner.NOT_READY, 500: owner.FAILED}.items():
        with pytest.raises(owner.OwnerError) as e:
            owner.fetch_code("482913", base=BASE, opener=fake_server(err=http_error(code)))
        assert str(e.value) == msg


def test_code_dialog_typed_with_touch_keys(data_dir):
    from conftest import new_tk_root
    from app.ui import owner_ui, retro
    root = new_tk_root()
    retro.init(root)
    try:
        def drive(keys, then="ok"):
            def step():
                d = [w for w in root.winfo_children() if hasattr(w, "pad")][-1]
                assert "ABC" not in [b.cget("text") for b in d.pad.body.winfo_children()]   # numbers only
                for k in keys:
                    d.pad.keys[k].invoke()
                if then == "ok":
                    d.pad.enter()
                if d.winfo_exists():
                    d.cancel()
            root.after(200, step)
        drive("4829137")                    # the 7th digit is not taken
        assert owner_ui.code_dialog(root) == "482913"
        drive("123")                        # too short: stays open (then canceled)
        assert owner_ui.code_dialog(root) is None
    finally:
        root.destroy()


def test_first_run_screen_code_button(data_dir, monkeypatch):
    from conftest import new_tk_root
    from app import db, paths
    from app.ui import login, owner_ui, retro
    real = owner.fetch_code
    root = new_tk_root()
    retro.init(root)
    conn = db.connect(paths.db_path())
    try:
        lf = login.LoginFrame(root, conn, lambda: None)
        assert "코드로 받기" in lf.code_btn.cget("text")
        server = code_server(_zip())
        monkeypatch.setattr(owner_ui, "code_dialog", lambda parent: "482913")
        monkeypatch.setattr(owner, "fetch_code", lambda code: real(code, base=BASE, opener=server))
        lf.code_btn.invoke()
        end = time.time() + 10
        while "넣었어요" not in lf.msg.cget("text") and time.time() < end:
            root.update()
            time.sleep(0.02)
        assert "'테스트 가게' 오너 데이터를 넣었어요!" in lf.msg.cget("text")
        assert [p["name"] for p in m.list_products(conn)][0] == "붕어빵"
        lf.code_btn.invoke()                # same code again: refused, simple message
        end = time.time() + 10
        while lf.msg.cget("text") != owner.WRONG_CODE and time.time() < end:
            root.update()
            time.sleep(0.02)
        assert lf.msg.cget("text") == owner.WRONG_CODE
        assert str(lf.code_btn.cget("state")) == "normal" and str(lf.owner_btn.cget("state")) == "normal"
    finally:
        conn.close()
        root.destroy()
