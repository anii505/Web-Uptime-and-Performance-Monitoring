import asyncio, contextlib, hmac, os, re, uuid
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from . import db, monitor

# Public mode = ADMIN_TOKEN is set. Visitors add private sites (tied to a cookie);
# only the admin token can add/remove global sites. Without ADMIN_TOKEN everyone is admin.
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN")
MAX_SITES = int(os.getenv("MAX_SITES", "100"))
MAX_PER_VISITOR = int(os.getenv("MAX_PER_VISITOR", "5"))
VID_RE = re.compile(r"^[0-9a-f]{32}$")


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


def vid_of(request: Request):
    v = request.cookies.get("vid")
    return v if v and VID_RE.match(v) else None


def set_vid(response, vid):
    response.set_cookie("vid", vid, max_age=365 * 86400, httponly=True, samesite="lax")


def is_admin(token):
    return (not ADMIN_TOKEN) or (token is not None and hmac.compare_digest(token, ADMIN_TOKEN))


class SiteIn(BaseModel):
    url: str
    name: str | None = None
    expected_status: int | None = None


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    resp = HTMLResponse(INDEX)
    if not vid_of(request):
        set_vid(resp, uuid.uuid4().hex)
    return resp


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"public_mode": bool(ADMIN_TOKEN), "max_per_visitor": MAX_PER_VISITOR,
            "visitor_days": monitor.VISITOR_SITE_DAYS}


@app.get("/api/status")
def status(request: Request):
    vid = vid_of(request)
    out = []
    for s in db.list_sites(vid):
        mine = vid is not None and s["owner"] == vid
        out.append({"id": s["id"], "name": s["name"], "url": s["url"], "mine": mine,
                    "can_delete": mine or not ADMIN_TOKEN, **db.summary(s["id"])})
    return out


@app.post("/api/sites", status_code=201)
async def add_site(body: SiteIn, request: Request, response: Response,
                   x_admin_token: str | None = Header(default=None)):
    admin = is_admin(x_admin_token)
    vid = vid_of(request) or uuid.uuid4().hex
    if not admin and db.count_owned(vid) >= MAX_PER_VISITOR:
        raise HTTPException(400, f"You can monitor up to {MAX_PER_VISITOR} sites of your own")
    if db.count_all() >= MAX_SITES:
        raise HTTPException(400, "This monitor is full right now, try again later")
    try:
        url = await asyncio.to_thread(monitor.validate_url, body.url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    name = re.sub(r"\s+", " ", (body.name or urlparse(url).hostname or "")).strip()[:60]
    if not name:
        raise HTTPException(400, "Name is required")
    site_id = db.add_site(name, url, body.expected_status, None if admin else vid)
    if site_id is None:
        raise HTTPException(409, "You are already monitoring that site (name or URL)")
    site = {"id": site_id, "name": name, "url": url, "expected_status": body.expected_status}
    t = asyncio.create_task(monitor.check_now(site))   # first result appears right away
    _bg.add(t); t.add_done_callback(_bg.discard)
    if not vid_of(request):
        set_vid(response, vid)
    return site


@app.delete("/api/sites/{site_id}")
def remove_site(site_id: int, request: Request, x_admin_token: str | None = Header(default=None)):
    if not db.delete_site(site_id, owner=vid_of(request), admin=is_admin(x_admin_token)):
        raise HTTPException(404, "Site not found or not yours to remove")
    return {"deleted": site_id}


@app.get("/api/sites/{site_id}/history")
def site_history(site_id: int, request: Request, hours: int = 24):
    if site_id not in {s["id"] for s in db.list_sites(vid_of(request))}:
        raise HTTPException(404, "unknown site")
    return db.history(site_id, min(hours, 24 * 30))
