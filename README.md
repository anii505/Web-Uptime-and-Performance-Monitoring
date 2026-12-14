# Uptime & Performance Monitor

A lightweight website uptime and response-time monitor in Python (FastAPI + SQLite).
Checks your sites on an interval, stores history, shows a live dashboard, and can send alerts to Discord/Slack when a site goes down or recovers.

## Features
- **Add and remove sites right from the dashboard** (no redeploy or file edit needed)
- Async checks (httpx) with configurable interval, timeout, expected status
- Uptime %, current / average / max latency over 24h, latency sparkline
- Dashboard at `/`, JSON API at `/api/status` and `/api/sites/{name}/history`
- Down/recovery alerts via any JSON webhook (Discord, Slack)
- SQLite storage with automatic pruning, Docker + Render ready

## Quick start
```bash
git clone https://github.com/<you>/uptime-monitor.git
cd uptime-monitor
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Open http://localhost:8000

## Configure
Use the **Add site** form on the dashboard, or edit `sites.yaml` (used to seed the list on first run only; after that, sites live in the database):
```yaml
interval_seconds: 60
timeout_seconds: 10
retention_days: 7
sites:
  - name: My Site
    url: https://example.com
    expected_status: 200   # optional
```

Environment variables:

| Variable | Purpose | Default |
|---|---|---|
| `ALERT_WEBHOOK_URL` | Discord/Slack webhook for alerts | unset (no alerts) |
| `DB_PATH` | SQLite file path | `monitor.db` |
| `CONFIG_PATH` | Config file path | `sites.yaml` |
| `ADMIN_TOKEN` | If set, adding/removing sites requires this token (the dashboard asks for it) | unset (open) |
| `MAX_SITES` | Max number of monitored sites | `25` |
| `ALLOW_PRIVATE_HOSTS` | Set to `1` to allow localhost/private IPs (self-hosted LAN use) | unset (blocked) |

**Security:** if your dashboard is public, **set `ADMIN_TOKEN`**, otherwise anyone can add or remove sites. Private/internal addresses are blocked by default to prevent SSRF. On free hosts with ephemeral disks, sites added in the UI reset on restart; re-add them or put them in `sites.yaml`.

Discord: Channel settings → Integrations → Webhooks → copy URL. For Slack use an Incoming Webhook URL.

## Run tests
```bash
pip install pytest && pytest
```

## Deploy (free options)

> Free tiers differ in one key way: **does the host keep the process running 24/7?** A monitor must stay awake, so read the notes.

### Option 1: Render (easiest)
1. Push this repo to GitHub.
2. Render → **New → Blueprint** (or *Web Service*) → connect the repo. `render.yaml` sets everything up on the free plan.
3. Add `ALERT_WEBHOOK_URL` in *Environment* (optional).

Caveats: free services **sleep after ~15 min without traffic**, and the disk is **ephemeral** (history resets on restart/redeploy). Fix sleeping by pinging `https://<your-app>.onrender.com/health` every 5-10 min with a free pinger such as [cron-job.org](https://cron-job.org) or UptimeRobot.

### Option 2: Hugging Face Spaces (Docker)
1. Create a new Space → SDK **Docker** (free CPU).
2. Upload the repo; add `app_port: 8000` to the Space README front matter (YAML block at the top of its `README.md`).
3. Note: Spaces may sleep after inactivity too, and storage is ephemeral.

### Option 3: Oracle Cloud "Always Free" VM (best for true 24/7)
Free ARM/AMD VM, persistent disk, no sleeping (requires a card for signup verification).
```bash
sudo apt update && sudo apt install -y docker.io git
git clone https://github.com/<you>/uptime-monitor.git && cd uptime-monitor
sudo docker build -t uptime-monitor .
sudo docker run -d --restart unless-stopped -p 80:8000 \
  -v $(pwd)/data:/data -e DB_PATH=/data/monitor.db \
  -e ALERT_WEBHOOK_URL="https://discord.com/api/webhooks/..." uptime-monitor
```
Open port 80 in the VM's security list / firewall.

### Option 4: Run locally / on a Raspberry Pi
`uvicorn app.main:app --host 0.0.0.0 --port 8000` (use `systemd` or Docker with `--restart unless-stopped`).

## Project structure
```
app/main.py      FastAPI app + API routes
app/monitor.py   Async check loop + alerts
app/db.py        SQLite storage
app/index.html   Dashboard
sites.yaml       Sites to monitor
Dockerfile, render.yaml
tests/
```

## License
MIT
