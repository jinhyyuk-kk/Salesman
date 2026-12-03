import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import db, paths  # noqa: E402


@pytest.fixture
def data_dir(tmp_path):
    paths.set_data_dir(str(tmp_path / "data"))
    yield tmp_path / "data"
    paths.set_data_dir(None)


@pytest.fixture
def conn(data_dir):
    c = db.connect(paths.db_path())
    yield c
    c.close()


@pytest.fixture
def shop(conn):
    """A small shop: 4 normal products + 1 set."""
    from app import models as m
    ids = {
        "콜라": m.add_product(conn, "콜라", 1500, "음료"),
        "사이다": m.add_product(conn, "사이다", 1500, "음료"),
        "버거": m.add_product(conn, "버거", 3000, "음식"),
        "감자칩": m.add_product(conn, "감자칩", 1000, "과자"),
    }
    ids["버거세트"] = m.create_set(conn, "버거세트", 4000, [(ids["버거"], 1), (ids["콜라"], 1)])
    return ids
