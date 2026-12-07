# Visteon Connected Cockpit — Raspberry Pi BLE GATT Setup (Day 7A.2)

This guide covers deploying and testing the **BLE GATT** transport on **Raspberry Pi 4 Model B** (64-bit Raspberry Pi OS Bookworm/Trixie, Python 3.13, BlueZ 5.x) with the frozen Android companion app (`maplibre-navigation-android`, tag `visteon-day6c-v0.10`).

> **Scope:** Day 7A.2 implements the primary **BLE GATT** transport (`dev_info`, `veh_state`, `nav_state`, `cmd` / `cmd_res`). Bluetooth Classic RFCOMM, ADS1115 hardware reads, route polyline chunking, and full media/notification integration are deferred to Day 7A.3 / 7B.

---

## 1. Raspberry Pi Deployment Setup

Clone the `day7-pi-integration` branch onto the Raspberry Pi:

```bash
git clone -b day7-pi-integration https://github.com/SamhitaShankar/visteon-cockpit-display.git
cd visteon-cockpit-display
```

Build the frontend bundle (or copy `dist/` if prebuilt):

```bash
npm ci
npm run build
```

Create the Python virtual environment and install backend + BLE dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r backend/requirements.txt -r backend/requirements-ble.txt
```

Verify `dbus-next` imports cleanly:

```bash
python -c "import dbus_next; print(dbus_next.__version__)"
```

---

## 2. BlueZ & Adapter Preparation

Ensure Bluetooth is unblocked, powered on, and BlueZ is running:

```bash
sudo rfkill unblock bluetooth
sudo systemctl enable --now bluetooth
bluetoothctl show
```

Verify `GattManager1` and `LEAdvertisingManager1` are present on `/org/bluez/hci0`:

```bash
busctl tree org.bluez
busctl introspect org.bluez /org/bluez/hci0 | grep -E "GattManager1|LEAdvertisingManager1"
```

### D-Bus Permissions

The FastAPI process needs permission to register a GATT application and LE advertisement on the system D-Bus (`org.bluez`). Either run the service as a user with BlueZ D-Bus policy permission or add `/etc/dbus-1/system.d/visteon-ble.conf` for your service user (e.g., `pi` or `visteon`), or run via systemd with appropriate `User=` / D-Bus policy.

---

## 3. Environment Configuration (`.env`)

Copy the Pi template to `.env` at the repository root:

```bash
cp deploy/env.pi.example .env
```

Key BLE settings in `.env`:

```dotenv
VISTEON_SOURCE_MODE=live
VISTEON_TRANSPORT=ble
VISTEON_BLE_ENABLED=true
VISTEON_BLE_ADAPTER=hci0
VISTEON_BLE_LOCAL_NAME=Visteon-Pi
VISTEON_BLE_AUTH_POLICY=open_lab
# VISTEON_BLE_ALLOWED_DEVICES=AA:BB:CC:DD:EE:FF
```

- `open_lab`: Allows any nearby Android device during lab testing (single active session at a time; concurrent second device writes are rejected).
- `paired_or_allowlist`: Requires the Android device to be paired/trusted in BlueZ or listed in `VISTEON_BLE_ALLOWED_DEVICES`.
- `allowlist`: Requires exact Bluetooth MAC address match in `VISTEON_BLE_ALLOWED_DEVICES`.

---

## 4. Starting the Backend & Dashboard

Start FastAPI on port `8000` (example LAN IP `10.0.5.148`):

```bash
source .venv/bin/activate
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

Verify health & BLE registration status:

```bash
curl -s http://127.0.0.1:8000/api/health | python3 -m json.tool
```

Expected `ble` block when running on the Pi:
- `"enabled": true`
- `"running": true`
- `"advertising": true`
- `"last_error": null`

Open the dashboard in a browser on the LAN or Pi kiosk:

```text
http://10.0.5.148:8000/
```

---

## 5. Frozen Android BLE GATT Contract

- **Service UUID:** `7a540001-5649-5354-454f-4e424c450001`
- **Telemetry Write (`Write` / `WriteWithoutResponse`):** `7a540002-5649-5354-454f-4e424c450001`
- **Command Notify (`Notify` + CCCD `0x2902`):** `7a540003-5649-5354-454f-4e424c450001`
- **Command Result Write (`Write` / `WriteWithoutResponse`):** `7a540004-5649-5354-454f-4e424c450001`
- **Device Info Read (`Read`):** `7a540005-5649-5354-454f-4e424c450001`
- **Binary Frame Header (6 bytes big-endian):** `[version:1][msgId:2][chunkIdx:1][chunkCount:1][flags:1]` (`START=0x01`, `END=0x02`, max message `1024` bytes, MTU `23` fallback = `20` B ATT payload / `14` B chunk data).

---

## 6. Android Connection Workflow

1. Enable Bluetooth and Location/Nearby Devices permissions on the Android phone.
2. Open the Visteon Android navigation app (`maplibre-navigation-android`).
3. Start BLE scan (`startBleScan()`) and select **`Visteon-Pi`**.
4. Android connects, discovers service `7a540001-...`, subscribes to `7a540003-...` CCCD, reads `7a540005-...` (`dev_info`), and sends Android `dev_info`.
5. Dashboard header transitions to **`BLE Connected`** with the Android device name.
6. Start a route or simulated route in Android to stream `veh_state` and `nav_state` updates live to the dashboard.

---

## 7. Diagnostics (`PING`, `GET_SYNC`, `btmon`, `journalctl`)

Send a `PING` or `GET_SYNC` command from localhost on the Pi to measure BLE RTT:

```bash
curl -s -X POST http://127.0.0.1:8000/api/diag/ble-command \
  -H "Content-Type: application/json" \
  -d '{"cmd":"PING"}'
```

Low-level BlueZ inspection:

```bash
sudo btmon
journalctl -u bluetooth -f
```

---

## 8. Physical Raspberry Pi + Android Acceptance Checklist

1. `git branch` on Pi is `day7-pi-integration`.
2. `pip install -r backend/requirements.txt -r backend/requirements-ble.txt` succeeds on Python 3.13 ARM64.
3. `GET /api/health` reports `ble.running: true`, `ble.advertising: true`, `ble.last_error: null`.
4. Android BLE scan discovers `Visteon-Pi` advertising `7a540001-5649-5354-454f-4e424c450001`.
5. Android connects and reads `CHAR_DEVICE_INFO_READ_UUID` (`7a540005-...`) cleanly.
6. Android subscribes to `CHAR_COMMAND_NOTIFY_UUID` (`7a540003-...`) CCCD (`notify_subscribed: true`).
7. Android `dev_info` updates dashboard header to connected with device name and `transport: "ble"`.
8. Android `veh_state` updates speed, speed limit, acceleration, GPS status, and `simulated` badge.
9. `TripAccumulator` increments trip distance on real/simulated moving fixes.
10. Android `nav_state` updates maneuver icon, distance, road name, remaining distance, ETA, destination, and lanes.
11. `POST /api/diag/ble-command` `{"cmd":"PING"}` returns `ok: true` with `rtt_ms`.
12. `POST /api/diag/ble-command` `{"cmd":"GET_SYNC"}` returns `ok: true`.
13. Dashboard `Mute` / `Unmute` / `End` navigation buttons forward `MUTE_NAV` / `UNMUTE_NAV` / `STOP_NAV` to Android.
14. MTU 23 fallback multi-chunk fragmentation works without dropped frames.
15. Unauthorized or concurrent second BLE device write is rejected when policy/session lock applies.
16. Disconnecting Android clears `android_connected`, sets `transport: "none"`, and clears stale vehicle/nav telemetry.
17. Reconnecting Android re-establishes BLE session cleanly without restarting FastAPI.
18. `http://10.0.5.148:8000/` renders the full cockpit UI and live BLE telemetry without console errors.
