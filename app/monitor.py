import asyncio, ipaddress, os, socket, time, logging
from urllib.parse import urlparse
from pathlib import Path
import httpx, yaml
from . import db

log = logging.getLogger("monitor")
CONFIG_PATH = Path(os.getenv("CONFIG_PATH", "sites.yaml"))
ALERT_WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL")  # Discord / Slack / any JSON webhook


def load_config():
    cfg = yaml.safe_load(CONFIG_PATH.read_text())
    cfg.setdefault("interval_seconds", 60)
    cfg.setdefault("timeout_seconds", 10)
    cfg.setdefault("retention_days", 7)
    cfg["sites"] = cfg.get("sites") or []
    return cfg


ALLOW_PRIVATE = os.getenv("ALLOW_PRIVATE_HOSTS") == "1"
VISITOR_SITE_DAYS = int(os.getenv("VISITOR_SITE_DAYS", "7"))


def validate_url(url: str) -> str:
    """Return a normalised URL or raise ValueError. Blocks private/internal hosts (SSRF)."""
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Enter a valid http(s) URL")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443)
    except socket.gaierror:
        raise ValueError("Could not resolve that hostname")
    if not ALLOW_PRIVATE:
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                raise ValueError("Private or internal addresses are not allowed")
    return url


async def check_site(client: httpx.AsyncClient, site: dict):
    start = time.perf_counter()
    try:
        r = await client.get(site["url"], follow_redirects=True)
        latency = (time.perf_counter() - start) * 1000
        expected = site.get("expected_status")
        up = (r.status_code == expected) if expected else (r.status_code < 400)
        err = None if up else f"HTTP {r.status_code}"
        return up, r.status_code, latency, err
    except Exception as e:  # timeouts, DNS, TLS, connection errors
        return False, None, None, f"{type(e).__name__}: {e}"[:200]


async def send_alert(client: httpx.AsyncClient, text: str):
    if not ALERT_WEBHOOK_URL:
        return
    try:
        await client.post(ALERT_WEBHOOK_URL, json={"content": text, "text": text})
    except Exception as e:
        log.warning("alert failed: %s", e)


async def run_once(client, sites):
    results = await asyncio.gather(*(check_site(client, s) for s in sites))
    for site, (up, code, latency, err) in zip(sites, results):
        prev = await asyncio.to_thread(db.last_state, site["id"])
        await asyncio.to_thread(db.insert, site["id"], up, code, latency, err)
        if prev is not None and prev != up:
            msg = (f"🟢 {site['name']} is back UP ({latency:.0f} ms)" if up
                   else f"🔴 {site['name']} is DOWN — {err}")
            await send_alert(client, msg)


async def check_now(site: dict):
    """Run a single immediate check (used right after a site is added)."""
    cfg = load_config()
    async with httpx.AsyncClient(timeout=cfg["timeout_seconds"], headers={"User-Agent": "uptime-monitor/1.0"}) as client:
        await run_once(client, [site])


async def loop():
    cfg = load_config()
    timeout = httpx.Timeout(cfg["timeout_seconds"])
    headers = {"User-Agent": "uptime-monitor/1.0"}
    last_prune = 0
    async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
        while True:
            started = time.monotonic()
            try:
                await run_once(client, await asyncio.to_thread(db.list_sites, None, True))
                if time.time() - last_prune > 3600:
                    await asyncio.to_thread(db.prune, cfg["retention_days"], VISITOR_SITE_DAYS)
                    last_prune = time.time()
            except Exception:
                log.exception("check cycle failed")
            await asyncio.sleep(max(1, cfg["interval_seconds"] - (time.monotonic() - started)))
