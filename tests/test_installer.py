"""The installer script (installer.iss) is built on the Windows runner with
Inno Setup. Here: check it stays in step with the exe's version file."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name, enc="utf-8"):
    with open(os.path.join(ROOT, name), encoding=enc) as f:
        return f.read()


def test_installer_script_has_bom_publisher_and_same_version():
    with open(os.path.join(ROOT, "installer.iss"), "rb") as f:
        assert f.read(3) == b"\xef\xbb\xbf"          # Inno reads Korean text only with a UTF-8 BOM
    iss = _read("installer.iss", "utf-8-sig")
    ver = re.search(r'#define AppVer "(\d+\.\d+\.\d+)"', iss).group(1)
    vi = _read("version_info.txt")
    assert f"'FileVersion', '{ver}.0'" in vi and f"'ProductVersion', '{ver}.0'" in vi
    assert f"filevers=({ver.replace('.', ', ')}, 0)" in vi
    assert "AppPublisher=Jinix" in iss and "'CompanyName', 'Jinix'" in vi
    assert "PrivilegesRequired=lowest" in iss          # no administrator needed
    assert 'Source: "dist\\SalesSlip\\*"' in iss and "recursesubdirs" in iss    # folder build: fast start
    assert 'DestDir: "{app}\\data\\ads"' in iss and "Check: FirstAds" in iss   # basic ads, first install only
    assert "OutputBaseFilename=SalesSlip_Setup" in iss
