# Visteon Connected Cockpit Display

Automotive digital cockpit SPA (React + TypeScript + Vite + Tailwind + Zustand + MapLibre GL JS) paired with a FastAPI/WebSocket backend for Raspberry Pi 4 integration.

## Application Structure (Day 6B.4)

- **Main Dashboard**: Non-scrollable (`100dvh`) automotive layout:
  - **Top Status Panel**: `VISTEON.` branding, dynamic Bluetooth & GPS indicators, Notifications icon (unread phone count), Vehicle Alerts icon (active warning count & severity), Settings icon, live clock, and contextual Back button.
  - **Contextual Notification / Warning Area**: Fixed-height single-event priority popup strip with truthful idle system status.
  - **Left Column (~43%)**: Two-column driving instrument panel (68% large circular SVG speedometer + dynamic speed limit, 32% vertical signed acceleration bar + trip distance) above three equal-height vehicle diagnostic cards (Fuel, Battery, Engine temperature).
  - **Right Column (~57%)**: Interactive MapLibre GL JS navigation map (keyless VersaTiles dark style + SVG fallback), transparent maneuver/lane/roundabout overlay, non-overlapping controls, and state-dependent active/inactive navigation UI.
  - **Bottom Integrated Media Panel**: Full-width media player with album artwork, transport controls, neon seek/volume sliders, and expandable media view.
- **Notifications**: Phone-originated messages and incoming calls.
- **Vehicle Alerts**: Driving, sensor, GPS, and connection warnings.
- **Settings**: Appearance (Dark/Light/Auto), Navigation, Local Notifications, Connection info, and About.

## Quick Start (Windows Development)

1. **Backend (Terminal 1):**
   ```powershell
   cd D:\Projects\visteon-cockpit-display\backend
   $env:VISTEON_SOURCE_MODE = "demo"
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
   *(Omit `$env:VISTEON_SOURCE_MODE = "demo"` or set `"live"` for live mode.)*

2. **Frontend (Terminal 2):**
   ```powershell
   cd D:\Projects\visteon-cockpit-display
   pnpm install
   pnpm dev
   ```

3. **Open:** `http://localhost:5173/` (backend-backed) or `http://localhost:5173/?demo=1` (frontend demo provider).

## Documentation Index

- [docs/PI_DASHBOARD_API_V1.md](docs/PI_DASHBOARD_API_V1.md) — WebSocket & REST protocol v1
- [docs/MAP_CONFIGURATION.md](docs/MAP_CONFIGURATION.md) — Keyless VersaTiles setup & fallback behavior
- [docs/INTEGRATION_STATUS.md](docs/INTEGRATION_STATUS.md) — Data ownership, Day 7 Pi handoff, thresholds
- [docs/RASPBERRY_PI_DEPLOYMENT.md](docs/RASPBERRY_PI_DEPLOYMENT.md) — Production build, systemd, kiosk, security
- [docs/FINAL_ACCEPTANCE_CHECKLIST.md](docs/FINAL_ACCEPTANCE_CHECKLIST.md) — Manual acceptance test matrix
