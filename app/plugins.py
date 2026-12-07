"""Plugins: the basic POS (selling, products, slips, sales summary, settings,
POS mode) is for everyone. The other features are plugins.

Download (no internet, no code): [설정] → [플러그인] → [다운로드] next to a
plugin → the warning (WARNING) → it is installed on this computer at once
(saved as "installed" in data/plugins.json). [지우기] takes it off again.
An owner data zip (app/owner.py) can list plugins to download too.

Older signed licenses in data/plugins.json (from the closed owner server) are
still read: verify() checks them with PUBLIC_KEY, for this computer only.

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
import uuid

from . import paths

log = logging.getLogger("salesslip")

# id -> (name, what it does). Same ids as PLUGINS in salesman-admin/src/index.js.
PLUGINS = {
    "customer": ("손님 화면", "손님 쪽 화면, 광고, 손님이 직접 주문"),
    "tables": ("테이블", "테이블 번호, 테이블 현황, 테이블 캐릭터, 두 번째 화면"),
    "kitchen": ("주방 주문 알림", "주방 기기에 새 주문을 크게 띄우고 '딩동' 소리 내기"),
    "devices": ("연결 기기", "다른 노트북 연결, 두 번째 계산대, 순위판"),
    "autostart": ("행사날 자동 시작", "정한 날 컴퓨터를 켜면 이 프로그램만 켜기"),
    "counting": ("카운팅 스타 밤하늘에 펄", "켜면 입장권 파는 포스기로 바뀌어요. 입장권 번호·이름·재입장 횟수 관리"),
}
# Basic plugins: part of every copy, always on, nothing to download.
# 주방 재고 전송: the 주방 laptop (its table board + [재고 알림]) sends 재고 부족 /
# 다 떨어짐 / 다시 있음 to the cashier. The new-order pop-ups are the "kitchen" plugin.
BASIC = {
    "stock": ("주방 재고 전송", "주방 기기에서 재고 부족·다 떨어짐·다시 있음을 계산대로 보내기"),
}
# Custom features: only their own code unlocks them (owner data "*" does not).
CUSTOM = frozenset({"counting"})
ALL = "*"
# connected-laptop roles (app/devices.py ROLES) -> the plugin each one needs
ROLE_PLUGIN = {"pos": "devices", "board": "devices", "customer": "customer",
               "table": "tables", "second": "tables", "kitchen": "stock"}

# Public key for old signed licenses. Empty = none are accepted.
PUBLIC_KEY = {"n": "", "e": 65537}

FILE = "plugins.json"

# Shown before every download (the user's own words).
WARNING = ("능숙한 개발자 외에 이 기능을 써 코드가 꼬이는 순간\n"
           "계약된 기술지원을 제외한 모든 기술지원이 불가합니다!")

BROKEN = "허가증이 맞지 않아요."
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


def _read() -> dict:
    try:
        with open(_path(), encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _tokens() -> list[str]:
    got = _read().get("licenses", [])
    return [t for t in got if isinstance(t, str)] if isinstance(got, list) else []


def _installed() -> list[str]:
    got = _read().get("installed", [])
    return [p for p in got if p in PLUGINS] if isinstance(got, list) else []


def _write(tokens: list[str], installed: list[str]) -> None:
    """Save both lists (temp file + os.replace: never half written). Call with _lock held."""
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"licenses": tokens, "installed": installed}, f, ensure_ascii=False)
    os.replace(tmp, _path())


def _unlocked_from(tokens, installed=()) -> frozenset:
    me = device_id()
    out: set[str] = set(installed)
    for t in tokens:
        lic = verify(t)
        if lic and lic.get("device") == me:
            out.update(p for p in lic["plugins"] if isinstance(p, str))
    if ALL in out:
        out = (set(PLUGINS) - CUSTOM) | (out & CUSTOM) | {ALL}
    return frozenset(out | set(BASIC))


_demo = False          # screenshots / self-test with demo data: everything shown


def unlock_all_for_demo(on: bool = True, custom=()) -> None:
    """Demo / tests: every normal plugin. A custom plugin (it changes how the
    whole POS works) only when named in ``custom``."""
    global _demo
    _demo = (frozenset(PLUGINS) - CUSTOM | (frozenset(custom) & CUSTOM) | frozenset(BASIC) | {ALL}
             if on else None)


def unlocked() -> frozenset:
    """Plugin ids this computer may use."""
    global _cache
    if _demo:
        return _demo
    d = paths.data_dir()
    with _lock:
        if _cache is None or _cache[0] != d:
            _cache = (d, _unlocked_from(_tokens(), _installed()))
        return _cache[1]


def enabled(name: str) -> bool:
    return name in BASIC or name in unlocked()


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
        _write(tokens, _installed())
    forget_cache()
    return [p for p in lic["plugins"] if isinstance(p, str)]


# ------------------------------------------------------------------ download
def installed() -> frozenset:
    """Plugins downloaded on this computer with [다운로드]."""
    with _lock:
        return frozenset(_installed())


def install(pid: str) -> None:
    """[다운로드]: the plugin can be used from now on (no internet).
    Raises OSError if data/plugins.json cannot be written."""
    if pid not in PLUGINS:
        raise ValueError(pid)
    with _lock:
        now = _installed()
        if pid not in now:
            _write(_tokens(), now + [pid])
    forget_cache()
    log.info("plugin downloaded: %s", pid)


def uninstall(pid: str) -> None:
    """[지우기]: take a downloaded plugin off again (its saved data stays)."""
    with _lock:
        now = _installed()
        if pid in now:
            _write(_tokens(), [p for p in now if p != pid])
    forget_cache()
    log.info("plugin removed: %s", pid)


def names(ids) -> str:
    if ALL in ids:
        return "전부"
    return ", ".join(PLUGINS[i][0] for i in PLUGINS if i in ids)
