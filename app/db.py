import sqlite3, time, threading, os

DB_PATH = os.getenv("DB_PATH", "monitor.db")
_lock = threading.Lock()


def _conn():
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def _cols(c, table):
    return [r["name"] for r in c.execute(f"PRAGMA table_info({table})")]


def init():
    with _lock, _conn() as c:
        sc, cc = _cols(c, "sites"), _cols(c, "checks")
        if (sc and "owner" not in sc) or (cc and "site_id" not in cc):  # old schema: rebuild
            c.execute("DROP TABLE IF EXISTS sites")
            c.execute("DROP TABLE IF EXISTS checks")
        c.execute(
            """CREATE TABLE IF NOT EXISTS sites(
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, url TEXT NOT NULL,
                expected_status INTEGER, owner TEXT, created REAL NOT NULL)"""
        )  # owner NULL = global site (admin/seeded); otherwise a visitor id
        c.execute(
            """CREATE TABLE IF NOT EXISTS checks(
                id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER NOT NULL, ts REAL NOT NULL,
                up INTEGER NOT NULL, status_code INTEGER, latency_ms REAL, error TEXT)"""
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_site_ts ON checks(site_id, ts)")


def seed_sites(sites):
    """Seed global sites from sites.yaml only when the table is empty (first run)."""
    with _lock, _conn() as c:
        if c.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 0:
            for s in sites:
                c.execute(
                    "INSERT INTO sites(name,url,expected_status,owner,created) VALUES(?,?,?,NULL,?)",
                    (s["name"], s["url"], s.get("expected_status"), time.time()),
                )


def list_sites(vid=None, everything=False):
    """everything=True for the checker; otherwise global sites + this visitor's own."""
    with _lock, _conn() as c:
        if everything:
            rows = c.execute("SELECT * FROM sites ORDER BY created, id")
        else:
            rows = c.execute("SELECT * FROM sites WHERE owner IS NULL OR owner=? ORDER BY created, id", (vid,))
        return [dict(r) for r in rows]


def count_all():
    with _lock, _conn() as c:
        return c.execute("SELECT COUNT(*) FROM sites").fetchone()[0]


def count_owned(vid):
    with _lock, _conn() as c:
        return c.execute("SELECT COUNT(*) FROM sites WHERE owner=?", (vid,)).fetchone()[0]


def add_site(name, url, expected_status=None, owner=None):
    """Returns the new id, or None if this owner already has that name or URL."""
    with _lock, _conn() as c:
        if c.execute("SELECT 1 FROM sites WHERE owner IS ? AND (name=? OR url=?)", (owner, name, url)).fetchone():
            return None
        return c.execute(
            "INSERT INTO sites(name,url,expected_status,owner,created) VALUES(?,?,?,?,?)",
            (name, url, expected_status, owner, time.time()),
        ).lastrowid


def delete_site(site_id, owner=None, admin=False):
    with _lock, _conn() as c:
        if admin:
            n = c.execute("DELETE FROM sites WHERE id=?", (site_id,)).rowcount
        else:
            n = c.execute("DELETE FROM sites WHERE id=? AND owner=?", (site_id, owner)).rowcount
        if n:
            c.execute("DELETE FROM checks WHERE site_id=?", (site_id,))
        return n > 0


def insert(site_id, up, status_code, latency_ms, error):
    with _lock, _conn() as c:
        c.execute(
            "INSERT INTO checks(site_id, ts, up, status_code, latency_ms, error) VALUES(?,?,?,?,?,?)",
            (site_id, time.time(), int(up), status_code, latency_ms, error),
        )


def prune(days, visitor_days=7):
    now = time.time()
    with _lock, _conn() as c:
        c.execute("DELETE FROM checks WHERE ts < ?", (now - days * 86400,))
        c.execute("DELETE FROM sites WHERE owner IS NOT NULL AND created < ?", (now - visitor_days * 86400,))
        c.execute("DELETE FROM checks WHERE site_id NOT IN (SELECT id FROM sites)")


def last_state(site_id):
    with _lock, _conn() as c:
        r = c.execute("SELECT up FROM checks WHERE site_id=? ORDER BY ts DESC LIMIT 1", (site_id,)).fetchone()
        return None if r is None else bool(r["up"])


def summary(site_id, hours=24):
    since = time.time() - hours * 3600
    with _lock, _conn() as c:
        s = c.execute(
            """SELECT COUNT(*) n, SUM(up) ups,
                      AVG(CASE WHEN up=1 THEN latency_ms END) avg_ms,
                      MAX(CASE WHEN up=1 THEN latency_ms END) max_ms
               FROM checks WHERE site_id=? AND ts>=?""",
            (site_id, since),
        ).fetchone()
        last = c.execute("SELECT * FROM checks WHERE site_id=? ORDER BY ts DESC LIMIT 1", (site_id,)).fetchone()
        spark = c.execute(
            "SELECT latency_ms, up FROM checks WHERE site_id=? ORDER BY ts DESC LIMIT 60", (site_id,)
        ).fetchall()
    n = s["n"] or 0
    return {
        "checks": n,
        "uptime_pct": round(100 * (s["ups"] or 0) / n, 2) if n else None,
        "avg_latency_ms": round(s["avg_ms"], 1) if s["avg_ms"] is not None else None,
        "max_latency_ms": round(s["max_ms"], 1) if s["max_ms"] is not None else None,
        "last": dict(last) if last else None,
        "spark": [dict(x) for x in reversed(spark)],
    }


def history(site_id, hours=24, limit=2000):
    since = time.time() - hours * 3600
    with _lock, _conn() as c:
        rows = c.execute(
            "SELECT ts, up, status_code, latency_ms, error FROM checks "
            "WHERE site_id=? AND ts>=? ORDER BY ts DESC LIMIT ?",
            (site_id, since, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]
