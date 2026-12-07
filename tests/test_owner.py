"""Owner data (app/owner.py): a shop's menu/prices/settings/ads in one zip file
(e.g. 지혜's 22). [데이터 불러오기] picks it and puts everything in. No internet."""
from __future__ import annotations

import io
import json
import os
import time
import zipfile

import pytest

from app import models as m
from app import owner, plugins, presets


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


def test_load_file(tmp_path, monkeypatch):
    good = tmp_path / "가게 데이터.zip"
    good.write_bytes(_zip())
    menu, ads = owner.load_file(str(good))
    assert menu["shop_name"] == MENU["shop_name"] and set(ads) == set(ADS)
    bad = tmp_path / "그냥.zip"
    bad.write_bytes(b"not a zip")
    with pytest.raises(owner.OwnerError) as e:
        owner.load_file(str(bad))
    assert str(e.value) == owner.BROKEN
    with pytest.raises(owner.OwnerError) as e:
        owner.load_file(str(tmp_path / "없음.zip"))
    assert str(e.value) == owner.CANT_READ
    monkeypatch.setattr(owner, "MAX_SIZE", 10)
    with pytest.raises(owner.OwnerError) as e:
        owner.load_file(str(good))
    assert str(e.value) == owner.TOO_BIG


def test_file_plugins_and_skin_are_put_in_too(conn, data_dir, monkeypatch):
    from app.ui import owner_ui, retro
    plugins.unlock_all_for_demo(False)
    plugins.forget_cache()
    menu = dict(MENU, plugins=["kitchen", "counting", "nope"], skin="cute")
    text = owner_ui.confirm_text(menu, ADS)
    assert plugins.WARNING in text and "주방 주문 알림" in text and "메뉴 4개, 세트 1개, 광고 사진 2장" in text
    assert plugins.WARNING not in owner_ui.confirm_text(MENU, ADS)       # no plugins: no warning
    res = owner_ui.apply_found(conn, menu, ADS)
    assert res["plugins"] == ["kitchen", "counting"] and plugins.installed() == {"kitchen", "counting"}
    assert res["skin"] == "cute" and retro.saved_skin() == "cute"
    assert "다시 켜면" in owner_ui.done_text(res) and "주방 주문 알림" in owner_ui.done_text(res)
    assert m.shop_name(conn) == "테스트 가게"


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
def _pump(root, cond, secs=10):
    end = time.time() + secs
    while not cond() and time.time() < end:
        root.update()
        time.sleep(0.02)


def test_first_run_screen_data_button(data_dir, tmp_path, monkeypatch):
    from conftest import new_tk_root
    from app import db, paths
    from app.ui import dialogs, filepick, login, retro
    pack = tmp_path / "테스트 가게.zip"
    pack.write_bytes(_zip())
    root = new_tk_root()
    retro.init(root)
    conn = db.connect(paths.db_path())
    try:
        lf = login.LoginFrame(root, conn, lambda: None)
        assert lf.owner_btn.cget("text") == "데이터 불러오기 (zip)"
        assert not hasattr(lf, "code_btn")                 # the web is closed: no code button
        picked, answer = [], ["취소"]
        monkeypatch.setattr(filepick, "ask_open", lambda parent, title, exts, kind="파일", **kw:
                            picked.append(exts) or str(pack))
        monkeypatch.setattr(dialogs, "message", lambda kind, msg, parent=None, **kw:
                            None if answer[0] == "취소" else "ok")
        lf.owner_btn.invoke()                              # [취소] at the question: nothing changes
        _pump(root, lambda: str(lf.owner_btn.cget("state")) == "normal" and not lf.msg.cget("text"), 3)
        assert picked == [(".zip",)] and m.list_products(conn) == []
        answer[0] = "넣기"
        lf.owner_btn.invoke()
        _pump(root, lambda: "넣었어요" in lf.msg.cget("text"))
        assert "'테스트 가게' 데이터를 넣었어요! (메뉴 4개, 세트 1개, 광고 사진 2장)" in lf.msg.cget("text")
        assert lf.shop.get() == "테스트 가게"
        assert [p["name"] for p in m.list_products(conn)][0] == "붕어빵"
        from app.ui import customer
        names = os.listdir(customer.ads_dir())
        assert "가게광고_1.jpg" in names and not [n for n in names if n.startswith("기본광고_")]
        assert m.has_password(conn) is False               # the admin password is still made by hand
        # not a data file: a simple message
        bad = tmp_path / "x.zip"
        bad.write_bytes(b"nope")
        monkeypatch.setattr(filepick, "ask_open", lambda *a, **kw: str(bad))
        lf.owner_btn.invoke()
        _pump(root, lambda: lf.msg.cget("text") == owner.BROKEN)
        assert lf.msg.cget("text") == owner.BROKEN and str(lf.owner_btn.cget("state")) == "normal"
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


def _png(color, size=(40, 40)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, "PNG")
    return buf.getvalue()


def test_character_pictures_and_table_slots_come_with_the_file(conn, data_dir):
    from app import characters, table_chars
    from app.ui import owner_ui
    old = os.path.join(table_chars.folder(), "옛날.png")
    with open(old, "wb") as f:
        f.write(_png("gray"))
    menu = dict(MENU, settings=dict(MENU["settings"], table_chars={"1": "토끼.png", "3": "곰.png"},
                                    table_char_names={"토끼.png": "깡총이"}))
    extra = {"characters/hello.png": _png("red"), "characters/cheer.png": _png("blue"),
             "characters/other.png": _png("green"),          # not a slot: ignored
             "tables/토끼.png": _png("pink"), "tables/곰.png": _png("brown"),
             "tables/../x.png": b"bad", "tables/sub/y.png": b"bad"}
    got_menu, ads = owner.read_zip(_zip(menu, ADS, extra))
    chars, tables = owner.pictures_of(got_menu)
    assert set(chars) == {"hello", "cheer"} and set(tables) == {"토끼.png", "곰.png"}
    assert "캐릭터 그림 2장" in owner_ui.confirm_text(got_menu, ads)
    assert "테이블 캐릭터 2개" in owner_ui.confirm_text(got_menu, ads)
    res = owner_ui.apply_found(conn, got_menu, ads)
    assert res["characters"] == 2 and res["tables"] == 2
    assert "테이블 캐릭터 2개" in owner_ui.done_text(res)
    assert os.path.basename(characters.find("hello")).startswith("인사")
    assert os.path.basename(characters.find("cheer")).startswith("축하")
    assert table_chars.library() == ["곰.png", "토끼.png"]          # the old one is gone
    assert table_chars.assigned(conn) == {1: "토끼.png", 3: "곰.png"}
    assert table_chars.name_of(conn, "토끼.png") == "깡총이"
    assert m.get_setting(conn, "_files") is None
    # back to 전표콩
    res = owner_ui.apply_found(conn, dict(MENU, characters_default=True), {})
    assert characters.pictures() == [] and table_chars.library() == ["곰.png", "토끼.png"]


def test_too_many_or_too_big_table_pictures_are_cut(conn):
    extra = {f"tables/c{i:02}.png": _png("red", (4, 4)) for i in range(20)}
    extra["tables/huge.png"] = b"\x89PNG" + b"0" * (owner.MAX_PIC + 1)
    menu, _ = owner.read_zip(_zip(MENU, {}, extra))
    _, tables = owner.pictures_of(menu)
    assert len(tables) == 15 and "huge.png" not in tables
