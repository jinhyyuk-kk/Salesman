"""Program update from GitHub (app/updater.py, app/ui/update_ui.py).

No real network here: GitHub's answers are faked with the JSON shapes that
api.github.com really returns (checked by hand: commits?path=, compare,
contents of a >1 MB file gives sha+size with encoding "none")."""
import hashlib
import io
import json
import os
import sys
import time
import urllib.error

import pytest

from app import db, models as m, paths, updater

BRANCH = "claude/zen-pasteur-8kx1gn"
OURS = "c7718ebdf314c64413e84ee3d18ecad439f88857"
NEWER_SRC = "1234567"
DIST = "385be746f96f6f823e9adc9945a1473b33fd2695"
PROGRAM = b"MZ" + bytes(range(256)) * 300            # a fake exe


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def fake_github(src=NEWER_SRC, compare="behind", data=PROGRAM, commits=True, fail=None):
    """An opener answering like GitHub. Records the URLs asked."""
    asked = []

    def opener(req, timeout=None):
        url = req.full_url
        asked.append(url)
        if fail == "offline":
            raise urllib.error.URLError("no route")
        if fail == "limit":
            raise urllib.error.HTTPError(url, 403, "rate limit", {}, None)
        if "/commits?" in url:
            if "no-such" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            body = [] if not commits else [{"sha": DIST, "commit": {
                "message": f"build: Windows exe + installer (dist/) from {src}",
                "committer": {"date": "2026-12-05T06:28:04Z"}}}]
        elif "/compare/" in url:
            body = {"status": compare, "ahead_by": 0, "behind_by": 1}
        elif "/contents/" in url:
            body = {"sha": blob_sha(data), "size": len(data), "encoding": "none", "content": ""}
        elif "/branches" in url:
            body = [{"name": "feature/a"}, {"name": BRANCH}]
        elif url.startswith(updater.RAW) or "/api/raw/" in url:
            return FakeResp(data)
        elif url == updater.API or url.endswith("/api/gh"):
            body = {"default_branch": BRANCH}
        else:
            raise AssertionError(url)
        return FakeResp(json.dumps(body).encode())
    opener.asked = asked
    return opener


INFO = {"sha": OURS, "branch": BRANCH, "built": "2026-12-05T06:20:00Z"}


# ------------------------------------------------------------------ check
def test_check_states():
    same = updater.check(BRANCH, INFO, updater.SETUP_FILE, fake_github(src=OURS[:7]))
    assert same["state"] == "same" and not same["available"]
    assert "최신" in updater.describe(same)

    op = fake_github(compare="behind")
    new = updater.check(BRANCH, INFO, updater.SETUP_FILE, op)
    assert new["state"] == "newer" and new["available"]
    assert new["commit"] == DIST and new["src"] == NEWER_SRC
    assert new["blob"] == blob_sha(PROGRAM) and new["size"] == len(PROGRAM)
    assert f"compare/{NEWER_SRC}...{OURS}" in " ".join(op.asked)       # base = branch, head = ours
    assert any(f"contents/dist/SalesSlip_Setup.exe?ref={DIST}" in u for u in op.asked)
    assert "새 버전" in updater.describe(new)

    ahead = updater.check(BRANCH, INFO, updater.SETUP_FILE, fake_github(compare="ahead"))
    assert ahead["state"] == "ahead" and not ahead["available"]
    other = updater.check(BRANCH, INFO, updater.SETUP_FILE, fake_github(compare="diverged"))
    assert other["state"] == "other" and other["available"]
    none = updater.check(BRANCH, INFO, updater.SETUP_FILE, fake_github(commits=False))
    assert none["state"] == "none" and not none["available"] and "아직" in updater.describe(none)
    hand = updater.check(BRANCH, {}, updater.SETUP_FILE, fake_github())     # built by hand
    assert hand["state"] == "other" and hand["available"]


def test_check_errors_are_simple_korean():
    with pytest.raises(updater.UpdateError, match="찾을 수 없어요"):
        updater.check("no-such-branch", INFO, updater.SETUP_FILE, fake_github())
    with pytest.raises(updater.UpdateError) as e:
        updater.check(BRANCH, INFO, updater.SETUP_FILE, fake_github(fail="offline"))
    assert str(e.value) == updater.NO_NET
    with pytest.raises(updater.UpdateError) as e:
        updater.check(BRANCH, INFO, updater.SETUP_FILE, fake_github(fail="limit"))
    assert str(e.value) == updater.BUSY
    with pytest.raises(updater.UpdateError):
        updater.check("  ", INFO, updater.SETUP_FILE, fake_github())


def test_branches_default_first():
    assert updater.branches(fake_github()) == [BRANCH, "feature/a"]


# --------------------------------------------------------------- download
def test_download_checks_the_git_blob_sha(tmp_path):
    res = updater.check(BRANCH, INFO, updater.SETUP_FILE, fake_github())
    seen = []
    path = updater.download(res, str(tmp_path), progress=lambda d, t: seen.append((d, t)),
                            opener=fake_github())
    assert open(path, "rb").read() == PROGRAM
    assert os.path.basename(path) == "SalesSlip_Setup.exe"
    assert seen[-1] == (len(PROGRAM), len(PROGRAM))
    # a broken download (different bytes) is never kept
    bad = PROGRAM[:-1] + b"X"
    os.remove(path)
    with pytest.raises(updater.UpdateError) as e:
        updater.download(res, str(tmp_path), opener=fake_github(data=bad))
    assert str(e.value) == updater.BROKEN
    assert os.listdir(tmp_path) == []
    # not an exe (no MZ) even with a matching hash
    txt = b"<html>not found</html>"
    res2 = dict(res, blob=blob_sha(txt), size=len(txt))
    with pytest.raises(updater.UpdateError):
        updater.download(res2, str(tmp_path), opener=fake_github(data=txt))
    # stopped by the user
    with pytest.raises(updater.UpdateError, match="멈췄어요"):
        updater.download(res, str(tmp_path), cancel=lambda: True, opener=fake_github())
    assert os.listdir(tmp_path) == []


# ------------------------------------------------------------ this version
def test_build_info_and_version_text(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    monkeypatch.setattr(paths, "resource_dir", lambda: str(tmp_path))
    assert updater.build_info() == {} and updater.version_text() == "직접 만든 버전"
    (tmp_path / "assets" / "build_info.json").write_text(json.dumps(INFO), encoding="utf-8")
    assert updater.build_info() == INFO
    assert "(c7718eb)" in updater.version_text() and "12월 5일" in updater.version_text()
    (tmp_path / "assets" / "build_info.json").write_text('{"sha": "nope"}', encoding="utf-8")
    assert updater.build_info() == {}


def test_mode(tmp_path, monkeypatch):
    assert updater.mode() == "dev"
    exe = tmp_path / "SalesSlip.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert updater.mode() == "onefile" and updater.program_file() == updater.ONEFILE_FILE
    (tmp_path / "_internal").mkdir()
    assert updater.mode() == "folder" and updater.program_file() == updater.SETUP_FILE
    (tmp_path / "unins000.exe").write_bytes(b"MZ")
    assert updater.mode() == "installer"


# ----------------------------------------------------------------- install
def test_installer_command_is_silent_update():
    cmd = updater.installer_command(r"C:\x\SalesSlip_Setup.exe", r"C:\Users\학생\SalesSlip", r"C:\x\setup.log")
    assert cmd[0] == r"C:\x\SalesSlip_Setup.exe"
    for a in ("/SP-", "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/UPDATE=1",
              r"/DIR=C:\Users\학생\SalesSlip", r"/LOG=C:\x\setup.log"):
        assert a in cmd


def test_installer_restarts_the_program_after_an_update():
    text = open(os.path.join(paths.PROJECT_ROOT, "installer.iss"), encoding="utf-8").read()
    assert updater.MUTEX in text                                # waits for the same mutex
    assert "CheckForMutexes(RunningMutex)" in text
    assert "ExpandConstant('{param:UPDATE|0}') = '1'" in text
    run = [ln for ln in text.splitlines() if "--updated" in ln]
    assert run and "Check: IsUpdate" in run[0] and "postinstall" not in run[0] and "skipifsilent" not in run[0]


def test_replace_onefile_keeps_a_working_exe(tmp_path):
    exe = tmp_path / "SalesSlip.exe"
    exe.write_bytes(b"MZ old")
    new = tmp_path / "update" / "SalesSlip.exe"
    new.parent.mkdir()
    new.write_bytes(b"MZ new")
    assert updater.replace_onefile(str(new), str(exe)) == str(exe)
    assert exe.read_bytes() == b"MZ new"
    assert (tmp_path / "SalesSlip.old.exe").read_bytes() == b"MZ old"
    # the new file is missing: the old exe goes back in place
    with pytest.raises(OSError):
        updater.replace_onefile(str(tmp_path / "gone.exe"), str(exe))
    assert exe.read_bytes() == b"MZ new"


def test_cleanup_removes_downloads(data_dir):
    d = updater.update_dir()
    os.makedirs(d)
    open(os.path.join(d, "SalesSlip_Setup.exe"), "wb").close()
    open(os.path.join(d, "SalesSlip_Setup.exe.part"), "wb").close()
    updater.cleanup()
    assert os.listdir(d) == []


@pytest.mark.skipif(sys.platform != "win32", reason="named mutex is Windows only")
def test_running_mutex_is_seen_by_another_process():
    import subprocess
    code = ("import sys; sys.path.insert(0, %r); from app import updater; "
            "sys.exit(0 if updater.other_running() else 1)" % paths.PROJECT_ROOT)
    assert subprocess.run([sys.executable, "-c", code]).returncode == 1     # nobody holds it yet
    updater.hold_mutex()
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
    assert updater.wait_previous(0.5) is False      # this process holds it


def test_settings(conn):
    assert updater.auto_on(conn) and updater.saved_branch(conn) == ""
    updater.set_auto(conn, False)
    updater.set_branch(conn, " feature/a ")
    assert not updater.auto_on(conn) and updater.saved_branch(conn) == "feature/a"


def test_main_has_update_options():
    import main
    a = main.parse_args(["--check-update", "--branch", "x", "--update-log", "o.txt"])
    assert a.check_update and a.branch == "x" and a.update_log == "o.txt"
    assert main.parse_args(["--updated"]).updated


def test_run_cli_writes_result(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "check", lambda b: {"state": "same", "commit": DIST, "src": OURS[:7],
                                                     "size": 0, "branch": b, "date": ""})
    out = tmp_path / "u.txt"
    assert updater.run_cli(BRANCH, str(out)) == 0
    text = out.read_text(encoding="utf-8")
    assert f"branch={BRANCH}" in text and "state=same" in text and "mode=dev" in text

    def offline(b):
        raise updater.UpdateError(updater.NO_NET)
    monkeypatch.setattr(updater, "check", offline)
    assert updater.run_cli(BRANCH, str(out)) == 1
    assert "인터넷" in out.read_text(encoding="utf-8")


# --------------------------------------------------------------------- UI
def pump(root, until=None, secs=3.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        root.update()
        if until and until():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def ui(conn, monkeypatch):
    from conftest import new_tk_root
    from app.ui import dialogs, retro
    root = new_tk_root()
    retro.init(root)
    m.set_password(conn, "pass1234")
    calls = {"warn": [], "apply": [], "exit": 0}
    monkeypatch.setattr(dialogs, "yesno", lambda msg, parent=None: True)
    monkeypatch.setattr(dialogs, "warn", lambda msg, parent=None: calls["warn"].append(msg))
    monkeypatch.setattr(updater, "mode", lambda: "installer")
    yield root, calls, monkeypatch
    try:
        root.destroy()
    except Exception:
        pass


def test_update_window_downloads_backs_up_and_starts_installer(ui, conn, tmp_path):
    from app.ui import dialogs, update_ui
    root, calls, mp = ui
    res = updater.check(BRANCH, INFO, updater.SETUP_FILE, fake_github())
    mp.setattr(updater, "check", lambda b: res)
    got = tmp_path / "SalesSlip_Setup.exe"

    def fake_download(r, progress=None, cancel=None):
        progress(r["size"] // 2, r["size"])
        time.sleep(0.3)
        got.write_bytes(PROGRAM)
        return str(got)
    mp.setattr(updater, "download", fake_download)
    mp.setattr(updater, "apply", lambda path, mode=None: calls["apply"].append((path, mode)))

    def on_exit():
        calls["exit"] += 1
    d = update_ui.UpdateDialog(root, conn, on_exit)
    assert pump(root, lambda: str(d.go_btn.cget("state")) == "normal")     # check ran by itself
    assert "새 버전" in d.state.cget("text")
    # wrong password: nothing happens
    mp.setattr(dialogs, "ask_text", lambda *a, **k: "wrong")
    d.go()
    assert calls["warn"] == ["비밀번호가 맞지 않아요."] and not calls["apply"]
    mp.setattr(dialogs, "ask_text", lambda *a, **k: "pass1234")
    d.go()
    assert pump(root, lambda: "%" in d.state.cget("text"))
    assert pump(root, lambda: calls["exit"] == 1)
    assert calls["apply"] == [(str(got), "installer")]
    assert any(n.startswith("before_update_") for n in os.listdir(paths.backup_dir()))


def test_update_window_offline_and_branch_choice(ui, conn):
    from app.ui import update_ui
    root, calls, mp = ui

    def offline(b):
        raise updater.UpdateError(updater.NO_NET)
    mp.setattr(updater, "check", offline)
    mp.setattr(updater, "default_branch", lambda: BRANCH)
    d = update_ui.UpdateDialog(root, conn, lambda: None)
    assert pump(root, lambda: "인터넷" in d.state.cget("text"))
    assert str(d.go_btn.cget("state")) == "disabled"
    # choose another branch: saved, and checked again
    mp.setattr(updater, "branches", lambda: [BRANCH, "feature/a"])
    mp.setattr(update_ui, "choose_branch", lambda parent, names, cur: "feature/a")
    asked = []
    mp.setattr(updater, "check", lambda b: asked.append(b) or {
        "branch": b, "available": True, "state": "other", "commit": DIST, "src": "abcdef0",
        "date": "", "file": updater.SETUP_FILE, "blob": "x", "size": 10})
    d.pick_branch()
    assert pump(root, lambda: asked == ["feature/a"] and str(d.go_btn.cget("state")) == "normal")
    assert updater.saved_branch(conn) == "feature/a" and "feature/a" in d.branch_lbl.cget("text")
    d.destroy()


def test_auto_check_shows_new_version_in_top_bar(ui, conn):
    from app.ui import update_ui
    root, calls, mp = ui
    found = []
    mp.setattr(update_ui.AutoCheck, "DELAY_MS", 10)
    mp.setattr(updater, "default_branch", lambda: BRANCH)
    mp.setattr(updater, "check", lambda b: {"available": True, "state": "newer", "branch": b})
    update_ui.AutoCheck(root, conn, found.append)
    assert pump(root, lambda: found)
    # turned off: no check at all
    updater.set_auto(conn, False)
    a = update_ui.AutoCheck(root, conn, found.append)
    assert not a.started


# ---------------------------------------------------------- owner server first
WORKER = "https://owner.example.workers.dev"


def test_sources_owner_server_first(monkeypatch):
    from app import owner
    monkeypatch.setattr(owner, "WORKER_URL", "")
    assert updater.sources() == [(updater.API, updater.RAW)]
    monkeypatch.setattr(owner, "WORKER_URL", WORKER + "/")
    assert updater.sources() == [(WORKER + "/api/gh", WORKER + "/api/raw"), (updater.API, updater.RAW)]
    monkeypatch.setattr(owner, "WORKER_URL", "http://plain.example")      # never without https
    assert updater.sources() == [(updater.API, updater.RAW)]


def test_check_and_download_through_owner_server(monkeypatch, tmp_path):
    """Private repository: everything (also the exe) comes from the owner server."""
    from app import owner
    monkeypatch.setattr(owner, "WORKER_URL", WORKER)
    op = fake_github()
    res = updater.check(BRANCH, info={"sha": OURS}, file=updater.ONEFILE_FILE, opener=op)
    assert res["available"] and res["raw"] == WORKER + "/api/raw"
    path = updater.download(res, str(tmp_path), opener=op)
    assert open(path, "rb").read() == PROGRAM
    assert op.asked and all(u.startswith(WORKER) for u in op.asked)
    assert any(u.startswith(WORKER + "/api/raw/" + DIST + "/") for u in op.asked)


def test_falls_back_to_github_when_owner_server_down(monkeypatch, tmp_path):
    from app import owner
    monkeypatch.setattr(owner, "WORKER_URL", WORKER)
    inner = fake_github()

    def op(req, timeout=None):
        if req.full_url.startswith(WORKER):
            raise urllib.error.URLError("server down")
        return inner(req, timeout)
    res = updater.check(BRANCH, info={"sha": OURS}, file=updater.ONEFILE_FILE, opener=op)
    assert res["available"] and res["raw"] == updater.RAW
    assert updater.branches(opener=op)[0] == BRANCH


def test_owner_server_and_github_both_offline(monkeypatch):
    from app import owner
    monkeypatch.setattr(owner, "WORKER_URL", WORKER)
    with pytest.raises(updater.UpdateError) as e:
        updater.check(BRANCH, info={"sha": OURS}, opener=fake_github(fail="offline"))
    assert e.value.args[0] == updater.NO_NET


def test_private_repo_without_owner_server_key(monkeypatch):
    """Both answer 'not found' (private repository, server has no key yet): a plain message."""
    from app import owner
    monkeypatch.setattr(owner, "WORKER_URL", WORKER)

    def op(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
    with pytest.raises(updater.UpdateError) as e:
        updater.check(BRANCH, info={"sha": OURS}, opener=op)
    assert e.value.args[0] == updater.FAILED
