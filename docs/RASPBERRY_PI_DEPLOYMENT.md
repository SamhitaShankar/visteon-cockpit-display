# Raspberry Pi Deployment Guide

## Target Architecture

- **Host:** Raspberry Pi 4 (Raspberry Pi OS, Chromium kiosk mode)
- **Serving Model:** FastAPI (`uvicorn`) serves both the pre-built static React SPA (`dist/`) and `/ws/cockpit` + `/api/*` on port `8000` (same-origin, no Node.js required on the Pi).
- **Default Mode:** `VISTEON_SOURCE_MODE=live`

## Prepared Deployment Files

- `backend/requirements.txt` — Production Python dependencies (`fastapi`, `uvicorn[standard]`, `pydantic`).
- `backend/requirements-dev.txt` — Development/test dependencies (`httpx`, `pytest`, `pytest-asyncio`).
- `deploy/env.pi.example` — Pi environment template.
- `deploy/visteon-cockpit.service` — Example `systemd` unit file.
- `deploy/kiosk-chromium.sh` — Example Chromium kiosk launch script.

## Exact Deployment Steps (Windows Build -> Raspberry Pi)

1. **Build the production frontend on Windows:**
   ```powershell
   cd D:\Projects\visteon-cockpit-display
   pnpm build
   ```
2. **Transfer required files (`dist/`, `backend/`, `deploy/`, `.env.example`) to the Pi:**
   ```powershell
   ssh <pi-user>@<pi-host> "mkdir -p /opt/visteon-cockpit-display"
   scp -r dist backend deploy .env.example <pi-user>@<pi-host>:/opt/visteon-cockpit-display/
   ```
3. **Create Python virtual environment and install production dependencies on the Pi:**
   ```bash
   cd /opt/visteon-cockpit-display
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r backend/requirements.txt
   ```
4. **Configure environment (`live` mode, map provider, access control):**
   ```bash
   cp deploy/env.pi.example .env
   nano .env
   ```
   Set `VISTEON_ACCESS_TOKEN=<strong-token>` if allowing control commands from LAN devices. Leaving `VISTEON_ALLOW_LAN_CONTROL=false` restricts control commands to `localhost` (the Pi display itself) while allowing authorized LAN viewers.
5. **Start FastAPI manually to verify:**
   ```bash
   cd /opt/visteon-cockpit-display/backend
   set -a; source ../.env; set +a
   /opt/visteon-cockpit-display/.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
6. **Access from Pi & LAN:**
   - On Pi: `http://127.0.0.1:8000/`
   - Find Pi IP: `hostname -I`
   - From authorized LAN device: `http://<pi-ip>:8000/` (or `http://raspberrypi.local:8000/`)
7. **Install systemd service & kiosk script:**
   ```bash
   sudo cp /opt/visteon-cockpit-display/deploy/visteon-cockpit.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now visteon-cockpit.service
   chmod +x /opt/visteon-cockpit-display/deploy/kiosk-chromium.sh
   ```
8. **Logs, Restart, Update & Rollback:**
   - Logs: `sudo journalctl -u visteon-cockpit.service -f`
   - Restart / Stop: `sudo systemctl restart visteon-cockpit.service` / `sudo systemctl stop visteon-cockpit.service`
   - Update frontend without losing `.env`: copy new `dist/` via `scp -r dist <pi-user>@<pi-host>:/opt/visteon-cockpit-display/` and refresh Chromium.
   - Rollback: keep a backup copy (`cp -r dist dist.prev` and `cp -r backend backend.prev`) before updating, then restore and restart `visteon-cockpit.service`.

## Security Notes

- Plain HTTP/WS on `0.0.0.0:8000` is intended only for a trusted isolated local network; do not expose port `8000` to the public internet.
- WebSocket origin checks (`VISTEON_ALLOWED_ORIGINS`) and `VISTEON_ACCESS_TOKEN` / `VISTEON_ALLOW_LAN_CONTROL` protect state-changing commands.
