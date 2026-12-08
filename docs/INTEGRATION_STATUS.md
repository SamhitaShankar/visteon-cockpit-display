# Visteon Cockpit Integration Status (Day 6B.2)

## Architecture & Data Ownership

| Domain | Owner | Transport | Notes |
| --- | --- | --- | --- |
| Speed, acceleration, GPS, speed limit, navigation, route polyline6, media, phone notifications, calls | Android (`maplibre-navigation-android`) | Bluetooth Classic RFCOMM / BLE -> Raspberry Pi -> WebSocket `/ws/cockpit` | Browser never connects directly to Android |
| Trip distance, ADS1115 Fuel & Battery %, Engine temp, WarningEngine, BT connection state | Raspberry Pi Python Backend | FastAPI `/ws/cockpit` & `/api/*` | Pi normalizes hardware & generates warnings |
| Local clock, theme/UI prefs, local notification dismissal/read state, map camera, pending command UI | Browser (React + Zustand) | Local state + `localStorage` (`visteon-cockpit-prefs`) | Live telemetry & private previews are not persisted |

## Dynamic Status Mappings

- **Bluetooth (`deriveBluetoothStatus`)**: Distinguishes Browser-to-Pi WebSocket from Pi-to-Android Bluetooth (`rfcomm`, `ble`, `demo`, `disconnected`, `bt_unavailable`, `pi_unavailable`). Never claims Android is connected if the WebSocket is disconnected.
- **GPS (`deriveGpsStatus`)**: Derives `GPS Active`, `GPS Stale` (>15s), `GPS Unavailable`, `GPS Permission Denied`, `GPS Unknown`, `GPS Simulated`, and `GPS Offline`.
- **Sensors (`deriveSensorStatus`)**: Independent availability, validity, freshness, and severity thresholds for Fuel (`%`), Battery (`%`), and Engine Temp (`°C`).

## Popup Priority & Lifecycle

1. Critical vehicle warnings (persistent while active; cannot be silently disabled).
2. High-severity driving warnings (overspeed, harsh braking/acceleration).
3. Active incoming calls (informational only; no `CALL_ANSWER`/`CALL_DECLINE`/`CALL_END`).
4. Other active vehicle/system warnings.
5. Ordinary phone messages (bounded by `popupDurationSec` and `expires_ms`, masked when `private` or privacy mode enabled).

## Backend Prototype Warning Thresholds (`backend/app/warnings.py`)

- Overspeed: `speed_kmh > speed_limit_kmh + 5.0` (hysteresis clears at `+2.0 km/h`).
- Harsh braking: `accel_mps2 <= -4.0` (15s cooldown); Harsh acceleration: `accel_mps2 >= 3.5` (15s cooldown).
- Fuel / Battery: Low `<= 20%`, Critical `<= 10%` (hysteresis `+3%`).
- Engine temp: High `>= 105°C`, Overheating `>= 115°C` (hysteresis `-4°C`).

## Trip Distance Ownership (`backend/app/trip.py`)

- **Owner:** Raspberry Pi Python backend (`TripAccumulator` integrated into `CockpitStateManager`).
- **Source Fields:** Validated `VehicleState` (`lat`, `lon`, `gps_valid`, `gps_ts_ms`, `moving`, `speed_kmh`, `simulated`) and `ConnectionState.android_connected`.
- **Calculation:** Haversine distance accumulated across sequential valid GPS fixes; completely independent of active navigation start, stop, or rerouting.
- **Validity & Filtering Rules:**
  - Rejects invalid, duplicate, or out-of-order timestamps (`dt_ms <= 0`).
  - Clears anchor across stale data gaps (`> 15s`) or Android disconnections.
  - Rejects stationary GPS drift (`!moving` and `speed_kmh < 1.5 km/h`, or step `< 2.0 m`).
  - Rejects unrealistic GPS jumps (`step > 500 m` or implied speed `> 85 m/s`).
  - Resets session trip distance when transitioning between real GPS (`simulated=false`) and Android route simulation (`simulated=true`).

## Known Limitations & Remaining Physical Integration

- **Day 7A.2 & 7A.3 (Implemented):** Raspberry Pi BlueZ D-Bus BLE GATT server (`backend/app/ble_gatt_server.py`, `backend/app/ble_protocol.py`, `backend/app/android_protocol_mapper.py`, `backend/app/route_transfer.py`, `backend/app/artwork_transfer.py`) now handles Android `dev_info`, `veh_state`, `nav_state`, chunked `route_*` polyline6 geometry, `media_state` + `artwork_*`, `notif_event`/`notif_state`, `cmd`/`cmd_res` forwarding (navigation & media), disconnect/CCCD lifecycle cleanup, and trusted LAN display session authorization (`POST /api/auth/session` `HttpOnly` cookie or `VISTEON_TRUSTED_CONTROL_HOSTS`). See `docs/RASPBERRY_PI_BLE_SETUP.md`.
- **Day 7A.4 (Hardened & Physically Verified on WSL2 BlueZ 5.72 + Realme Narzo 30):**
  - Fixed deterministic ATT handle layout (`0x0040..0x0049`), `BluezDeviceAuthorizer` RPA/bonded resolution, `DeviceInfo` MTU 247 compatibility (`162` B / `163` B JSON), `dbus-next 0.2.3` `SendReply.__exit__` event-loop traceback suppression, Android stale-cache recovery (`status=1/3/14` and mid-restart `service == null`), and `MEDIA_SEEK` / `cmd_res` reconciliation.
  - Verified live physical GATT (`G1`–`G7`, `G9` PASS), production app `PING` (`109.2 ms`) & `GET_SYNC` (`331.6 ms`) with `notify_subscribed=True`, `mtu=517`, and **10/10** backend restart/auto-reconnect cycles retaining the Bluetooth bond.
  - Remaining hardware-specific acceptance tests: 10x Bluetooth adapter off/on toggle (`E2`), 30-minute sustained mixed traffic soak (`E3`), and Raspberry Pi 4 (BlueZ 5.82) final physical smoke test. See `docs/BLE_ENGINEERING_AUDIT_AND_ACCEPTANCE.md`.
- Bluetooth Classic RFCOMM fallback is deferred/not enabled in this batch.
- Engine temperature sensor hardware is currently unconfigured (`available: false`, `source: "unconfigured"`).
- ADS1115 fuel/battery readings are uncalibrated prototype potentiometer percentages (physical ADS1115 driver scheduled for Day 7B).
- VersaTiles dark basemap (`https://tiles.versatiles.org/assets/styles/eclipse/style.json`) requires internet access; offline/WebGL-unavailable environments fall back to SVG route rendering.
