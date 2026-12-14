# Uptime & Performance Monitor

A lightweight website uptime and response-time monitor in Python (FastAPI + SQLite).
Checks your sites on an interval, stores history, shows a live dashboard, and can send alerts to Discord/Slack when a site goes down or recovers.

## Features
- **Add and remove sites right from the dashboard** (no redeploy or file edit needed)
- Async checks (httpx) with configurable interval, timeout, expected status
- Uptime %, current / average / max latency over 24h, latency sparkline
- Dashboard at `/`, JSON API at `/api/status` and `/api/sites/{id}/history`
- Down/recovery alerts via any JSON webhook (Discord, Slack)
- SQLite storage with automatic pruning, Docker + Render ready

## Quick start
```bash
git clone https://github.com/anii505/Web-Uptime-and-Performance-Monitoring.git
cd uptime-monitor
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Open http://localhost:8000
live Link https://dashboard.render.com/web/srv-dcfngpl6e07s73ddqlbg/envs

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
| `ADMIN_TOKEN` | Turns on **public mode** (see below). Unset = everyone is admin (local use) | unset |
| `MAX_PER_VISITOR` | Sites each visitor can add in public mode | `5` |
| `VISITOR_SITE_DAYS` | Days before visitor-added sites are auto-removed | `7` |
| `MAX_SITES` | Hard cap on total sites | `100` |
| `ALLOW_PRIVATE_HOSTS` | Set to `1` to allow localhost/private IPs (self-hosted LAN use) | unset (blocked) |

### Public mode (sharing the dashboard)
Set `ADMIN_TOKEN` (the included `render.yaml` does this for you) and anyone can use the dashboard **without the token**:
- Visitors add their own sites; each visitor sees only the shared sites plus their own (tied to a browser cookie), and can remove only their own.
- Visitor sites are limited per person and auto-removed after 7 days.
- Shared sites come from `sites.yaml`, or the admin adds/removes them with the token:
```bash
curl -X POST https://<your-app>/api/sites -H "X-Admin-Token: $TOKEN" \
  -H "Content-Type: application/json" -d '{"url":"https://example.com","name":"Example"}'
```
- Private/internal addresses are blocked to prevent SSRF. On free hosts with ephemeral disks, everything added in the UI resets on restart; keep important sites in `sites.yaml`.

### Alerts
Set `ALERT_WEBHOOK_URL` to get a message when a site goes down or recovers. Discord: Channel settings → Integrations → Webhooks → copy URL. For Slack use an Incoming Webhook URL.

## Run tests
```bash
pip install pytest && pytest
```

## Deploy (free options)

> Free tiers differ in one key way: **does the host keep the process running 24/7?** A monitor must stay awake, so read the notes.

### Option 1: Render (easiest)
1. Push this repo to GitHub.
2. Render → **New → Blueprint** (or *Web Service*) → connect the repo. `render.yaml` sets everything up on the free plan.
3. `ADMIN_TOKEN` is generated automatically (find it under *Environment*); visitors don't need it. Add `ALERT_WEBHOOK_URL` there too if you want alerts (optional).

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
