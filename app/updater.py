"""Program update from GitHub — pure Python, no tkinter.

The Windows build (GitHub Actions) commits the new program to the branch it was
built from: ``dist/SalesSlip_Setup.exe`` (installer, folder build) and
``dist/SalesSlip.exe`` (one file), with the message
"build: Windows exe + installer (dist/) from <source sha>". So any branch that
has those files can be updated from.

- The build writes ``assets/build_info.json`` ({"sha", "branch", "built"}) into
  the exe; that is "this version".
- check(): the newest commit on the branch that changed the program file, and
  (GitHub compare) whether it is newer than this version.
- download(): the file of exactly that commit; its git blob SHA-1 must match
  what GitHub reports, so a broken download is never installed.
- Installed copy (unins000.exe next to the exe): the installer is started with
  /UPDATE=1 and the program closes; the installer waits until it has closed
  (named mutex), updates and starts it again. The data folder is not touched.
- One-file exe: the running exe is renamed to SalesSlip.old.exe (Windows allows
  renaming a running exe), the new one takes its name and is started.

Without internet nothing happens: selling never needs this.

Where it asks (sources(), first that answers wins):
1. The owner server (owner.WORKER_URL): ``/api/gh/...`` and ``/api/raw/...``
   are the same GitHub answers, fetched by the server with its own read-only
   key, so updates keep working after the repository is made private.
   The app itself has no key.
2. Public GitHub (works only while the repository is public).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import paths

log = logging.getLogger("salesslip")

REPO = "jinhyyuk-kk/Salesman"
API = "https://api.github.com/repos/" + REPO          # public GitHub
RAW = "https://raw.githubusercontent.com/" + REPO
SETUP_FILE = "dist/SalesSlip_Setup.exe"
ONEFILE_FILE = "dist/SalesSlip.exe"
MUTEX = "SalesSlip_Running_6C2F4E1A"          # also in installer.iss
TIMEOUT = 8
CHUNK = 64 * 1024
SRC_RE = re.compile(r"\bfrom ([0-9a-f]{7,40})\b")

NO_NET = "인터넷에 연결되어 있지 않아요. 연결한 뒤 다시 해 주세요."
BUSY = "GitHub가 잠깐 쉬라고 해요. 몇 분 뒤에 다시 해 주세요."
FAILED = "업데이트 정보를 받지 못했어요. 잠시 뒤에 다시 해 주세요."
BROKEN = "받은 파일이 망가졌어요. 다시 해 주세요."

JUST_UPDATED = False                           # started with --updated (main.py)
_mutex_handle = None


class UpdateError(Exception):
    """A problem with a simple Korean message for the user."""


# ------------------------------------------------------------- this version
def build_info() -> dict:
    """{"sha", "branch", "built"} written by the Windows build; {} when built by hand."""
    try:
        with open(paths.resource_path("assets", "build_info.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict) or not re.fullmatch(r"[0-9a-f]{40}", str(d.get("sha", ""))):
        return {}
    return {"sha": d["sha"], "branch": str(d.get("branch") or ""), "built": str(d.get("built") or "")}


def _date_text(iso: str) -> str:
    """'2026-12-05T06:28:04Z' -> '12월 5일 15:28' (local time)."""
    try:
        t = _dt.datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=_dt.timezone.utc)
        t = t.astimezone()
        return f"{t.month}월 {t.day}일 {t:%H:%M}"
    except (ValueError, TypeError):
        return ""


def version_text(info: dict | None = None) -> str:
    info = build_info() if info is None else info
    if not info:
        return "직접 만든 버전"
    when = _date_text(info.get("built", ""))
    return f"{when + ' ' if when else ''}버전 ({info['sha'][:7]})"


def mode() -> str:
    """'installer' (installed with the setup), 'onefile' (SalesSlip.exe alone), 'dev'."""
    if not paths.is_frozen():
        return "dev"
    d = paths.app_dir()
    if os.path.exists(os.path.join(d, "unins000.exe")) and os.path.isdir(os.path.join(d, "_internal")):
        return "installer"
    if os.path.isdir(os.path.join(d, "_internal")):
        return "folder"          # folder build copied by hand: the installer updates it in place
    return "onefile"


def program_file(m: str | None = None) -> str:
    return ONEFILE_FILE if (m or mode()) == "onefile" else SETUP_FILE


# ------------------------------------------------------------------ network
def _open(url: str, timeout: float = TIMEOUT, opener=None):
    req = urllib.request.Request(url, headers={"User-Agent": "SalesSlip-updater",
                                               "Accept": "application/vnd.github+json"})
    return (opener or urllib.request.urlopen)(req, timeout=timeout)


def _get_json(url: str, opener=None):
    """JSON from GitHub, or None for 404. UpdateError with a Korean message otherwise."""
    try:
        with _open(url, opener=opener) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        if e.code in (403, 429):
            raise UpdateError(BUSY) from None
        log.warning("update: HTTP %s for %s", e.code, url)
        raise UpdateError(FAILED) from None
    except (urllib.error.URLError, OSError) as e:     # no internet, DNS, timeout
        log.info("update: no connection (%s)", e)
        raise UpdateError(NO_NET) from None
    except ValueError:
        raise UpdateError(FAILED) from None


def _q(s: str) -> str:
    return urllib.parse.quote(s, safe="")


def sources() -> list[tuple[str, str]]:
    """(api, raw) base addresses to try, in order: the owner server, then public GitHub."""
    from . import owner
    out = []
    base = (owner.WORKER_URL or "").strip().rstrip("/")
    if base.startswith("https://"):
        out.append((base + "/api/gh", base + "/api/raw"))
    out.append((API, RAW))
    return out


def _source(opener=None) -> tuple[str, str, dict]:
    """The first source that answers with the repository info: (api, raw, repo info)."""
    err: UpdateError | None = None
    for api, raw in sources():
        try:
            repo = _get_json(api, opener)
        except UpdateError as e:
            log.info("update: %s did not answer", api.split("/api/")[0] if "/api/" in api else "GitHub")
            err = err if (err and err.args[0] != NO_NET) else e
            continue
        if isinstance(repo, dict) and repo.get("default_branch"):
            return api, raw, repo
    raise err or UpdateError(FAILED)


def branches(opener=None) -> list[str]:
    """Branch names of the repository (the default branch first)."""
    api, _, repo = _source(opener)
    names: list[str] = []
    for page in range(1, 6):
        d = _get_json(f"{api}/branches?per_page=100&page={page}", opener)
        if not d:
            break
        names += [b["name"] for b in d if isinstance(b, dict) and b.get("name")]
        if len(d) < 100:
            break
    first = repo.get("default_branch")
    if first in names:
        names.remove(first)
        names.insert(0, first)
    return names


def default_branch(opener=None) -> str:
    info = build_info()
    if info.get("branch"):
        return info["branch"]
    return _source(opener)[2].get("default_branch") or "main"


def check(branch: str, info: dict | None = None, file: str | None = None, opener=None) -> dict:
    """Is there a newer program on ``branch``?

    Returns {"branch", "available", "state", "commit", "src", "date", "file",
    "blob", "size"}; state: "same" (this version), "ahead" (this version is
    newer), "newer", "other" (a different branch's version) or "none" (no
    program file on the branch yet)."""
    info = build_info() if info is None else info
    file = file or program_file()
    branch = (branch or "").strip()
    if not branch:
        raise UpdateError("브랜치 이름이 비어 있어요.")
    api, raw, _ = _source(opener)
    res = {"branch": branch, "available": False, "state": "none", "commit": "", "src": "",
           "date": "", "file": file, "blob": "", "size": 0, "raw": raw}
    d = _get_json(f"{api}/commits?sha={_q(branch)}&path={_q(file)}&per_page=1", opener)
    if d is None:
        raise UpdateError(f"'{branch}' 브랜치를 찾을 수 없어요.")
    if not d:
        return res
    c = d[0]
    res["commit"] = c["sha"]
    res["date"] = c.get("commit", {}).get("committer", {}).get("date", "")
    m = SRC_RE.search(c.get("commit", {}).get("message", ""))
    res["src"] = m.group(1) if m else ""
    ours = info.get("sha", "")
    if ours and res["src"] and ours.startswith(res["src"]):
        res["state"] = "same"
    elif ours and res["src"]:
        cmp = _get_json(f"{api}/compare/{res['src']}...{ours}?per_page=1", opener)
        status = (cmp or {}).get("status")
        res["state"] = {"identical": "same", "ahead": "ahead", "behind": "newer"}.get(status, "other")
    else:
        res["state"] = "other"
    res["available"] = res["state"] in ("newer", "other")
    if res["available"]:
        meta = _get_json(f"{api}/contents/{file}?ref={res['commit']}", opener) or {}
        res["blob"], res["size"] = str(meta.get("sha") or ""), int(meta.get("size") or 0)
        if not res["blob"] or res["size"] <= 0:
            raise UpdateError(FAILED)
    return res


def describe(res: dict) -> str:
    """One or two simple Korean lines about a check() result."""
    when = _date_text(res.get("date", ""))
    tag = f"{when} ({res['src'][:7]})" if res.get("src") else when
    return {
        "same": "지금이 최신 버전이에요.",
        "ahead": "지금 버전이 이 브랜치보다 더 새것이에요.",
        "newer": f"새 버전이 있어요! {tag}",
        "other": f"이 브랜치의 버전으로 바꿀 수 있어요. {tag}",
        "none": f"'{res.get('branch', '')}' 브랜치에는 아직 프로그램 파일이 없어요.",
    }.get(res.get("state"), "")


def git_blob_sha(data_len: int) -> "hashlib._Hash":
    h = hashlib.sha1()
    h.update(b"blob %d\0" % data_len)
    return h


def download(res: dict, dest_dir: str | None = None, progress=None, cancel=None, opener=None) -> str:
    """Download the program file of ``res`` (from check). progress(done, total);
    cancel() -> True stops. Returns the saved path (only after the check passed)."""
    dest_dir = dest_dir or update_dir()
    os.makedirs(dest_dir, exist_ok=True)
    final = os.path.join(dest_dir, os.path.basename(res["file"]))
    part = final + ".part"
    total = int(res["size"])
    h = git_blob_sha(total)
    done = 0
    head = b""
    try:
        with _open(f"{res.get('raw') or RAW}/{res['commit']}/{res['file']}", timeout=30, opener=opener) as r, \
                open(part, "wb") as f:
            while True:
                if cancel and cancel():
                    raise UpdateError("업데이트를 멈췄어요.")
                buf = r.read(CHUNK)
                if not buf:
                    break
                if len(head) < 2:
                    head += buf[:2]
                f.write(buf)
                h.update(buf)
                done += len(buf)
                if done > total:
                    raise UpdateError(BROKEN)
                if progress:
                    progress(done, total)
    except UpdateError:
        _remove(part)
        raise
    except urllib.error.HTTPError as e:
        _remove(part)
        raise UpdateError(BUSY if e.code in (403, 429) else FAILED) from None
    except OSError as e:
        _remove(part)
        if getattr(e, "errno", None) == 28:              # ENOSPC
            raise UpdateError("저장 공간이 모자라요. 필요 없는 파일을 지우고 다시 해 주세요.") from None
        if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)) or "timed out" in str(e):
            raise UpdateError("받는 중에 인터넷이 끊겼어요. 다시 해 주세요.") from None
        raise UpdateError(BROKEN) from None
    if done != total or h.hexdigest() != res["blob"] or head[:2] != b"MZ":
        _remove(part)
        raise UpdateError(BROKEN)
    os.replace(part, final)
    return final


def _remove(p: str) -> None:
    try:
        os.remove(p)
    except OSError:
        pass


def update_dir() -> str:
    return os.path.join(paths.data_dir(), "update")


def cleanup() -> None:
    """At start: remove the old exe and downloaded files of an earlier update."""
    if paths.is_frozen():
        _remove(os.path.splitext(sys.executable)[0] + ".old.exe")
    d = update_dir()
    if os.path.isdir(d):
        for n in os.listdir(d):
            _remove(os.path.join(d, n))         # a running installer stays (locked) until next time


# ------------------------------------------------------------------ install
def installer_command(setup: str, app_dir: str, log_path: str | None = None) -> list[str]:
    """Silent update (Inno Setup command line; /UPDATE=1 makes it start the program again)."""
    cmd = [setup, "/SP-", "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/UPDATE=1",
           f"/DIR={app_dir}"]
    if log_path:
        cmd.append(f"/LOG={log_path}")
    return cmd


def _detached() -> dict:
    if sys.platform == "win32":
        return {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                "close_fds": True}
    return {"start_new_session": True, "close_fds": True}


def start_installer(setup: str) -> None:
    """Start the installer; the caller closes the program right after."""
    cmd = installer_command(setup, paths.app_dir(), os.path.join(update_dir(), "setup.log"))
    subprocess.Popen(cmd, cwd=os.path.dirname(setup), **_detached())


def replace_onefile(new_exe: str, exe: str | None = None) -> str:
    """Put the downloaded exe in place of the running one. Returns the exe path."""
    exe = exe or sys.executable
    old = os.path.splitext(exe)[0] + ".old.exe"
    _remove(old)
    os.replace(exe, old)                 # a running exe can be renamed (not deleted) on Windows
    try:
        os.replace(new_exe, exe)
    except OSError:
        os.replace(old, exe)             # put the working one back
        raise
    return exe


def start_updated(exe: str | None = None) -> None:
    """Start the (new) program; it waits until this one has closed."""
    cmd = paths.relaunch_command(["--updated"])
    if exe:
        cmd[0] = exe
    subprocess.Popen(cmd, cwd=paths.app_dir(), **_detached())


def apply(path: str, m: str | None = None) -> None:
    """Start installing ``path`` (from download). The caller then closes the program."""
    m = m or mode()
    if m in ("installer", "folder"):     # a hand-copied folder becomes an installed copy
        start_installer(path)
    elif m == "onefile":
        start_updated(replace_onefile(path))
    else:
        raise UpdateError("이 프로그램은 설치 프로그램이나 SalesSlip.exe 로 켰을 때만 업데이트할 수 있어요.")


# ------------------------------------------------------------ running mutex
def hold_mutex() -> None:
    """Windows: a named mutex while the program runs (the installer waits for it)."""
    global _mutex_handle
    if sys.platform != "win32" or _mutex_handle is not None:
        return
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        k32.CreateMutexW.restype = wintypes.HANDLE
        _mutex_handle = k32.CreateMutexW(None, False, MUTEX)
    except Exception:
        log.warning("running mutex not created")


def other_running() -> bool:
    """Windows: is a program holding the mutex (another copy, or the old one)?"""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    k32.OpenMutexW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    SYNCHRONIZE = 0x00100000
    h = k32.OpenMutexW(SYNCHRONIZE, False, MUTEX)
    if h:
        k32.CloseHandle(h)
        return True
    return False


def wait_previous(timeout: float = 30.0) -> bool:
    """After an update: wait until the old program has closed. True if it did."""
    end = time.monotonic() + timeout
    while other_running():
        if time.monotonic() > end:
            return False
        time.sleep(0.3)
    return True


# --------------------------------------------------------------- settings
def auto_on(conn) -> bool:
    from . import models
    return (models.get_setting(conn, "update_auto") or "1") != "0"


def set_auto(conn, on: bool) -> None:
    from . import db, models
    with db.transaction(conn):
        models.set_setting(conn, "update_auto", "1" if on else "0")


def saved_branch(conn) -> str:
    from . import models
    return (models.get_setting(conn, "update_branch") or "").strip()


def set_branch(conn, name: str) -> None:
    from . import db, models
    with db.transaction(conn):
        models.set_setting(conn, "update_branch", name.strip())


def run_cli(branch: str | None, out_path: str | None) -> int:
    """--check-update: print/write the check result (Windows CI uses it). 0 = check worked."""
    lines = [f"mode={mode()}", f"version={version_text()}", f"build={json.dumps(build_info())}"]
    code = 0
    try:
        b = branch or default_branch()
        res = check(b)
        lines += [f"branch={b}", f"state={res['state']}", f"commit={res['commit']}", f"src={res['src']}",
                  f"size={res['size']}", describe(res)]
    except UpdateError as e:
        lines.append(f"error={e}")
        code = 1
    text = "\n".join(lines) + "\n"
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        try:
            sys.stdout.write(text)
        except (AttributeError, OSError):
            pass
    return code
