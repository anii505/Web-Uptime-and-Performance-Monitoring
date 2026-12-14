import sqlite3, time, threading, os

DB_PATH = os.getenv("DB_PATH", "monitor.db")
_lock = threading.Lock()


def _conn():
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _lock, _conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS checks(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                site TEXT NOT NULL, ts REAL NOT NULL, up INTEGER NOT NULL,
                status_code INTEGER, latency_ms REAL, error TEXT)"""
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_site_ts ON checks(site, ts)")
        c.execute(
            """CREATE TABLE IF NOT EXISTS sites(
                name TEXT PRIMARY KEY, url TEXT NOT NULL, expected_status INTEGER,
                created REAL NOT NULL)"""
        )


def seed_sites(sites):
    """Seed from sites.yaml only when the table is empty (first run)."""
    with _lock, _conn() as c:
        if c.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 0:
            for s in sites:
                c.execute(
                    "INSERT OR IGNORE INTO sites VALUES(?,?,?,?)",
                    (s["name"], s["url"], s.get("expected_status"), time.time()),
                )


def list_sites():
    with _lock, _conn() as c:
        return [dict(r) for r in c.execute("SELECT name, url, expected_status FROM sites ORDER BY created")]


def count_sites():
    with _lock, _conn() as c:
        return c.execute("SELECT COUNT(*) FROM sites").fetchone()[0]


def add_site(name, url, expected_status=None):
    """Returns False if the name or URL already exists."""
    with _lock, _conn() as c:
        if c.execute("SELECT 1 FROM sites WHERE name=? OR url=?", (name, url)).fetchone():
            return False
        c.execute("INSERT INTO sites VALUES(?,?,?,?)", (name, url, expected_status, time.time()))
        return True


def delete_site(name):
    with _lock, _conn() as c:
        n = c.execute("DELETE FROM sites WHERE name=?", (name,)).rowcount
        c.execute("DELETE FROM checks WHERE site=?", (name,))
        return n > 0


def insert(site, up, status_code, latency_ms, error):
    with _lock, _conn() as c:
        c.execute(
            "INSERT INTO checks(site, ts, up, status_code, latency_ms, error) VALUES(?,?,?,?,?,?)",
            (site, time.time(), int(up), status_code, latency_ms, error),
        )


def prune(days):
    with _lock, _conn() as c:
        c.execute("DELETE FROM checks WHERE ts < ?", (time.time() - days * 86400,))


def last_state(site):
    with _lock, _conn() as c:
        r = c.execute(
            "SELECT up FROM checks WHERE site=? ORDER BY ts DESC LIMIT 1", (site,)
        ).fetchone()
        return None if r is None else bool(r["up"])


def summary(site, hours=24):
    since = time.time() - hours * 3600
    with _lock, _conn() as c:
        s = c.execute(
            """SELECT COUNT(*) n, SUM(up) ups,
                      AVG(CASE WHEN up=1 THEN latency_ms END) avg_ms,
                      MAX(CASE WHEN up=1 THEN latency_ms END) max_ms
               FROM checks WHERE site=? AND ts>=?""",
            (site, since),
        ).fetchone()
        last = c.execute(
            "SELECT * FROM checks WHERE site=? ORDER BY ts DESC LIMIT 1", (site,)
        ).fetchone()
        spark = c.execute(
            "SELECT latency_ms, up FROM checks WHERE site=? ORDER BY ts DESC LIMIT 60",
            (site,),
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


def history(site, hours=24, limit=2000):
    since = time.time() - hours * 3600
    with _lock, _conn() as c:
        rows = c.execute(
            "SELECT ts, up, status_code, latency_ms, error FROM checks "
            "WHERE site=? AND ts>=? ORDER BY ts DESC LIMIT ?",
            (site, since, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]
