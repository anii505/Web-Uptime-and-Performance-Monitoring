import asyncio, contextlib, os, re
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from . import db, monitor

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN")        # if set, required to add/remove sites
MAX_SITES = int(os.getenv("MAX_SITES", "25"))


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    db.seed_sites(monitor.load_config()["sites"])
    task = asyncio.create_task(monitor.loop())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Uptime Monitor", lifespan=lifespan)
INDEX = (Path(__file__).parent / "index.html").read_text()
_bg: set = set()


def require_admin(token: str | None):
    if ADMIN_TOKEN and token != ADMIN_TOKEN:
        raise HTTPException(401, "Admin token required or incorrect")


class SiteIn(BaseModel):
    url: str
    name: str | None = None
    expected_status: int | None = None


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return INDEX


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"auth_required": bool(ADMIN_TOKEN), "max_sites": MAX_SITES}


@app.get("/api/status")
def status():
    return [{"name": s["name"], "url": s["url"], **db.summary(s["name"])} for s in db.list_sites()]


@app.post("/api/sites", status_code=201)
async def add_site(body: SiteIn, x_admin_token: str | None = Header(default=None)):
    require_admin(x_admin_token)
    if db.count_sites() >= MAX_SITES:
        raise HTTPException(400, f"Limit of {MAX_SITES} sites reached")
    try:
        url = await asyncio.to_thread(monitor.validate_url, body.url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    name = re.sub(r"\s+", " ", (body.name or urlparse(url).hostname or "")).strip()[:60]
    if not name:
        raise HTTPException(400, "Name is required")
    if not db.add_site(name, url, body.expected_status):
        raise HTTPException(409, "That site (name or URL) is already being monitored")
    site = {"name": name, "url": url, "expected_status": body.expected_status}
    t = asyncio.create_task(monitor.check_now(site))   # first result appears right away
    _bg.add(t); t.add_done_callback(_bg.discard)
    return site


@app.delete("/api/sites/{name}")
def remove_site(name: str, x_admin_token: str | None = Header(default=None)):
    require_admin(x_admin_token)
    if not db.delete_site(name):
        raise HTTPException(404, "unknown site")
    return {"deleted": name}


@app.get("/api/sites/{name}/history")
def site_history(name: str, hours: int = 24):
    if name not in {s["name"] for s in db.list_sites()}:
        raise HTTPException(404, "unknown site")
    return db.history(name, min(hours, 24 * 30))
