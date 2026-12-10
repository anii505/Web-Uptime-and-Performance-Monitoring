import asyncio, contextlib
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from . import db, monitor


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    task = asyncio.create_task(monitor.loop())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Uptime Monitor", lifespan=lifespan)
INDEX = (Path(__file__).parent / "index.html").read_text()


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return INDEX


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/status")
def status():
    cfg = monitor.load_config()
    return [{"name": s["name"], "url": s["url"], **db.summary(s["name"])} for s in cfg["sites"]]


@app.get("/api/sites/{name}/history")
def site_history(name: str, hours: int = 24):
    if name not in {s["name"] for s in monitor.load_config()["sites"]}:
        raise HTTPException(404, "unknown site")
    return db.history(name, min(hours, 24 * 30))
