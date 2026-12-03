"""Crash / freeze protection tests (§14)."""
import os
import subprocess
import sys
import textwrap

from app import cart as c, db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_kill_mid_cart_then_restore(tmp_path):
    """Add items via cart.py in a subprocess, then os._exit(1) without cleanup."""
    dbfile = tmp_path / "sales.db"
    script = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {ROOT!r})
        from app import db, models as m, cart
        conn = db.connect({str(dbfile)!r})
        a = m.add_product(conn, "콜라", 1500, "음료")
        b = m.add_product(conn, "버거", 3000, "음식")
        s = m.create_set(conn, "버거세트", 4000, [(b, 1), (a, 1)])
        k = cart.Cart(conn)
        k.add(a); k.add(a); k.add(s); k.add(b); k.inc(2)
        os._exit(1)   # simulated crash: no close, no commit hooks, nothing
    """)
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 1, proc.stderr

    conn = db.connect(str(dbfile))
    try:
        assert c.has_draft(conn)
        rec = c.load_draft(conn)
        assert [(ln.name, ln.qty) for ln in rec.lines] == [("콜라", 2), ("버거세트", 1), ("버거", 2)]
        assert rec.total == 1500 * 2 + 4000 + 3000 * 2
        assert rec.skipped == [] and rec.price_changes == []
        cart = c.Cart(conn)
        c.restore(cart, rec)
        assert [(ln.name, ln.qty) for ln in cart.lines] == [("콜라", 2), ("버거세트", 1), ("버거", 2)]
        sid, no, total = cart.checkout("현금")
        assert total == 13000 and not c.has_draft(conn)
    finally:
        conn.close()
