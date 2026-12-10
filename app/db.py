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
