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

-- One row per (set, slot, product). A slot is one "칸" of the set. A slot with
-- one row is a fixed component; a slot with several rows is a choice — the
-- customer picks ONE of them when the set is sold (e.g. 콜라 / 사이다).
-- qty is the same for every row of a slot.
CREATE TABLE IF NOT EXISTS set_items (
    set_id      INTEGER NOT NULL REFERENCES products(id),
    slot        INTEGER NOT NULL DEFAULT 0,
    product_id  INTEGER NOT NULL REFERENCES products(id),
    qty         INTEGER NOT NULL CHECK(qty > 0),
    PRIMARY KEY (set_id, slot, product_id)
);

-- Categories (분류) the user can add / rename / reorder.
CREATE TABLE IF NOT EXISTS categories (
    name        TEXT    PRIMARY KEY,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS slips (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_no     TEXT    NOT NULL UNIQUE,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    pay_method  TEXT    NOT NULL DEFAULT '현금',
    total       INTEGER NOT NULL,
    memo        TEXT    DEFAULT '',
    canceled    INTEGER NOT NULL DEFAULT 0,
    discount      INTEGER NOT NULL DEFAULT 0,  -- won taken off; total is already after it
    refund_amount INTEGER NOT NULL DEFAULT 0,  -- won given back so far (refunds table)
    refunded      INTEGER NOT NULL DEFAULT 0   -- 1 = everything given back
);

CREATE TABLE IF NOT EXISTS slip_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_id      INTEGER NOT NULL REFERENCES slips(id),
    product_id   INTEGER REFERENCES products(id),
    product_name TEXT    NOT NULL,
    unit_price   INTEGER NOT NULL,
    qty          INTEGER NOT NULL CHECK(qty > 0),
    amount       INTEGER NOT NULL,              -- after the slip's discount share
    is_set       INTEGER NOT NULL DEFAULT 0,
    refund_qty    INTEGER NOT NULL DEFAULT 0,
    refund_amount INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS slip_item_parts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_item_id  INTEGER NOT NULL REFERENCES slip_items(id),
    product_id    INTEGER REFERENCES products(id),
    product_name  TEXT    NOT NULL,
    qty           INTEGER NOT NULL CHECK(qty > 0),
    alloc_amount  INTEGER NOT NULL,
    refund_qty    INTEGER NOT NULL DEFAULT 0,
    refund_amount INTEGER NOT NULL DEFAULT 0
);

-- money given back to a customer (one row per refund; a slip can have several)
CREATE TABLE IF NOT EXISTS refunds (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slip_id     INTEGER NOT NULL REFERENCES slips(id),
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    amount      INTEGER NOT NULL CHECK(amount >= 0),
    memo        TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS refund_items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    refund_id     INTEGER NOT NULL REFERENCES refunds(id),
    slip_item_id  INTEGER NOT NULL REFERENCES slip_items(id),
    product_name  TEXT    NOT NULL,
    qty           INTEGER NOT NULL CHECK(qty > 0),
    amount        INTEGER NOT NULL
);

-- unit_price = price when the item was put in the cart, so recovery can tell
-- the user if a price changed since then (§14-2).
CREATE TABLE IF NOT EXISTS cart_draft (
    pos         INTEGER PRIMARY KEY,
    product_id  INTEGER NOT NULL,
    qty         INTEGER NOT NULL CHECK(qty > 0),
    unit_price  INTEGER NOT NULL DEFAULT 0,
    choices     TEXT    NOT NULL DEFAULT '',   -- set: chosen product id per slot, "3,7"
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Tables (자리) 1..8 for the table-number mode. slip_no NULL = free,
-- '' = marked busy by hand, otherwise the slip that took the table.
CREATE TABLE IF NOT EXISTS dining_tables (
    no       INTEGER PRIMARY KEY,
    slip_no  TEXT,
    since    TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- Admin laptop: sales that came from a 2nd checkout laptop (계산 기기), by the
-- id that laptop gave the sale, so a sale sent twice is saved only once.
CREATE TABLE IF NOT EXISTS remote_sales (
    uid      TEXT PRIMARY KEY,
    slip_no  TEXT NOT NULL,
    result   TEXT NOT NULL
);

-- 2nd checkout laptop: finished sales waiting for the admin laptop's answer.
-- Written in the same transaction that empties the cart, so a sale is never lost.
CREATE TABLE IF NOT EXISTS outbox (
    uid         TEXT PRIMARY KEY,
    payload     TEXT NOT NULL,
    total       INTEGER NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    result      TEXT NOT NULL DEFAULT ''
);

-- 카운팅 스타 밤하늘에 펄 (plugin "counting"): the POS sells 입장권. Every
-- ticket sold gets a number (per day) and a name; every 입장 / 재입장 / 나감
-- is a row in ticket_visits. Saved in the same transaction as the sale.
-- A ticket of a canceled slip is no longer valid.
CREATE TABLE IF NOT EXISTS tickets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    day           TEXT    NOT NULL,                 -- YYYY-MM-DD
    seq           INTEGER NOT NULL,                 -- 1, 2, 3 … (shown as 001번)
    name          TEXT    NOT NULL DEFAULT '',
    slip_id       INTEGER REFERENCES slips(id),
    product_name  TEXT    NOT NULL DEFAULT '',
    price         INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL,
    UNIQUE (day, seq)
);

CREATE TABLE IF NOT EXISTS ticket_visits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id   INTEGER NOT NULL REFERENCES tickets(id),
    kind        TEXT    NOT NULL CHECK(kind IN ('in', 'out')),
    at          TEXT    NOT NULL                    -- YYYY-MM-DD HH:MM:SS
);

CREATE INDEX IF NOT EXISTS idx_ticket_visits   ON ticket_visits(ticket_id);
CREATE INDEX IF NOT EXISTS idx_tickets_slip    ON tickets(slip_id);
CREATE INDEX IF NOT EXISTS idx_slips_created   ON slips(created_at);
CREATE INDEX IF NOT EXISTS idx_items_slip      ON slip_items(slip_id);
CREATE INDEX IF NOT EXISTS idx_parts_item      ON slip_item_parts(slip_item_id);
CREATE INDEX IF NOT EXISTS idx_refunds_slip    ON refunds(slip_id);
CREATE INDEX IF NOT EXISTS idx_refund_items    ON refund_items(refund_id);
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


DEFAULT_CATEGORIES = ("음료", "과자", "음식", "세트", "기타")


def _columns(conn, table: str) -> set:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _migrate_set_items(conn) -> None:
    """Old files had set_items(set_id, product_id, qty) — one fixed product per
    row. Copy them into the new table, each row becoming its own slot."""
    if "slot" in _columns(conn, "set_items"):
        return
    with transaction(conn):
        conn.execute("ALTER TABLE set_items RENAME TO set_items_old")
        conn.execute("""CREATE TABLE set_items (
            set_id      INTEGER NOT NULL REFERENCES products(id),
            slot        INTEGER NOT NULL DEFAULT 0,
            product_id  INTEGER NOT NULL REFERENCES products(id),
            qty         INTEGER NOT NULL CHECK(qty > 0),
            PRIMARY KEY (set_id, slot, product_id))""")
        slot_of: dict[int, int] = {}
        for r in conn.execute("SELECT set_id, product_id, qty FROM set_items_old ORDER BY rowid").fetchall():
            n = slot_of.get(r[0], 0)
            slot_of[r[0]] = n + 1
            conn.execute("INSERT INTO set_items(set_id, slot, product_id, qty) VALUES (?,?,?,?)",
                         (r[0], n, r[1], r[2]))
        conn.execute("DROP TABLE set_items_old")


def init_db(conn: sqlite3.Connection) -> None:
    # An old file may have set_items without "slot"; migrate it before the
    # schema script (which only creates missing tables).
    has_old = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='set_items'").fetchone()
    if has_old:
        _migrate_set_items(conn)
    conn.executescript(SCHEMA)
    cols = _columns(conn, "cart_draft")
    if "unit_price" not in cols:
        conn.execute("ALTER TABLE cart_draft ADD COLUMN unit_price INTEGER NOT NULL DEFAULT 0")
    if "choices" not in cols:
        conn.execute("ALTER TABLE cart_draft ADD COLUMN choices TEXT NOT NULL DEFAULT ''")
    # discount / refund columns for files made by older versions
    for table, names in (("slips", ("discount", "refund_amount", "refunded")),
                         ("slip_items", ("refund_qty", "refund_amount")),
                         ("slip_item_parts", ("refund_qty", "refund_amount"))):
        have = _columns(conn, table)
        for name in names:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0")
    if "table_no" not in _columns(conn, "slips"):     # table-number mode (NULL = none)
        conn.execute("ALTER TABLE slips ADD COLUMN table_no INTEGER")
    # categories: defaults on a new file, plus every category products already use
    if conn.execute("SELECT 1 FROM categories LIMIT 1").fetchone() is None:
        with transaction(conn):
            names = list(DEFAULT_CATEGORIES)
            for r in conn.execute("SELECT DISTINCT category FROM products ORDER BY id").fetchall():
                if r[0] not in names:
                    names.insert(len(names) - 1, r[0])   # keep 기타 last
            conn.executemany("INSERT OR IGNORE INTO categories(name, sort_order) VALUES (?,?)",
                             [(n, i) for i, n in enumerate(names, start=1)])


@contextlib.contextmanager
def transaction(conn: sqlite3.Connection):
    """All-or-nothing block. Uses BEGIN IMMEDIATE so the write lock is taken up front.
    Inside an already open transaction it joins it (the outer block commits or
    rolls back everything)."""
    if conn.in_transaction:
        yield conn
        return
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
