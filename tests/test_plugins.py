"""Plugins: everything but the basic POS is a plugin. [다운로드] installs it on
this computer at once after the warning (app/plugins.py); old signed licenses
still count."""
import base64
import hashlib
import json
import random
import time

import pytest

from app import models as m
from app import plugins, tables

CODE = "ABCD-EFGH-JKLM"


# ------------------------------------------------------------ a test key
def _is_prime(n, rnd):
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return n == p
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(24):
        x = pow(rnd.randrange(2, n - 1), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits, rnd):
    while True:
        c = rnd.getrandbits(bits) | (1 << (bits - 1)) | (1 << (bits - 2)) | 1
        if _is_prime(c, rnd):
            return c


@pytest.fixture(scope="module")
def rsa_key():
    """A real 2048-bit RSA key (made here, only for the tests)."""
    rnd = random.Random(22)
    e = 65537
    while True:
        p, q = _prime(1024, rnd), _prime(1024, rnd)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e:
            break
    n = p * q
    return {"n": n, "e": e, "d": pow(e, -1, phi)}


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def sign(key, payload: dict) -> str:
    """What the worker does (RSASSA-PKCS1-v1_5, SHA-256)."""
    body = json.dumps(payload).encode()
    k = (key["n"].bit_length() + 7) // 8
    t = plugins._SHA256_PREFIX + hashlib.sha256(body).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    s = pow(int.from_bytes(em, "big"), key["d"], key["n"])
    return b64u(body) + "." + b64u(s.to_bytes(k, "big"))


@pytest.fixture
def locked(monkeypatch, data_dir, rsa_key):
    """Real checking (not the demo unlock), with the test key built in."""
    plugins.unlock_all_for_demo(False)
    plugins.forget_cache()
    monkeypatch.setattr(plugins, "PUBLIC_KEY", {"n": "%x" % rsa_key["n"], "e": rsa_key["e"]})
    yield rsa_key
    plugins.forget_cache()


def lic(key, plugs, device=None, code=CODE):
    return sign(key, {"v": 1, "code": code, "device": device or plugins.device_id(),
                      "plugins": plugs, "issued": "2026-12-06"})


# ------------------------------------------------------------- checking
def test_signature_is_checked(locked):
    key = {"n": "%x" % locked["n"], "e": locked["e"]}
    tok = lic(locked, ["customer"])
    assert plugins.verify(tok, key)["plugins"] == ["customer"]
    body, sig = tok.split(".")
    forged = json.loads(base64.urlsafe_b64decode(body + "==="))
    forged["plugins"] = ["*"]                               # edited by hand: broken
    assert plugins.verify(b64u(json.dumps(forged).encode()) + "." + sig, key) is None
    assert plugins.verify(tok, {"n": "%x" % (locked["n"] + 2), "e": 65537}) is None
    assert plugins.verify(tok, {"n": "", "e": 65537}) is None   # no key built in
    assert plugins.verify("garbage", key) is None and plugins.verify("a.b", key) is None


def test_everything_locked_at_first(locked):
    assert plugins.unlocked() == frozenset(plugins.BASIC)
    for pid in plugins.PLUGINS:
        assert not plugins.enabled(pid)


def test_license_unlocks_only_its_plugins_on_this_computer(locked, data_dir):
    assert plugins.add_license(lic(locked, ["customer", "tables"])) == ["customer", "tables"]
    assert plugins.enabled("customer") and plugins.enabled("tables")
    assert not plugins.enabled("kitchen") and not plugins.is_owner()
    # kept in data/plugins.json: still unlocked after a restart
    plugins.forget_cache()
    assert plugins.enabled("tables")
    # another computer's license is refused
    with pytest.raises(plugins.PluginError):
        plugins.add_license(lic(locked, ["kitchen"], device="0" * 64))


def test_copied_to_another_computer_unlocks_nothing(locked, monkeypatch):
    plugins.add_license(lic(locked, ["customer"]))
    monkeypatch.setattr(plugins, "_device", "f" * 64)       # the file on another PC
    plugins.forget_cache()
    assert not plugins.enabled("customer")


def test_owner_license_unlocks_everything_but_custom(locked):
    plugins.add_license(lic(locked, ["*"], code="owner"))
    assert plugins.is_owner()
    assert all(plugins.enabled(p) for p in plugins.PLUGINS if p not in plugins.CUSTOM)
    assert "counting" in plugins.CUSTOM and not plugins.enabled("counting")   # its own code only
    plugins.add_license(lic(locked, ["counting"], code="STARSTARSTAR"))
    assert plugins.enabled("counting") and plugins.is_owner()
    assert all(plugins.enabled(p) for p in plugins.PLUGINS)


def test_custom_code_alone_unlocks_only_counting(locked):
    plugins.add_license(lic(locked, ["counting"]))
    assert plugins.enabled("counting")
    assert not any(plugins.enabled(p) for p in plugins.PLUGINS if p != "counting")


def test_newer_license_for_the_same_code_replaces_the_old_one(locked, data_dir):
    plugins.add_license(lic(locked, ["customer"]))
    plugins.add_license(lic(locked, ["customer", "kitchen"]))
    plugins.add_license(lic(locked, ["autostart"], code="WXYZ-WXYZ-WXYZ"))
    saved = json.loads((data_dir / "plugins.json").read_text())["licenses"]
    assert len(saved) == 2
    assert plugins.unlocked() == {"customer", "kitchen", "autostart"} | set(plugins.BASIC)


def test_tables_need_the_plugin_even_if_switched_on(locked, conn):
    m.set_setting(conn, "table_on", "1")          # e.g. from an old version
    assert not tables.is_on(conn)
    plugins.add_license(lic(locked, ["tables"]))
    assert tables.is_on(conn)


# -------------------------------------------------------------- download
def test_download_works_at_once_and_after_a_restart(locked, data_dir):
    assert plugins.installed() == frozenset()
    plugins.install("kitchen")
    assert plugins.enabled("kitchen") and not plugins.enabled("customer")
    plugins.forget_cache()                             # a restart: read from data/plugins.json
    assert plugins.enabled("kitchen")
    saved = json.loads((data_dir / "plugins.json").read_text(encoding="utf-8"))
    assert saved == {"licenses": [], "installed": ["kitchen"]}
    plugins.install("kitchen")                         # twice: still once
    assert plugins.installed() == {"kitchen"}


def test_download_keeps_old_licenses_and_removal_only_takes_the_download(locked, data_dir):
    plugins.add_license(lic(locked, ["customer"]))
    plugins.install("counting")
    assert plugins.enabled("customer") and plugins.enabled("counting")
    plugins.uninstall("counting")
    assert not plugins.enabled("counting") and plugins.enabled("customer")
    saved = json.loads((data_dir / "plugins.json").read_text(encoding="utf-8"))
    assert len(saved["licenses"]) == 1 and saved["installed"] == []
    plugins.uninstall("customer")                      # not downloaded: the license stays
    assert plugins.enabled("customer")
    with pytest.raises(ValueError):
        plugins.install("nope")


def test_owner_license_plus_downloaded_custom(locked):
    plugins.add_license(lic(locked, ["*"], code="owner"))
    assert not plugins.enabled("counting")
    plugins.install("counting")
    assert plugins.enabled("counting") and plugins.is_owner()


def test_broken_file_means_nothing_downloaded(locked, data_dir):
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "plugins.json").write_text("{not json", encoding="utf-8")
    plugins.forget_cache()
    assert plugins.unlocked() == frozenset(plugins.BASIC)
    plugins.install("tables")                          # a broken file is written fresh
    assert plugins.enabled("tables")


# -------------------------------------------------------------- windows
def _pump(root, cond, secs=5):
    end = time.time() + secs
    while not cond() and time.time() < end:
        root.update()
        time.sleep(0.02)


def test_locked_feature_offers_download_with_the_warning(locked, monkeypatch):
    from conftest import new_tk_root
    from app.ui import dialogs, plugin_ui, retro
    root = new_tk_root()
    try:
        retro.init(root)
        shown, answers = [], []
        monkeypatch.setattr(dialogs, "message", lambda kind, msg, parent=None, buttons=(), **kw:
                            shown.append((msg, [b[0] for b in buttons])) or answers.pop(0))
        answers[:] = ["dl", None]                       # [다운로드], then the warning: [취소]
        assert plugin_ui.require(root, "kitchen") is False
        assert "플러그인" in shown[0][0] and shown[0][1] == ["다운로드", "닫기"]
        assert plugins.WARNING in shown[1][0] and shown[1][1] == ["다운로드", "취소"]
        assert not plugins.enabled("kitchen")
        shown.clear()
        answers[:] = ["dl", "ok"]                       # this time: agree
        assert plugin_ui.require(root, "kitchen") is True and plugins.enabled("kitchen")
        shown.clear()
        assert plugin_ui.require(root, "kitchen") is True and shown == []
    finally:
        root.destroy()


def test_plugin_window_download_and_remove(locked, monkeypatch):
    from conftest import new_tk_root
    from app.ui import dialogs, plugin_ui, retro
    root = new_tk_root()
    try:
        retro.init(root)
        warned = []
        monkeypatch.setattr(dialogs, "message", lambda kind, msg, parent=None, **kw:
                            warned.append(msg) or "ok")
        monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: True)
        d = plugin_ui.PluginDialog(root)
        assert d.warn_lbl.cget("text") == plugins.WARNING          # the warning box is always there
        assert d.rows["counting"].cget("text") == "안 깔림"
        assert d.buttons["counting"].cget("text") == "다운로드"
        d.toggle("counting")
        assert plugins.WARNING in warned[0] and plugins.enabled("counting")
        assert d.rows["counting"].cget("text") == "✔ 깔려 있어요"
        assert d.buttons["counting"].cget("text") == "지우기" and "바로 쓸 수 있어요" in d.msg.cget("text")
        assert d.changed == {"counting"}
        d.toggle("counting")                                       # [지우기] (asks first)
        assert not plugins.enabled("counting") and d.buttons["counting"].cget("text") == "다운로드"
        d.destroy()
    finally:
        root.destroy()


def test_settings_switch_stays_off_when_locked(locked, conn, monkeypatch):
    from conftest import new_tk_root
    from app.ui import dialogs, retro
    from app.ui.main_window import App
    root = new_tk_root()
    try:
        retro.init(root)
        monkeypatch.setattr(dialogs, "message", lambda *a, **kw: None)     # [닫기]
        app = App(root, conn)
        st = app.tabs["settings"]
        app.show_tab("settings")
        st.table_on.set(1)
        st.toggle_tables()
        assert st.table_on.get() == 0 and m.get_setting(conn, "table_on", "0") == "0"
        st.link_on.set(1)
        st.toggle_link()
        assert st.link_on.get() == 0 and not app.customer_on()
        assert app.link is None                     # nothing listens on the network
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_stock_is_a_basic_plugin_and_order_popups_are_a_download(locked):
    assert plugins.enabled("stock") and "stock" in plugins.unlocked()      # nothing downloaded
    assert not plugins.enabled("kitchen")
    assert plugins.PLUGINS["kitchen"][0] == "주방 주문 알림"
    assert "stock" not in plugins.PLUGINS                                  # no [다운로드] row
    assert plugins.ROLE_PLUGIN["kitchen"] == "stock"                       # 주방 laptop needs no download
    plugins.install("kitchen")
    assert plugins.enabled("kitchen") and plugins.enabled("stock")
