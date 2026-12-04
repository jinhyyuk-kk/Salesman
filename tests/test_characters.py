"""The user's own character pictures in data/characters replace 전표콩."""
import os

from PIL import Image

from conftest import new_tk_root  # noqa: E402

from app import characters


def _pic(path, color, size=(300, 200)):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    from PIL import ImageDraw
    ImageDraw.Draw(im).ellipse((20, 20, size[0] - 20, size[1] - 20), fill=color)
    im.save(path)
    return path


def test_no_pictures_means_builtin(data_dir):
    assert characters.pictures() == []
    assert characters.find("hello") is None and characters.find("cheer") is None
    assert "전표콩" in characters.summary()


def test_set_find_and_reset(data_dir, tmp_path):
    a = _pic(str(tmp_path / "my drawing.png"), (90, 160, 230, 255))
    b = _pic(str(tmp_path / "party.jpg".replace(".jpg", ".png")), (250, 120, 160, 255))
    characters.set_picture("hello", a)
    assert os.path.basename(characters.find("hello")) == "인사.png"
    assert characters.find("cheer") == characters.find("hello")       # only one: used for both
    characters.set_picture("cheer", b)
    assert os.path.basename(characters.find("cheer")) == "축하.png"
    characters.set_picture("hello", b)                                # replaces the old 인사 picture
    assert len(characters.pictures()) == 2
    assert characters.reset() == 2 and characters.pictures() == []


def test_any_file_name_dropped_in_the_folder_is_used(data_dir, tmp_path):
    _pic(os.path.join(characters.folder(), "내캐릭터.png"), (10, 200, 10, 255))
    assert os.path.basename(characters.find("hello")) == "내캐릭터.png"
    assert os.path.basename(characters.find("cheer")) == "내캐릭터.png"
    _pic(os.path.join(characters.folder(), "cheer_dance.png"), (200, 10, 10, 255))
    assert os.path.basename(characters.find("cheer")) == "cheer_dance.png"
    assert os.path.basename(characters.find("hello")) == "내캐릭터.png"


def test_screen_shows_the_users_picture_in_the_same_size(data_dir, tmp_path):
    from app.ui import retro
    _pic(os.path.join(characters.folder(), "인사.png"), (90, 160, 230, 255), size=(400, 200))
    root = new_tk_root()
    try:
        retro.init(root)
        img = retro.image("mascot.png")
        assert img.width() == 256 and img.height() == 256              # fitted into the same square
        assert tuple(img.get(128, 128))[:3] == (90, 160, 230)          # the user's picture
        assert retro.image("mascot_small.png").width() == 96
        assert retro.image("mascot.png", 2).width() == 128
        # cheer has no own picture -> the same picture
        assert retro.image("mascot_cheer.png").width() == 256
    finally:
        root.destroy()


def test_broken_picture_falls_back_to_builtin(data_dir):
    from app.ui import retro
    with open(os.path.join(characters.folder(), "인사.png"), "wb") as f:
        f.write(b"not a picture")
    root = new_tk_root()
    try:
        retro.init(root, skin="cute")
        img = retro.image("mascot.png")
        assert img is not None and img.width() == 256                    # 전표콩, no crash
    finally:
        root.destroy()
