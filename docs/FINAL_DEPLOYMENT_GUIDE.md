# Visteon Connected Cockpit — Final Deployment & Acceptance Guide

**Target Hardware & OS:** Raspberry Pi 4 Model B · Debian 13 (Trixie) · BlueZ 5.82 · Python 3.13 · `~/visteon-cockpit-display` · root `.venv` · root `.env`

> **Security Note (HTTP on Local Hotspot):** Serving the cockpit over plain HTTP (`http://<pi-ip>:8000`) on a local phone hotspot is **not cryptographically encrypted** in transit. Protect the hotspot with WPA2/WPA3, keep `VISTEON_ALLOW_LAN_CONTROL=false`, and use `VISTEON_ACCESS_TOKEN` (exchanged via `POST /api/auth/session` `HttpOnly` cookie, never in URLs) or `VISTEON_TRUSTED_CONTROL_HOSTS`.

---

## 1. Check Current Pi Repository Status

```bash
cd ~/visteon-cockpit-display
git status
git branch --show-current
```

---

## 2. Preserve & Reconcile Local `ble_gatt_server.py` Fix

If Day 7A.2's `get_proxy_object()` fix was applied locally on the Pi, stash it cleanly before pulling (the `day7-pi-integration` branch now includes `get_proxy_object()` and the Day 7C fixes):

```bash
git diff backend/app/ble_gatt_server.py
git stash push -m "pi-local-ble-backup" -- backend/app/ble_gatt_server.py
```

---

## 3. Update Pi from `day7-pi-integration`

```bash
git fetch origin
git checkout day7-pi-integration
git pull --ff-only origin day7-pi-integration
```

Inspect `git stash list`; if `pi-local-ble-backup` is no longer needed because `day7-pi-integration` already has `get_proxy_object()`, leave it stashed or `git stash drop` after verification.

---

## 4. Preserve Existing `.env`

Verify `.env` exists at `~/visteon-cockpit-display/.env` (never overwrite it blindly):

```bash
ls -la ~/visteon-cockpit-display/.env
```

---

## 5. Install Required Python Dependencies

```bash
cd ~/visteon-cockpit-display
source .venv/bin/activate
pip install -r backend/requirements.txt -r backend/requirements-ble.txt
```

---

## 6. Build Frontend on Pi (or Transfer Prebuilt `dist/`)

Using `pnpm` on the Pi (or `scp -r dist raspi@<pi-ip>:/home/raspi/visteon-cockpit-display/` from laptop):

```bash
cd ~/visteon-cockpit-display
pnpm install --frozen-lockfile
pnpm build
```

---

## 7. Configure Secure Remote Authorization

In `~/visteon-cockpit-display/.env`, set **either** a shared token (recommended for dynamic hotspot IPs) **or** a trusted host allowlist:

```dotenv
VISTEON_SOURCE_MODE=live
VISTEON_TRANSPORT=ble
VISTEON_BLE_ENABLED=true
VISTEON_BLE_ADAPTER=hci0
VISTEON_BLE_LOCAL_NAME=Visteon-Pi
VISTEON_BLE_AUTH_POLICY=open_lab
VISTEON_ALLOW_LAN_CONTROL=false
VISTEON_ACCESS_TOKEN=<choose-a-strong-local-token>
# Optional alternative if using fixed IPs without token:
# VISTEON_TRUSTED_CONTROL_HOSTS=192.168.43.10
```

---

## 8. Install & Enable the `systemd` Service

Verify `User=raspi`, `WorkingDirectory=/home/raspi/visteon-cockpit-display`, `EnvironmentFile=/home/raspi/visteon-cockpit-display/.env`, and `ExecStart=/home/raspi/visteon-cockpit-display/.venv/bin/python ...` in `deploy/visteon-cockpit.service`:

```bash
sudo cp ~/visteon-cockpit-display/deploy/visteon-cockpit.service /etc/systemd/system/visteon-cockpit.service
sudo systemctl daemon-reload
sudo systemctl enable visteon-cockpit.service
```

---

## 9. Start & Verify Backend Health

```bash
sudo systemctl restart visteon-cockpit.service
sudo systemctl status visteon-cockpit.service --no-pager
curl -s http://127.0.0.1:8000/api/health | python3 -m json.tool
```

Confirm `"ok": true`, `"ble.running": true`, and `"ble.advertising": true` (or check `journalctl -u visteon-cockpit -n 50 --no-pager`).

---

## 10. Mobile Hotspot Deployment (Pi + Tablet + Optional Laptop)

1. Enable the mobile hotspot on the phone (or dedicated hotspot). **Disable AP/client isolation** if your hotspot has that toggle; client isolation blocks tablet-to-Pi HTTP/WebSocket traffic.
2. Connect the **Raspberry Pi** and **tablet** (and optional laptop) to the hotspot Wi-Fi.

---

## 11. Day 7A.4 BlueZ Pairing Agent & Bonded Reconnection Requirements

Because `CommandNotifyChar` uses `Flags = ["encrypt-notify"]` under `VISTEON_BLE_AUTH_POLICY=paired_or_allowlist`, BlueZ rejects unencrypted CCCD (`0x2902`) writes with `ATT Insufficient Encryption (0x0f)`, prompting Android to initiate LE Secure Connections (`SMP_Pair`).

### Initial Secure Pairing (One-Time per Phone)
1. Ensure the Pi adapter is powered and pairable, with a BlueZ pairing agent registered during initial setup:
   ```bash
   sudo rfkill unblock bluetooth
   sudo systemctl enable --now bluetooth
   bluetoothctl power on
   bluetoothctl pairable on
   # Interactive pairing session (or NoInputNoOutput for headless JustWorks):
   bluetoothctl --agent DisplayYesNo   # or --agent NoInputNoOutput for headless setup
   ```
2. Pair and bond the Android phone once (verify `Paired: yes` and `Bonded: yes` in `bluetoothctl devices Bonded` / `bluetoothctl info <MAC>`).
3. Once bonded, you may set `bluetoothctl pairable off` if you want to block new unsolicited pairings while keeping existing bonded phones authorized.

### Subsequent Bonded Reconnections (Production Boot / Restart)
- Once bonded, Android and BlueZ retain the LE LTK/IRK across backend restarts and Pi reboots; no pairing agent interaction is required for subsequent connections.
- If a prior GATT handle layout change left a stale cache on a bonded phone, the Android app (`VisteonBleManager`) automatically calls `BluetoothGatt.refresh()` + rediscovery on `status=1`, `status=14`, `status=3`, or missing Visteon service, recovering without removing the bond.
- Keep `VISTEON_BLE_AUTH_POLICY=paired_or_allowlist` and `VISTEON_BLE_GATT_BASE_HANDLE=0x0040` in `/home/raspi/visteon-cockpit-display/.env`.
3. Discover the Pi's dynamic IP address (from the Pi terminal or hotspot connected-devices list):
   ```bash
   hostname -I
   ```
   *(Do not hardcode a previous Ethernet IP.)*
4. **Offline / No-Internet Behavior:** If the hotspot has no internet access, the Pi backend, WebSocket telemetry, and SVG route fallback still work locally, **but** online VersaTiles map tiles and remote MapLibre/Valhalla routing cannot load without internet connectivity.

---

## 11. Open & Authorize Tablet Dashboard

1. Open `http://<pi-ip>:8000/` in Chrome/Safari on the tablet.
2. Tap the **Fullscreen** button in the top status bar if desired.
3. Open **Settings → Connection → Remote Control Authorization**, enter `VISTEON_ACCESS_TOKEN`, and tap **Authorize** (stored in an `HttpOnly` session cookie; WebSocket reconnects automatically).
4. Optional laptop client can open `http://<pi-ip>:8000/` simultaneously; both clients stay synchronized.

---

## 12. Connect Android Using Normal BLE Screen

1. Open the Visteon Android app (`v0.11+`).
2. Open the normal **Connection** screen (no Developer Tools required), tap **Scan for Devices**, and select **`Visteon-Pi`**.
3. Confirm the Android header and Pi dashboard header both show **Connected** with the phone's name.

---

## 13. Verify Direct Bluetooth Speaker Audio

Pair/connect the Android phone directly to the car/portable Bluetooth speaker. Play music on Android and confirm audio plays directly from the speaker while track metadata, artwork, play/pause, next/prev, seek, and volume controls synchronize on the tablet dashboard.

---

## 14. Reboot & Verify Automatic Recovery

```bash
sudo reboot
```

After reboot (~30s):
1. Check `curl -s http://<pi-ip>:8000/api/health` from laptop/tablet.
2. Confirm Android auto-reconnects to `Visteon-Pi` BLE without manual terminal commands.
3. Toggle hotspot off/on or refresh tablet and confirm WebSocket auto-recovers.

---

## 15. Proceed to Physical Sensor Integration

Once software + BLE + tablet acceptance passes, proceed to Day 7B physical ADS1115 potentiometer/sensor wiring and calibration.

---

## Rollback Procedure

```bash
sudo systemctl stop visteon-cockpit.service
cd ~/visteon-cockpit-display
git checkout <previous-commit-or-tag>
sudo systemctl start visteon-cockpit.service
```

---

## Consolidated End-to-End Acceptance Checklist

1. `systemd` starts `visteon-cockpit.service` cleanly on boot without internet.
2. `GET /api/health` reports `ok: true`, `ble.running: true`, `ble.advertising: true`.
3. Android connects via normal BLE Connection screen (`Visteon-Pi`); header shows connected device name.
4. Speed, speed limit, acceleration, GPS status, and `TripAccumulator` distance update live; overspeed recovery does not trigger false harsh braking.
5. Starting a route transfers `route_meta`/`route_chunk`/`route_end` cleanly, renders complete route + maneuver instruction + roundabout exit + road/destination/ETA, and clears on `STOP_NAV` / arrival.
6. Music metadata, album artwork, playback interpolation, play/pause/next/prev/seek/volume synchronize bidirectionally; audio plays directly on Bluetooth speaker.
7. SMS / WhatsApp / Instagram notifications & incoming calls respect Android privacy mode (`SENDER_AND_PREVIEW`, `SENDER_ONLY`, `APP_ONLY`), TTL expiry, and call-end clearing.
8. Tablet & laptop clients remain synchronized in real time across BLE disconnect/reconnect and WebSocket interruptions; unauthorized remote clients are rejected (`UNAUTHORIZED_CONTROL`), while authorized tablet controls succeed.
9. Missing ADS1115 sensors report `Unavailable` without crashing backend or generating false critical warnings.
