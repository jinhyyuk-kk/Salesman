import os

from PIL import Image

from app import paths

ASSETS = os.path.join(paths.PROJECT_ROOT, "assets")


def test_logo_files_exist_with_sizes():
    for name, size in (("logo.png", 512), ("logo_small.png", 64)):
        im = Image.open(os.path.join(ASSETS, name))
        assert im.mode == "RGBA"
        assert im.size == (size, size)
        # transparent corner, opaque centre
        assert im.getpixel((0, 0))[3] == 0
        assert im.getpixel((size // 2, size // 2))[3] == 255


def test_icon_contains_all_sizes():
    ico = Image.open(os.path.join(ASSETS, "icon.ico"))
    sizes = ico.info["sizes"]
    for n in (16, 24, 32, 48, 64, 128, 256):
        assert (n, n) in sizes


def test_icon_16_is_not_a_blob():
    """At 16 px there must still be clearly different colours (tile, receipt, coin)."""
    ico = Image.open(os.path.join(ASSETS, "icon.ico"))
    ico.size = (16, 16)
    im = ico.convert("RGBA")
    px_access = im.load()
    pixels = [px_access[x, y] for y in range(16) for x in range(16)]
    colours = {px[:3] for px in pixels if px[3] > 200}
    white = sum(1 for c in colours if min(c) > 220)
    amber = sum(1 for c in colours if c[0] > 220 and 140 < c[1] < 200 and c[2] < 80)
    assert white >= 1 and amber >= 1


def test_make_logo_reproducible(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "make_logo", os.path.join(paths.PROJECT_ROOT, "tools", "make_logo.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(str(tmp_path))
    assert {"logo.png", "logo_small.png", "icon.ico"} <= set(os.listdir(tmp_path))


def test_mascot_files():
    """전표콩 (the app's own mascot): drawn by tools/make_mascot.py, read by Tk as PNG."""
    from PIL import Image
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for name, size in (("mascot.png", 256), ("mascot_cheer.png", 256), ("mascot_small.png", 96)):
        im = Image.open(os.path.join(root, "assets", name))
        assert im.mode == "RGBA" and im.size == (size, size)
        assert im.getpixel((0, 0))[3] == 0          # see-through background


def test_cute_font_is_bundled_with_its_licence():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    font = os.path.join(root, "assets", "fonts", "Jua-Regular.ttf")
    lic = os.path.join(root, "assets", "fonts", "OFL_Jua.txt")
    assert os.path.getsize(font) > 100_000
    assert "SIL Open Font License" in open(lic, encoding="utf-8").read()
