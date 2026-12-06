"""Plugins: the basic POS (selling, products, slips, sales summary, settings,
POS mode) is for everyone. The other features are plugins. They unlock with
a code the admin makes on the owner server (salesman-admin worker).

How a code unlocks (the only time the internet is used, on a button press):
  1. [설정] → [플러그인] → type the code → [등록].
  2. POST {WORKER_URL}/api/plugin {code, device} → the server answers with a
     *license*: which plugins, for which device, signed with the server's
     private key (RSA PKCS#1 v1.5, SHA-256).
  3. The license is checked here with the public key built into the program
     (PUBLIC_KEY) and kept in data/plugins.json. After that no internet is
     needed. A license is for one computer only (``device`` = hash of the
     Windows machine ID): copying the file to another PC unlocks nothing,
     and editing the file breaks the signature.
Getting the owner data (app/owner.py) sends the device too; the server then
adds a license for every plugin ("*") except the custom ones (CUSTOM).

No tkinter here (the windows are in app/ui/plugin_ui.py).
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import sys
import threading
import urllib.error
import urllib.request
import uuid

from . import paths

log = logging.getLogger("salesslip")

# id -> (name, what it does). Same ids as PLUGINS in salesman-admin/src/index.js.
PLUGINS = {
    "customer": ("손님 화면", "손님 쪽 화면, 광고, 손님이 직접 주문"),
    "tables": ("테이블", "테이블 번호, 테이블 현황, 테이블 캐릭터, 두 번째 화면"),
    "kitchen": ("주방 알림", "주방용 기기 (주문 알림 + 소리)"),
    "devices": ("연결 기기", "다른 노트북 연결, 두 번째 계산대, 순위판"),
    "autostart": ("행사날 자동 시작", "정한 날 컴퓨터를 켜면 이 프로그램만 켜기"),
    "counting": ("카운팅 스타 밤하늘에 펄", "켜면 입장권 파는 포스기로 바뀌어요. 입장권 번호·이름·재입장 횟수 관리"),
}
# Custom features: only their own code unlocks them (owner data "*" does not).
CUSTOM = frozenset({"counting"})
ALL = "*"
# connected-laptop roles (app/devices.py ROLES) -> the plugin each one needs
ROLE_PLUGIN = {"pos": "devices", "board": "devices", "customer": "customer",
               "table": "tables", "second": "tables", "kitchen": "kitchen"}

# The owner server's public key (GET {WORKER_URL}/api/pubkey). Empty = not set
# up yet: then nothing can be unlocked.
PUBLIC_KEY = {"n": "", "e": 65537}

API_PATH = "/api/plugin"
TIMEOUT = 20
FILE = "plugins.json"

ASK_ADMIN = "쓰고 싶으면 관리자에게 문의해 주세요."
NO_NET = "인터넷에 연결되어 있지 않아요. 연결한 뒤 다시 해 주세요."
NOT_READY = "플러그인 서버가 아직 준비되지 않았어요. 관리자에게 문의해 주세요."
BAD_CODE = "코드가 맞지 않아요. 다시 확인해 주세요."
FULL = "이 코드는 정해진 기기 수만큼 이미 다 썼어요. 관리자에게 문의해 주세요."
TOO_MANY = "너무 많이 시도했어요. 잠시 뒤에 다시 해 주세요. (많이 틀리면 15분 동안 막혀요)"
BROKEN = "받은 허가증이 맞지 않아요. 관리자에게 문의해 주세요."
FAILED = "코드를 등록하지 못했어요. 잠시 뒤에 다시 해 주세요."

CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
# DER DigestInfo prefix for SHA-256 (RFC 8017, 9.2 note 1)
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class PluginError(Exception):
    """A problem with a simple Korean message for the user."""


# ------------------------------------------------------------------ device
_device: str | None = None


def _machine_guid() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                return str(winreg.QueryValueEx(k, "MachineGuid")[0])
        except OSError:
            log.warning("plugins: no MachineGuid")
    else:
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                with open(p, encoding="ascii") as f:
                    got = f.read().strip()
                if got:
                    return got
            except OSError:
                pass
    return "node-%012x" % uuid.getnode()


def device_id() -> str:
    """This computer's number for licenses (a hash: the real ID is never sent)."""
    global _device
    if _device is None:
        _device = hashlib.sha256(("salesslip-device:" + _machine_guid()).encode("utf-8")).hexdigest()
    return _device


# ------------------------------------------------------------------ verify
def _b64url(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def verify(token: str, key: dict | None = None) -> dict | None:
    """The license's contents if its signature is right, else None.
    RSASSA-PKCS1-v1_5 with SHA-256 (RFC 8017 8.2.2): s^e mod n must equal
    00 01 FF..FF 00 || DigestInfo(SHA-256) || sha256(payload)."""
    key = key or PUBLIC_KEY
    try:
        n = int(key["n"], 16)
        e = int(key["e"])
        body_s, sig_s = token.strip().split(".")
        body, sig = _b64url(body_s), _b64url(sig_s)
    except (KeyError, ValueError, TypeError, AttributeError):
        return None
    k = (n.bit_length() + 7) // 8
    if n < (1 << 1000) or len(sig) != k:            # no key, or a toy key
        return None
    s = int.from_bytes(sig, "big")
    if s >= n:
        return None
    em = pow(s, e, n).to_bytes(k, "big")
    t = _SHA256_PREFIX + hashlib.sha256(body).digest()
    want = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    if k < len(t) + 11 or em != want:
        return None
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("plugins"), list):
        return None
    return data


# ------------------------------------------------------------------ store
_lock = threading.Lock()
_cache: tuple[str, frozenset] | None = None      # (data dir, unlocked plugin ids)


def _path() -> str:
    return os.path.join(paths.data_dir(), FILE)


def _tokens() -> list[str]:
    try:
        with open(_path(), encoding="utf-8") as f:
            got = json.load(f)
        return [t for t in got.get("licenses", []) if isinstance(t, str)]
    except (OSError, ValueError, AttributeError):
        return []


def _unlocked_from(tokens) -> frozenset:
    me = device_id()
    out: set[str] = set()
    for t in tokens:
        lic = verify(t)
        if lic and lic.get("device") == me:
            out.update(p for p in lic["plugins"] if isinstance(p, str))
    if ALL in out:
        out = (set(PLUGINS) - CUSTOM) | (out & CUSTOM) | {ALL}
    return frozenset(out)


_demo = False          # screenshots / self-test with demo data: everything shown


def unlock_all_for_demo(on: bool = True, custom=()) -> None:
    """Demo / tests: every normal plugin. A custom plugin (it changes how the
    whole POS works) only when named in ``custom``."""
    global _demo
    _demo = frozenset(PLUGINS) - CUSTOM | (frozenset(custom) & CUSTOM) | {ALL} if on else None


def unlocked() -> frozenset:
    """Plugin ids this computer may use."""
    global _cache
    if _demo:
        return _demo
    d = paths.data_dir()
    with _lock:
        if _cache is None or _cache[0] != d:
            _cache = (d, _unlocked_from(_tokens()))
        return _cache[1]


def enabled(name: str) -> bool:
    return name in unlocked()


def is_owner() -> bool:
    return ALL in unlocked()


def forget_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def add_license(token: str) -> list[str]:
    """Check a license and keep it. Returns the plugin ids it unlocks.
    Raises PluginError(BROKEN) if it is not for this computer or not signed."""
    lic = verify(token)
    if not lic or lic.get("device") != device_id():
        raise PluginError(BROKEN)
    with _lock:
        tokens = [t for t in _tokens() if t != token]
        code = lic.get("code")
        # one license per code: a newer one replaces the old one
        tokens = [t for t in tokens if (verify(t) or {}).get("code") != code]
        tokens.append(token)
        tmp = _path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"licenses": tokens}, f)
        os.replace(tmp, _path())
    forget_cache()
    return [p for p in lic["plugins"] if isinstance(p, str)]


# ------------------------------------------------------------------ code
def clean_code(text: str) -> str:
    """'abcd efgh-ijkl' -> 'ABCD-EFGH-IJKL'; '' if it cannot be a code."""
    c = "".join(ch for ch in str(text).upper() if ch.isalnum())
    if len(c) != 12 or any(ch not in CODE_CHARS for ch in c):
        return ""
    return f"{c[:4]}-{c[4:8]}-{c[8:]}"


def api_url(base: str | None = None) -> str:
    from . import owner
    base = (owner.WORKER_URL if base is None else base).strip().rstrip("/")
    if not base.startswith("https://") or not PUBLIC_KEY.get("n"):
        raise PluginError(NOT_READY)            # no server, or no key to check its answer
    return base + API_PATH


def activate(code: str, base: str | None = None, opener=None) -> list[str]:
    """Send the code to the owner server and keep the license it gives.
    For a background thread (no tkinter). Returns the unlocked plugin ids."""
    clean = clean_code(code)
    if not clean:
        raise PluginError(BAD_CODE)
    body = json.dumps({"code": clean, "device": device_id()}).encode("utf-8")
    req = urllib.request.Request(api_url(base), data=body, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "SalesSlip-plugin"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
            got = json.loads(r.read(64 * 1024).decode("utf-8"))
    except urllib.error.HTTPError as e:
        msg = {404: BAD_CODE, 409: FULL, 429: TOO_MANY, 503: NOT_READY}.get(e.code)
        if msg is None:
            log.warning("plugin code: HTTP %s", e.code)
            msg = FAILED
        raise PluginError(msg) from None
    except (urllib.error.URLError, OSError) as e:
        log.info("plugin code: no connection (%s)", e)
        raise PluginError(NO_NET) from None
    except (ValueError, UnicodeDecodeError):
        raise PluginError(BROKEN) from None
    if not isinstance(got, dict) or not isinstance(got.get("license"), str):
        raise PluginError(BROKEN)
    return add_license(got["license"])


def names(ids) -> str:
    if ALL in ids:
        return "전부"
    return ", ".join(PLUGINS[i][0] for i in PLUGINS if i in ids)
