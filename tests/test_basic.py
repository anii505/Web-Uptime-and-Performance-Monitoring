import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
from app import db, monitor
import pytest

def test_db_roundtrip():
    db.init()
    sid = db.add_site("x", "https://x.test")
    db.insert(sid, True, 200, 123.0, None)
    db.insert(sid, False, None, None, "boom")
    s = db.summary(sid)
    assert s["checks"] == 2 and s["uptime_pct"] == 50.0
    assert db.last_state(sid) is False

def test_ownership_and_isolation():
    db.init()
    a = db.add_site("same", "https://s.test", owner="A")
    b = db.add_site("same", "https://s.test", owner="B")      # same site, different visitor: allowed
    assert a and b and a != b
    assert db.add_site("same", "https://s.test", owner="A") is None   # duplicate for same owner
    assert {s["id"] for s in db.list_sites("A")} >= {a} and b not in {s["id"] for s in db.list_sites("A")}
    assert db.delete_site(a, owner="B") is False               # can't delete others' site
    assert db.delete_site(a, owner="A") is True

@pytest.mark.parametrize("bad", ["ftp://example.com", "http://127.0.0.1", "http://localhost:8000", "http://169.254.169.254"])
def test_validate_blocks_bad_urls(bad):
    with pytest.raises(ValueError):
        monitor.validate_url(bad)
