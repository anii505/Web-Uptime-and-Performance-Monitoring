import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
from app import db

def test_db_roundtrip():
    db.init()
    db.insert("x", True, 200, 123.0, None)
    db.insert("x", False, None, None, "boom")
    s = db.summary("x")
    assert s["checks"] == 2 and s["uptime_pct"] == 50.0
    assert db.last_state("x") is False
