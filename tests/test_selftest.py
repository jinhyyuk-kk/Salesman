import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_selftest_exit_code_and_log(tmp_path):
    d = tmp_path / "st"
    r = subprocess.run([sys.executable, os.path.join(ROOT, "main.py"), "--selftest", "--data-dir", str(d)],
                       capture_output=True, text=True, timeout=180)
    log = (d / "selftest.log").read_text(encoding="utf-8")
    assert r.returncode == 0, log
    assert "SELFTEST PASSED" in log
