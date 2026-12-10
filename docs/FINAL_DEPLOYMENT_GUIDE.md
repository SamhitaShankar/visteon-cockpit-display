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
VISTEON_BLE_AUTH_POLICY=paired_or_allowlist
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

### Pi with pi-cluster on port 8000

Use the co-host configuration when `pi-cluster.service` owns port 8000. The Visteon service waits for Bluetooth and listens on Pi loopback port 8001. Apply this after deploying the verified backend source to `/home/raspi/visteon-cockpit-display`. The stock BlueZ override persists across reboot and takes precedence over the existing `experimental.conf`. Keep the experimental configuration file for rollback.

**Raspberry Pi Bash**

```bash
cd /home/raspi/visteon-cockpit-display
sudo install -D -m 0644 deploy/visteon-cockpit.service /etc/systemd/system/visteon-cockpit.service
sudo install -D -m 0644 deploy/visteon-cockpit.service.d/90-pi-cluster.conf /etc/systemd/system/visteon-cockpit.service.d/90-pi-cluster.conf
sudo install -D -m 0644 deploy/bluetooth.service.d/zz-visteon-day7a4.conf /etc/systemd/system/bluetooth.service.d/zz-visteon-day7a4.conf
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/visteon-cockpit.service
sudo systemctl enable visteon-cockpit.service
```

If the transient `visteon-cockpit-day7a4-physical.service` is running, stop that user unit before starting the system service so only one process owns port 8001 and the Visteon GATT registration. If BlueZ still uses `-E`, apply the new command at the next planned reboot or during an approved Bluetooth restart. For the co-host configuration, verify startup on port 8001 in place of the port 8000 check in Section 9.

```bash
sudo systemctl start visteon-cockpit.service
systemctl is-active bluetooth.service visteon-cockpit.service pi-cluster.service
ss -ltn '( sport = :8000 or sport = :8001 )'
cd /home/raspi/visteon-cockpit-display
.venv/bin/python scripts/ble_acceptance_suite.py http://127.0.0.1:8001
```

On the 10 December Ethernet setup, use the verified IPv4 host key when connecting from Windows PowerShell.

```powershell
ssh -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=10 raspi@10.0.5.148 "hostname && whoami && uname -m"
```

Back up any existing unit files before installing. For this Pi, the 10 December installation added the three Visteon-owned unit files and left the earlier BlueZ `experimental.conf` in place. To roll back, disable and stop the Visteon unit, remove only those three additions, reload systemd, and restart Bluetooth at an approved time. Restore the saved backend files if rolling back the application code as well. Confirm `pi-cluster` remains active on port 8000.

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
1. Open a temporary BlueZ agent over SSH from Windows PowerShell. Keep the session open until the pairing result is known.
   ```powershell
   ssh -t -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=10 raspi@10.0.5.148 "bluetoothctl --agent DisplayYesNo"
   ```
2. In the `bluetoothctl` prompt on the Pi, record the existing pairable setting and enable the temporary agent.
   ```text
   show
   default-agent
   pairable on
   ```
3. Initiate pairing with the intended Pi in the Visteon connection screen. Confirm only when the intended device and six-digit code match on the phone and the Pi prompt. Reject a mismatch, an unexpected peer, or a request without a matching code. If commissioning is done while testing SMP, keep the HCI capture running before initiating the attempt. The current APK budgets 35 seconds for the initial protected write while the peers establish the bond.
4. Verify `Paired: yes` and `Bonded: yes` with `bluetoothctl info <MAC>`. Restore the prior pairable setting, then exit `bluetoothctl` to unregister the temporary agent. Open the Visteon app and verify the encrypted command path with `PING` and `GET_SYNC`.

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
