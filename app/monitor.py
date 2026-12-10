import asyncio, os, time, logging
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


async def run_once(client, cfg):
    results = await asyncio.gather(*(check_site(client, s) for s in cfg["sites"]))
    for site, (up, code, latency, err) in zip(cfg["sites"], results):
        prev = await asyncio.to_thread(db.last_state, site["name"])
        await asyncio.to_thread(db.insert, site["name"], up, code, latency, err)
        if prev is not None and prev != up:
            msg = (f"🟢 {site['name']} is back UP ({latency:.0f} ms)" if up
                   else f"🔴 {site['name']} is DOWN — {err}")
            await send_alert(client, msg)


async def loop():
    cfg = load_config()
    timeout = httpx.Timeout(cfg["timeout_seconds"])
    headers = {"User-Agent": "uptime-monitor/1.0"}
    last_prune = 0
    async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
        while True:
            started = time.monotonic()
            try:
                await run_once(client, cfg)
                if time.time() - last_prune > 3600:
                    await asyncio.to_thread(db.prune, cfg["retention_days"])
                    last_prune = time.time()
            except Exception:
                log.exception("check cycle failed")
            await asyncio.sleep(max(1, cfg["interval_seconds"] - (time.monotonic() - started)))
