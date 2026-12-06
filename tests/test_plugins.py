"""Plugins: everything but the basic POS is locked until a code from the admin
(or the owner data) unlocks it on this computer (app/plugins.py)."""
import base64
import hashlib
import io
import json
import random
import time
import urllib.error

import pytest

from app import models as m
from app import owner, plugins, tables

BASE = "https://owner.example.workers.dev"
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
    monkeypatch.setattr(owner, "WORKER_URL", BASE)
    yield rsa_key
    plugins.forget_cache()


def lic(key, plugs, device=None, code=CODE):
    return sign(key, {"v": 1, "code": code, "device": device or plugins.device_id(),
                      "plugins": plugs, "issued": "2026-12-06"})


class Resp(io.BytesIO):
    def __init__(self, data, headers=None):
        super().__init__(data)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def http_error(code):
    return urllib.error.HTTPError("u", code, "x", {}, None)


def server(answer=None, err=None):
    seen = []

    def op(req, timeout=None):
        seen.append((req.full_url, json.loads(req.data.decode())))
        if err is not None:
            raise err
        return Resp(json.dumps(answer).encode())
    op.seen = seen
    return op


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
    assert plugins.unlocked() == frozenset()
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
    assert plugins.unlocked() == {"customer", "kitchen", "autostart"}


def test_tables_need_the_plugin_even_if_switched_on(locked, conn):
    m.set_setting(conn, "table_on", "1")          # e.g. from an old version
    assert not tables.is_on(conn)
    plugins.add_license(lic(locked, ["tables"]))
    assert tables.is_on(conn)


# ----------------------------------------------------------------- codes
def test_code_is_cleaned():
    assert plugins.clean_code(" abcd efgh-jkLm ") == CODE
    for bad in ("", "ABCD-EFGH", "ABCD-EFGH-JKL0", "ABCD-EFGH-JKLI", "ABCD-EFGH-JKLMN"):
        assert plugins.clean_code(bad) == ""                 # 0 O 1 I are never in a code


def test_activate_sends_code_and_device(locked):
    op = server({"license": lic(locked, ["kitchen"]), "plugins": ["kitchen"]})
    assert plugins.activate("abcd-efgh-jklm", opener=op) == ["kitchen"]
    assert op.seen == [(BASE + "/api/plugin", {"code": CODE, "device": plugins.device_id()})]
    assert plugins.enabled("kitchen")


def test_activate_messages(locked):
    for err, msg in ((http_error(404), plugins.BAD_CODE), (http_error(409), plugins.FULL),
                     (http_error(429), plugins.TOO_MANY), (http_error(500), plugins.FAILED),
                     (urllib.error.URLError("down"), plugins.NO_NET)):
        with pytest.raises(plugins.PluginError) as e:
            plugins.activate(CODE, opener=server(err=err))
        assert str(e.value) == msg
    # a license not signed by the owner server: refused, nothing unlocked
    fake = {"license": lic({**locked, "d": locked["d"] + 2}, ["*"])}
    with pytest.raises(plugins.PluginError) as e:
        plugins.activate(CODE, opener=server(fake))
    assert str(e.value) == plugins.BROKEN and plugins.unlocked() == frozenset()
    # a typo: nothing is sent
    op = server({})
    with pytest.raises(plugins.PluginError) as e:
        plugins.activate("ABCD", opener=op)
    assert str(e.value) == plugins.BAD_CODE and op.seen == []


def test_not_ready_without_server_or_key(locked, monkeypatch):
    op = server({})
    monkeypatch.setattr(owner, "WORKER_URL", "")
    with pytest.raises(plugins.PluginError) as e:
        plugins.activate(CODE, opener=op)
    assert str(e.value) == plugins.NOT_READY
    monkeypatch.setattr(owner, "WORKER_URL", BASE)
    monkeypatch.setattr(plugins, "PUBLIC_KEY", {"n": "", "e": 65537})
    with pytest.raises(plugins.PluginError):
        plugins.activate(CODE, opener=op)
    assert op.seen == []


def test_owner_data_unlocks_every_plugin(locked):
    menu = {"version": 1, "shop_name": "지혜's 22", "products": [], "sets": [], "settings": {}}
    pack = owner.build_zip(menu, {})
    seen = []

    def op(req, timeout=None):
        body = json.loads(req.data.decode())
        seen.append(body)
        return Resp(pack, {"X-Plugin-License": lic(locked, ["*"], device=body["device"], code="owner")})
    owner.fetch("owner22", "pw", base=BASE, opener=op)
    assert seen[0]["device"] == plugins.device_id()
    assert plugins.is_owner()


def test_owner_data_without_license_still_works(locked):
    menu = {"version": 1, "shop_name": "가게", "products": [], "sets": [], "settings": {}}
    pack = owner.build_zip(menu, {})
    got, _ = owner.fetch("o", "p", base=BASE, opener=lambda req, timeout=None: Resp(pack))
    assert got["shop_name"] == "가게" and not plugins.is_owner()


# -------------------------------------------------------------- windows
def _pump(root, cond, secs=5):
    end = time.time() + secs
    while not cond() and time.time() < end:
        root.update()
        time.sleep(0.02)


def test_locked_feature_says_ask_the_admin(locked, monkeypatch):
    from conftest import new_tk_root
    from app.ui import dialogs, plugin_ui, retro
    root = new_tk_root()
    try:
        retro.init(root)
        shown = []
        monkeypatch.setattr(dialogs, "message", lambda kind, msg, parent=None, buttons=(), **kw:
                            shown.append((msg, [b[0] for b in buttons])) or None)
        assert plugin_ui.require(root, "kitchen") is False
        assert "플러그인" in shown[0][0] and "관리자에게 문의" in shown[0][0]
        assert shown[0][1] == ["코드 넣기", "닫기"]
        plugins.add_license(lic(locked, ["kitchen"]))
        shown.clear()
        assert plugin_ui.require(root, "kitchen") is True and shown == []
    finally:
        root.destroy()


def test_plugin_window_registers_a_code(locked, monkeypatch):
    from conftest import new_tk_root
    from app.ui import plugin_ui, retro
    root = new_tk_root()
    try:
        retro.init(root)
        op = server({"license": lic(locked, ["customer", "devices"])})
        real = plugins.activate
        monkeypatch.setattr(plugins, "activate", lambda code: real(code, opener=op))
        d = plugin_ui.PluginDialog(root)
        assert d.rows["customer"].cget("text") == "잠김"
        d.code.set("ABCD")                                     # too short: says so, sends nothing
        d.register()
        assert "다시 확인" in d.msg.cget("text") and op.seen == []
        d.code.set("abcd efgh jklm")
        d.register()
        _pump(root, lambda: "풀렸어요" in d.msg.cget("text"))
        assert d.msg.cget("text") == "플러그인이 풀렸어요! (손님 화면, 연결 기기)"
        assert "쓸 수 있어요" in d.rows["customer"].cget("text")
        assert d.rows["kitchen"].cget("text") == "잠김"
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
