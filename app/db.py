"""SQLite connection, schema, PRAGMAs, transactions and backup."""
from __future__ import annotations

import contextlib
import datetime as _dt
import glob
import os
import sqlite3

from . import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    price       INTEGER NOT NULL CHECK(price >= 0),
    category    TEXT    NOT NULL DEFAULT '기타',
    is_set      INTEGER NOT NULL DEFAULT 0,
    is_quick    INTEGER NOT NULL DEFAULT 1,
    quick_order INTEGER NOT NULL DEFAULT 0,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS set_items (
    set_id      INTEGER NOT NULL REFERENCES products(id),
    product_id  INTEGER NOT NULL REFERENCES products(id),
    qty         INTEGER NOT NULL CHECK(qty > 0),
    PRIMARY KEY (set_id, product_id)
);

CREATE TABLE IF NOT EXISTS slips (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_no     TEXT    NOT NULL UNIQUE,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    pay_method  TEXT    NOT NULL DEFAULT '현금',
    total       INTEGER NOT NULL,
    memo        TEXT    DEFAULT '',
    canceled    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS slip_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_id      INTEGER NOT NULL REFERENCES slips(id),
    product_id   INTEGER REFERENCES products(id),
    product_name TEXT    NOT NULL,
    unit_price   INTEGER NOT NULL,
    qty          INTEGER NOT NULL CHECK(qty > 0),
    amount       INTEGER NOT NULL,
    is_set       INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS slip_item_parts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_item_id  INTEGER NOT NULL REFERENCES slip_items(id),
    product_id    INTEGER REFERENCES products(id),
    product_name  TEXT    NOT NULL,
    qty           INTEGER NOT NULL CHECK(qty > 0),
    alloc_amount  INTEGER NOT NULL
);

-- unit_price = price when the item was put in the cart, so recovery can tell
-- the user if a price changed since then (§14-2).
CREATE TABLE IF NOT EXISTS cart_draft (
    pos         INTEGER PRIMARY KEY,
    product_id  INTEGER NOT NULL,
    qty         INTEGER NOT NULL CHECK(qty > 0),
    unit_price  INTEGER NOT NULL DEFAULT 0,
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE INDEX IF NOT EXISTS idx_slips_created   ON slips(created_at);
CREATE INDEX IF NOT EXISTS idx_items_slip      ON slip_items(slip_id);
CREATE INDEX IF NOT EXISTS idx_parts_item      ON slip_item_parts(slip_item_id);
"""

EXPECTED_PRAGMAS = {
    "journal_mode": "wal",
    "synchronous": 1,  # NORMAL
    "foreign_keys": 1,
    "busy_timeout": 3000,
}


def connect(path: str | None = None, init: bool = True) -> sqlite3.Connection:
    """Open a connection with the required PRAGMAs.

    The connection is in autocommit mode (``isolation_level=None``); use
    :func:`transaction` for multi-statement all-or-nothing writes.
    Each thread must open its own connection.
    """
    path = path or paths.db_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=3.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=3000")
    if init:
        init_db(conn)
    return conn


def check_pragmas(conn: sqlite3.Connection) -> dict:
    """Return {pragma: actual} for every expected PRAGMA (for verification)."""
    out = {}
    for name in EXPECTED_PRAGMAS:
        out[name] = conn.execute(f"PRAGMA {name}").fetchone()[0]
    return out


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    # Older drafts (before the unit_price column) — add it if missing.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(cart_draft)")}
    if "unit_price" not in cols:
        conn.execute("ALTER TABLE cart_draft ADD COLUMN unit_price INTEGER NOT NULL DEFAULT 0")


@contextlib.contextmanager
def transaction(conn: sqlite3.Connection):
    """All-or-nothing block. Uses BEGIN IMMEDIATE so the write lock is taken up front."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


# ---------------------------------------------------------------- backup ---

def _stamp(now: _dt.datetime | None = None) -> str:
    return (now or _dt.datetime.now()).strftime("%Y%m%d_%H%M%S")


def backup_to(conn: sqlite3.Connection, dest_path: str) -> str:
    """Copy the whole database to ``dest_path`` with sqlite's backup API."""
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    tmp = dest_path + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    dest = sqlite3.connect(tmp)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    os.replace(tmp, dest_path)
    return dest_path


def make_backup(conn: sqlite3.Connection, prefix: str = "sales", keep: int | None = None,
                now: _dt.datetime | None = None) -> str:
    """Make ``data/backup/{prefix}_YYYYMMDD_HHMMSS.db``; keep only the newest ``keep``."""
    bdir = paths.backup_dir()
    dest = os.path.join(bdir, f"{prefix}_{_stamp(now)}.db")
    n = 1
    while os.path.exists(dest):  # two backups in the same second
        dest = os.path.join(bdir, f"{prefix}_{_stamp(now)}_{n}.db")
        n += 1
    backup_to(conn, dest)
    if keep:
        prune_backups(prefix, keep)
    return dest


def list_backups(prefix: str | None = None) -> list[str]:
    pattern = f"{prefix}_*.db" if prefix else "*.db"
    files = glob.glob(os.path.join(paths.backup_dir(), pattern))
    return sorted(files, key=os.path.basename, reverse=True)


def prune_backups(prefix: str, keep: int) -> None:
    for old in list_backups(prefix)[keep:]:
        try:
            os.remove(old)
        except OSError:
            pass


def restore_from(src_path: str, conn: sqlite3.Connection) -> None:
    """Overwrite the live database (``conn``) with the contents of ``src_path``."""
    src = sqlite3.connect(src_path)
    try:
        # make sure the source really is a database of this app
        names = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"products", "slips", "slip_items"} <= names:
            raise ValueError("not a sales database")
        src.backup(conn)
    finally:
        src.close()
    init_db(conn)
