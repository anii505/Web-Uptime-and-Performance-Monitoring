import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
from app import db, monitor
import pytest

def test_db_roundtrip():
    db.init()
    db.insert("x", True, 200, 123.0, None)
    db.insert("x", False, None, None, "boom")
    s = db.summary("x")
    assert s["checks"] == 2 and s["uptime_pct"] == 50.0
    assert db.last_state("x") is False

def test_site_crud():
    db.init()
    assert db.add_site("a", "https://a.test") is True
    assert db.add_site("a", "https://other.test") is False   # duplicate name
    assert db.delete_site("a") is True and db.delete_site("a") is False

@pytest.mark.parametrize("bad", ["ftp://example.com", "http://127.0.0.1", "http://localhost:8000", "http://169.254.169.254"])
def test_validate_blocks_bad_urls(bad):
    with pytest.raises(ValueError):
        monitor.validate_url(bad)
