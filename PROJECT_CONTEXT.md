# Visteon Connected Cockpit — Exhaustive Project Context (`PROJECT_CONTEXT.md`)

**Last Reconciled:** 2026-12-10

**Dashboard Repo:** `D:\Projects\visteon-cockpit-display` (branch `day7-pi-integration`, handoff commit `62da0514f70550c81142a931b374821cdefbc3c9`)

**Android Repo:** `D:\Projects\maplibre-navigation-android` (branch `visteon-development`, handoff commit `eff5e6b0d9cf59caef138989ddde2583e51e651d`)

---

## Status & Evidence Legend

**Feature Status Classifications:**
- `IMPLEMENTED AND VERIFIED`
- `IMPLEMENTED BUT UNVERIFIED`
- `PARTIALLY IMPLEMENTED`
- `PLANNED`
- `BLOCKED`
- `ABANDONED OR SUPERSEDED`
- `UNKNOWN`

**Evidence Classifications:**
- `Confirmed by user-provided terminal output`
- `Confirmed by repository inspection`
- `Confirmed by actual test execution`
- `User-reported behavior`
- `Historical discussion`
- `Proposed implementation`
- `Inference requiring verification`
- `Unknown`

---

## 1. Executive Project Overview

Visteon Connected Cockpit is a prototype automotive infotainment/dashboard system connecting an Android smartphone (Realme Narzo 30, `RMX2156`) to a Raspberry Pi 4 Model B (`raspi@raspberrypi`) over **Bluetooth Low Energy (BLE) GATT**, with a FastAPI + WebSocket backend driving a React + MapLibre GL cockpit web display.

The system preserves existing Pi-managed vehicle telemetry/warnings (speed, fuel %, battery %, engine temp, trip accumulator) while displaying smartphone-sourced turn-by-turn navigation, route polyline6 geometry, media playback + album artwork, phone notifications, and incoming call alerts, plus bidirectional dashboard-to-phone control commands (`PING`, `GET_SYNC`, media controls, navigation stop/reroute).

---

## 2. Original and Evolving Requirements

1. **Initial ChatGPT Phase (`Historical discussion`, `User-reported behavior`):**
   - Extend an existing automotive dashboard with smartphone notifications, incoming calls, SMS messages, and simulated navigation instructions (left/right arrows + distance in meters).
   - Establish basic BLE GATT communication (`Hello Raspberry Pi` / `Message received` text verification first, then structured JSON).
   - Provide automatic reconnection similar to Bluetooth earphones.
   - Phone/SIM constraints: Early testing had only an iPhone and a potentially deactivated Jio SIM / eSIM conversion discussion; later a physical **Realme Narzo 30** Android phone was dedicated to BLE testing (independent of cellular SIM).
2. **Implemented Repository Evolution (`Confirmed by repository inspection`):**
   - Full React/TypeScript cockpit SPA + FastAPI/WebSocket backend + full-featured Android companion app using MapLibre Navigation SDK, Valhalla routing, Photon search, `MediaSession` listener, `NotificationListenerService`, and `VariableSpeedRouteSimulator`.
   - Binary-framed BLE GATT protocol (`v1`, 6-byte header, MTU-aware chunking/reassembly) + Bluetooth Classic RFCOMM legacy module (`classic/`, secondary/not primary).
   - Day 7A.4 hardening: paired-device authorization (`paired_or_allowlist`), deterministic BlueZ ATT handle allocation (`0x0040..0x0049`), `encrypt-notify` CCCD security, Android GATT cache/restart recovery, cross-platform golden vectors, real D-Bus IPC tests, and physical acceptance suite.

---

## 3. Complete Reconstructed Development Timeline

1. **Pre-Repo / ChatGPT Prototyping (`Historical discussion`, `Confirmed by user-provided terminal output`):**
   - Experimented in `/home/raspi/ble_project` with `(venv) raspi@raspberrypi:~/ble_project $`.
   - Discussed conceptual UUIDs `12345678-1234-5678-1234-56789abcdef0/1/2` (`ABANDONED OR SUPERSEDED`).
   - User hit Bash syntax error entering Python `SERVICE_UUID = "..."` directly in Bash (`bash: SERVICE_UUID: command not found`) and asked `"step 5 wym open gatt service"`.
   - User initialized Pi Bluetooth (`systemctl enable/start bluetooth`, `rfkill unblock bluetooth`, `bluetoothctl power on`, `bluetoothctl show` -> `88:A2:9E:54:F7:80`, alias `RaspberryPi-BLE`, `Powered: yes`, `Discoverable: yes`, `Pairable: yes`).
   - User encountered Android Studio Antigravity ACP error: `Failed to establish ACP connection with agent 'antigravity-acp': handshake timed out after 1m.` (`UNKNOWN` resolution; tooling-only, unrelated to BLE).
2. **Days 3–6C (`Confirmed by repository inspection`):**
   - Built Android BLE + Classic transports, navigation simulator, Valhalla/Photon routing, media & notification managers, and Visteon React dashboard + FastAPI backend.
3. **Day 7A.2 – 7C (`c07ab83`, `c77a8e6`, `64da025`):**
   - Implemented BlueZ D-Bus GATT server (`ble_gatt_server.py`, `ble_protocol.py`), route/artwork chunked receivers, LAN auth (`POST /api/auth/session`), and Android diagnostics UI standardization (`0a52bed1`).
4. **Day 7A.4 Hardening & WSL2 Physical Validation (`190920a`..`62da051` / `a3f1840b`..`eff5e6b0`):**
   - Fixed `WriteValue` authorization omission, BlueZ `GattCharacteristic1.Handle` value-handle semantics (`0x0040..0x0049`), `DeviceInfo` MTU 247 sizing (`162`/`163` B), `dbus-next 0.2.3` `SendReply.__exit__` traceback leak, `MEDIA_SEEK` key mismatch, `cmd_res` reconciliation, `encrypt-notify` flags, and Android stale-cache (`status=1/3/14`) + mid-restart `service == null` recovery.
   - **2026-12-08 WSL2 Physical Verification (`Confirmed by actual test execution`):** Ubuntu 24.04 WSL2, BlueZ 5.72, Intel `8087:0aaa` (`78:2B:46:E1:E5:DC`), Realme Narzo 30 -> `G1`–`G7`, `G9` PASS, `PING` `109.2 ms`, `GET_SYNC` `331.6 ms`, **10/10** backend restart/auto-reconnect cycles with bond retained.
5. **2026-12-09 Raspberry Pi Deployment & Initial Pairing Failure (`User-reported behavior`):**
   - Deployed `62da051` on Raspberry Pi 4B (Debian 13, BlueZ 5.82, Python 3.13.5, `88:A2:9E:54:F7:80`). All 38 backend tests pass; GATT registers & advertises; Android reaches `0x0045` CCCD -> `Insufficient Encryption (0x0f)` -> `SMP Pairing Request/Response (KeyboardDisplay 0x04, AuthReq 0x2d)` -> **`SMP: Pairing Failed (0x05) Reason: DHKey check failed (0x0b)`** -> Android `writeCccd` 5000ms timeout.

---

## 4. System Architecture and Component Relationships

- **Android Central (`maplibre-navigation-android`)**: Collects vehicle/GPS/simulated dynamics, MapLibre route/navigation maneuvers, `MediaSession` state/artwork, and `NotificationListenerService` notifications/calls. Serializes UTF-8 JSON envelopes, frames into 6-byte binary BLE packets, and writes to Pi GATT characteristics via `BleGattOperationQueue`. Receives dashboard commands via GATT notifications (`0x0044`/`0x0045`) and replies via Command Result (`0x0047`).
- **Raspberry Pi Peripheral (`backend/app/`)**: Exports `org.bluez.GattService1`, `GattCharacteristic1`, `ObjectManager`, and `LEAdvertisement1` over system D-Bus to BlueZ. Authorizes paired/allowlisted centrals, reassembles binary fragments, reconciles `CockpitStateManager` state, accumulates trip distance (`trip.py`), evaluates vehicle/driving warnings (`warnings.py`), and broadcasts state patches over `/ws/cockpit` WebSocket.
- **Dashboard Frontend (`app/`)**: Subscribes to `/ws/cockpit` via `cockpitWsClient.ts` into Zustand `cockpitStore.ts`, rendering MapLibre map, maneuver overlay, speedometer/fuel/battery/temp, media bar, notification popups, and sending commands back over WebSocket.

---

## 5. Architecture and Data Flow Diagrams

```mermaid
flowchart LR
    Phone["Realme Narzo 30 (Android 12)\nBLE Central / GATT Client"]
    BLE["BLE GATT (0x0040..0x0049)\n6-byte Binary Framing + UTF-8 JSON"]
    BlueZ["Raspberry Pi BlueZ 5.82\nSystem D-Bus + dbus-next"]
    FastAPI["FastAPI Backend\nCockpitStateManager / Trip / Warnings"]
    WS["WebSocket /ws/cockpit\n+ HTTP /api/*"]
    UI["React 19 + Zustand + MapLibre GL\nCockpit Display"]

    Phone <-->|"Write 0x0042/0x0047, Read 0x0049, Notify 0x0044"| BLE
    BLE <--> BlueZ
    BlueZ <--> FastAPI
    FastAPI <--> WS
    WS <--> UI
```

---

## 6. Hardware and Development Environment

| Component | Details | Evidence |
| --- | --- | --- |
| **Target Pi** | Raspberry Pi 4B, Debian 13, Python 3.13.5, BlueZ 5.82, Broadcom `88:A2:9E:54:F7:80`, `raspi@raspberrypi`, `/home/raspi/visteon-cockpit-display` | `User-reported behavior`, `Confirmed by repository inspection` |
| **Legacy Pi Dir** | `/home/raspi/ble_project` with `(venv)` | `Confirmed by user-provided terminal output` |
| **Android Phone** | Realme Narzo 30 (`RMX2156`), Android 12, Identity MAC `D4:D7:CF:A3:51:04` | `Confirmed by actual test execution` |
| **WSL2 Test Host** | Ubuntu 24.04, Python 3.12.3 (`.venvs/visteon-wsl`), BlueZ 5.72, Intel `8087:0aaa` (`78:2B:46:E1:E5:DC`) via `usbipd` | `Confirmed by actual test execution` |
| **Windows Host** | Windows 10/11, Python 3.10, Java 21, Android Studio / Gradle 9.x, ADB | `Confirmed by actual test execution` |

---

## 7. Complete Repository Structure

### Dashboard (`D:\Projects\visteon-cockpit-display`)
- `app/`: React 19 SPA (`App.tsx`, `main.tsx`, `components/`, `store/cockpitStore.ts`, `ws/cockpitWsClient.ts`, `lib/`, `hooks/`, `demo/`).
- `backend/app/`: FastAPI + BLE GATT server (`main.py`, `ble_gatt_server.py`, `ble_protocol.py`, `android_protocol_mapper.py`, `route_transfer.py`, `artwork_transfer.py`, `state_manager.py`, `models.py`, `security.py`, `sensors.py`, `trip.py`, `warnings.py`, `android_adapter.py`).
- `backend/tests/`: `test_backend.py`, `test_ble_cross_platform.py`, `test_ble_gatt.py`, `test_day7a3.py`, `test_day7a4_ble_auth.py`, `test_dbus_integration.py`.
- `shared/protocol/ble_golden_vectors.json`: Canonical cross-platform BLE protocol test vectors.
- `scripts/ble_acceptance_suite.py`: Physical & instrumentation acceptance runner.
- `deploy/`: `visteon-cockpit.service` (`User=raspi`), `env.pi.example`, `kiosk-chromium.sh`.
- `docs/`: `BLE_ENGINEERING_AUDIT_AND_ACCEPTANCE.md`, `FINAL_DEPLOYMENT_GUIDE.md`, `INTEGRATION_STATUS.md`, `RASPBERRY_PI_BLE_SETUP.md`, `RASPBERRY_PI_DEPLOYMENT.md`, `FINAL_ACCEPTANCE_CHECKLIST.md`, `PI_DASHBOARD_API_V1.md`, `ANDROID_PROTOCOL_VERIFICATION.md`, `MAP_CONFIGURATION.md`.

### Android (`D:\Projects\maplibre-navigation-android`)
- `app/src/main/java/org/maplibre/navigation/android/example/visteon/`:
  - `ble/`: `VisteonBleManager.kt`, `BleGattOperationQueue.kt`, `BleGattRecoveryPolicy.kt`, `BleProtocolCodec.kt`, `BleProtocolModels.kt`, `VisteonBleConstants.kt`, `BleCommandDispatcher.kt`, `VisteonBleService.kt`, `VisteonBleDiagnosticsActivity.kt`, `VisteonBleDiagnosticsController.kt`, `VisteonBleDiagnosticsDialogFragment.kt`, `AuthorizedDeviceStore.kt`, `BlePermissionHelper.kt`, `BleProtocolVerification.kt`, `BleScanDeviceAdapter.kt`, `DiagnosticEntryPolicy.kt`, `VisteonBleUiState.kt`.
  - `comm/`: `VisteonCommCoordinator.kt`, `VisteonTransport.kt`.
  - `classic/`: `BluetoothClassicManager.kt`, `RfcommProtocolCodec.kt`, `VisteonClassicConstants.kt`, `ClassicDeviceAdapter.kt`, `BluetoothClassicUiState.kt`.
  - `location/`, `media/`, `model/`, `notifications/`, `route/`, `search/`, `settings/`, `bridge/`, `ui/`.
- `app/src/test/.../visteon/ble/`: `BleCrossPlatformGoldenTest.kt`, `BleGattRecoveryPolicyTest.kt`, etc.
- `app/src/test/resources/ble_golden_vectors.json`: Synced copy of canonical golden vectors.
- `app/src/androidTest/.../visteon/ble/IndependentBleGattInstrumentationTest.kt`: Direct `BluetoothGatt` test client.

---

## 8. Technology Stack and Dependency Versions

- **Frontend (`package.json`):** React `19.2.7`, `react-dom` `19.2.7`, `zustand` `5.0.15`, `zod` `4.4.3`, `maplibre-gl` `6.20.0`, `@tabler/icons-react` `3.44.0`, Tailwind CSS `4.2.4`, Vite `6`, Vitest.
- **Backend (`backend/requirements.txt`, `requirements-ble.txt`):** `fastapi>=0.115.0`, `uvicorn[standard]>=0.32.0`, `pydantic>=2.9.0`, `dbus-next>=0.2.3`.
- **Android (`gradle/libs.versions.toml`, `app/build.gradle.kts`):** AGP `9.5.1`, Kotlin `2.4.21`, Java `21`, `compileSdk 37`, `minSdk 23`, `targetSdk 35`, `kotlinx-serialization-json 1.12.0`, `kotlinx-coroutines 1.11.0`, MapLibre `13.7.1`, JUnit `4.13.2`, `androidx.test:runner:1.7.0`, `androidx.test.ext:junit:1.3.0`.

---

## 9. Detailed Android Application Implementation

- **`VisteonBleManager.kt`**: Manages BLE scanning, `connectGatt(..., TRANSPORT_LE)`, MTU negotiation (`TARGET_MTU = 247`), service discovery, CCCD write, `DeviceInfo` read, notification subscription, and chunked writes via `BleGattOperationQueue`. Includes `BleGattRecoveryPolicy` cache recovery (`status=1`, `3`, `14`, or missing service on `gattCacheRecoveryAttempt == 0`) using `tryRefreshDeviceCache(gatt)` + 250ms delay, and `hasEstablishedSession` protection against mid-restart lockouts.
- **`BleGattOperationQueue.kt`**: Serializes GATT operations with priorities (`CONTROL`, `TELEMETRY`, `NOTIFICATION`, `ROUTE`, `ARTWORK`), 5000ms operation timeout (`GATT_OP_TIMEOUT_MS`), and atomic group shedding.
- **`BleProtocolCodec.kt`**: Encodes/decodes `dev_info`, `veh_state`, `nav_state`, `route_*`, `media_state`, `artwork_*`, `notif_*`, `cmd`, `cmd_res`, and implements `BlePacketFramer` + `BlePacketReassembler`.
- **`VisteonCommCoordinator.kt`**: Coordinates BLE/Classic transport lifecycle, readiness gating, and initial full-state synchronization.
- **`IndependentBleGattInstrumentationTest.kt`**: Test-only instrumentation client using `BluetoothGatt` directly (independent of `VisteonBleManager` and `VisteonCommCoordinator`) emitting structured `G1`–`G9` JSON.

---

## 10. Detailed Raspberry Pi Implementation

- **`backend/app/main.py`**: FastAPI lifespan starts `CockpitStateManager` and `BluezBleTransport` (when `VISTEON_BLE_ENABLED=true`). Exposes `/api/health`, `/api/state`, `/api/auth/session`, `/api/diag/ble-command`, `/api/artwork/{id}`, `/ws/cockpit`, and serves `dist/`.
- **`backend/app/ble_gatt_server.py`**:
  - `allocate_gatt_handles(base_handle=0x0040)` -> `GattHandleLayout(service=0x0040, telemetry=0x0042, command_notify=0x0044, command_result=0x0047, device_info=0x0049)` (CCCD auto-placed by BlueZ at `0x0045`).
  - `BluezDeviceAuthorizer`: Resolves BlueZ `Device1` via `get_proxy_object`, enforces `paired_or_allowlist` / `allowlist` / `open_lab`, rejects `Blocked=True`, handles RPA/identity addresses, caches 10s, invalidates on `PropertiesChanged` / `InterfacesRemoved`.
  - `BluezBleTransport.create_message_bus()`: Wraps `send_reply` via `_SendReplyProxy` to fix `dbus-next 0.2.3` `SendReply.__exit__` returning `None` (preventing `MessageBus._make_method_handler.done` event-loop tracebacks on `DBusError`).
  - `BleSessionController`: Handles `handle_telemetry_write`, `handle_command_result_write`, `send_command` (gated on `session_authorized` and `notify_subscribed`).
- **`backend/app/state_manager.py`, `trip.py`, `warnings.py`**: Owns snapshot state, WebSocket broadcast, Haversine trip distance, warning hysteresis, and command dispatch (`MEDIA_SEEK` accepts `pos_ms` or `position_ms`).

---

## 11. Detailed Dashboard Frontend Implementation

- **`app/store/cockpitStore.ts`**: Zustand store holding `CockpitState`, WebSocket status, local UI preferences (`localStorage`), notification dismissals, and pending commands.
- **`app/ws/cockpitWsClient.ts`**: WebSocket client connecting to `/ws/cockpit` with reconnect/resync.
- **UI Components (`app/components/`)**: `TopStatusBar`, `SpeedometerPanel`, `NavigationMapPanel` (MapLibre + SVG fallback), `ManeuverOverlay`, `MediaBar`, `ExpandedMediaView`, `NotificationsView`, `ContextualPopupBar`, `VehicleAlertsView`, `VehicleDiagnosticsRow`, `SettingsView`.

---

## 12. BLE GATT Architecture

- **Pi = Peripheral / GATT Server** (`BluezBleTransport`), **Android = Central / GATT Client** (`VisteonBleManager`).
- Registration order: export `ObjectManager` + `GattService1` + 4 `GattCharacteristic1` + `LEAdvertisement1` -> `GattManager1.RegisterApplication` -> `LEAdvertisingManager1.RegisterAdvertisement`.
- `CommandNotifyChar` uses `Flags = ["encrypt-notify"]` under `paired_or_allowlist` (requiring encrypted ATT link to write CCCD `0x0045`), and `["notify"]` under `open_lab`.
- **Known BlueZ Limitation**: `GattCharacteristic1.StartNotify()` passes no `device` object path; `PropertiesChanged` broadcasts notifications to all subscribed encrypted centrals if multiple bonded devices subscribe concurrently.

---

## 13. Custom UUIDs and Characteristic Definitions

| Role | UUID | Handles (`base=0x0040`) | Flags (`paired_or_allowlist`) | Status |
| --- | --- | --- | --- | --- |
| **Service** | `7a540001-5649-5354-454f-4e424c450001` | `0x0040` | Primary | `IMPLEMENTED AND VERIFIED` (WSL2 and bonded Pi) |
| **Telemetry Write (RX)** | `7a540002-5649-5354-454f-4e424c450001` | `0x0041` decl / `0x0042` val | `write`, `write-without-response` | `IMPLEMENTED AND VERIFIED` (WSL2 and bonded Pi) |
| **Command Notify (TX)** | `7a540003-5649-5354-454f-4e424c450001` | `0x0043` decl / `0x0044` val / `0x0045` CCCD | `encrypt-notify` | `IMPLEMENTED AND VERIFIED` (WSL2 and bonded Pi) |
| **Cmd Result Write** | `7a540004-5649-5354-454f-4e424c450001` | `0x0046` decl / `0x0047` val | `write`, `write-without-response` | `IMPLEMENTED AND VERIFIED` (WSL2 and bonded Pi) |
| **Device Info Read** | `7a540005-5649-5354-454f-4e424c450001` | `0x0048` decl / `0x0049` val | `read` | `IMPLEMENTED AND VERIFIED` (WSL2 and bonded Pi) |
| **Legacy ChatGPT UUIDs** | `12345678-1234-5678-1234-56789abcdef0/1/2` | N/A | N/A | `ABANDONED OR SUPERSEDED` |

---

## 14. Bluetooth Configuration and Command History

- **Pi Initialization (`Confirmed by user-provided terminal output`):** `sudo systemctl enable bluetooth`, `sudo systemctl start bluetooth`, `sudo rfkill unblock bluetooth`, `bluetoothctl power on`, `bluetoothctl show` (`88:A2:9E:54:F7:80`, alias `RaspberryPi-BLE`, `Powered: yes`, `Discoverable: yes`, `Pairable: yes`).
- **WSL2 Pairing Discovery (`Confirmed by actual test execution`):** `bluetoothctl pairable on` + `bluetoothctl --agent NoInputNoOutput` (auto-accepting `RequestAuthorization`) was required for initial LE JustWorks bonding with Realme Narzo 30.
- **Pi `systemd` Unit (`deploy/visteon-cockpit.service`):** `User=raspi`, `WorkingDirectory=/home/raspi/visteon-cockpit-display`, `EnvironmentFile=/home/raspi/visteon-cockpit-display/.env`, `ExecStart=/home/raspi/visteon-cockpit-display/.venv/bin/python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000`.

---

## 15. Android Permissions and Lifecycle Handling

- `AndroidManifest.xml` declares `BLUETOOTH_SCAN` (`neverForLocation`), `BLUETOOTH_CONNECT`, legacy `BLUETOOTH`/`BLUETOOTH_ADMIN` (<=API 30), `FOREGROUND_SERVICE_CONNECTED_DEVICE`, `FOREGROUND_SERVICE_LOCATION`, `POST_NOTIFICATIONS`.
- `VisteonBleService` maintains foreground notification during active BLE sessions.

---

## 16. Call and SMS Functionality

- **Implementation (`Confirmed by repository inspection`):** `notifications/NotificationExtractor.kt`, `VisteonNotificationManager.kt`, `NotificationPrivacyFilter` extract notifications (SMS, WhatsApp, Instagram, incoming call notifications) via Android `NotificationListenerService` (NOT raw cellular Telephony/SMS ContentProvider APIs, and NO call audio/answer/decline/contacts).
- **Status:** `IMPLEMENTED BUT UNVERIFIED` on physical SIM/live carrier calls/SMS (simulated notification triggers exist in Diagnostics UI; real Jio SIM/eSIM cellular status remains `UNKNOWN` / `Historical discussion`).

---

## 17. Navigation Simulation

- **Implementation (`Confirmed by repository inspection`):** `location/VariableSpeedRouteSimulator.kt`, `route/ValhallaRoutingService.kt`, `search/PhotonSearchService.kt`, `ui/VisteonNavigationFragment.kt`, `ui/VisteonDiagnosticsOverlay.kt` (supports Overspeed, Harsh Brake, Harsh Accel, Stop & Go, GPS Loss, Off-Route).
- **Status:** `IMPLEMENTED AND VERIFIED` (unit tests + UI standardization Day 7C). End-to-end Pi display verification for an active simulated route remains pending.

---

## 18. JSON Schemas and Protocol Specifications

- **Binary Frame (6-byte header):** `[v:1][msgIdBE:2][chunkIdx:1][chunkCount:1][flags:1]` (`START=0x01`, `END=0x02`, `MAX_MESSAGE_BYTES=1024`, `MAX_CHUNKS=128`, `REASSEMBLY_TIMEOUT_MS=5000`).
- **Message Types (`t`):** `dev_info`, `veh_state`, `nav_state`, `route_meta`, `route_chunk`, `route_end`, `route_clear`, `media_state`, `artwork_meta`, `artwork_chunk`, `artwork_end`, `notif_event`, `notif_state`, `cmd`, `cmd_res`.
- **Canonical Vectors:** `shared/protocol/ble_golden_vectors.json` (verified identically by Python & Kotlin).

---

## 19. Connection and Reconnection Logic

- **Android `VisteonBleManager`**: Auto-reconnects on unexpected disconnect (`MAX_RECONNECT_ATTEMPTS=3`, `RECONNECT_BASE_DELAY_MS=2000L`), refreshes stale cache on `status=1/3/14` or missing service, and preserves reconnect loop when `hasEstablishedSession == true` during backend restarts.
- **Verified in WSL2:** 10/10 backend restart/auto-reconnect cycles passed (9.56–19.50s, bond retained).

---

## 20. Complete Feature Inventory

| Feature | Status | Evidence |
| --- | --- | --- |
| FastAPI + WebSocket `/ws/cockpit` + React Cockpit UI | `IMPLEMENTED AND VERIFIED` | `Confirmed by actual test execution` |
| Trip distance & WarningEngine | `IMPLEMENTED AND VERIFIED` | `Confirmed by actual test execution` |
| BLE Binary Framing & Shared Golden Vectors | `IMPLEMENTED AND VERIFIED` | `Confirmed by actual test execution` |
| BlueZ D-Bus GATT Server (`0x0040..0x0049`) + `Device1` Auth | `IMPLEMENTED AND VERIFIED` (WSL2 and bonded Pi) | `Confirmed by actual test execution` |
| Production App Live Telemetry + `PING` / `GET_SYNC` | `IMPLEMENTED AND VERIFIED` (WSL2 and bonded Pi command round trips) | `Confirmed by actual test execution` |
| 10x Backend Restart Auto-Reconnect | `IMPLEMENTED AND VERIFIED` (WSL2 10/10, patched Pi backend 10/10) | `Confirmed by actual test execution` |
| Call/SMS/Notification Extraction via `NotificationListenerService` | `IMPLEMENTED BUT UNVERIFIED` (physical carrier SIM) | `Confirmed by repository inspection` |
| Bluetooth Classic RFCOMM (`classic/`) | `PARTIALLY IMPLEMENTED` (secondary/disabled in BLE mode) | `Confirmed by repository inspection` |
| Physical ADS1115 Fuel/Battery Hardware Driver | `PLANNED` (scheduled Day 7B) | `Confirmed by repository inspection` |
| 10x BT Toggle (`E2`) | `IMPLEMENTED AND VERIFIED` (Pi 10/10 on 10 December) | `Confirmed by actual test execution` |
| 30-min Sustained Soak (`E3`) | `IMPLEMENTED AND VERIFIED` (physical Pi on 10 December) | `Confirmed by actual test execution` |

---

## 21. Important Source Files, Classes, Methods, Functions, and Constants

*(Summary of primary modules; inspect files directly before editing.)*
- `backend/app/ble_gatt_server.py`: `GattHandleLayout`, `allocate_gatt_handles(0x0040)`, `BluezDeviceAuthorizer`, `BleSessionController`, `BluezBleTransport` (`create_message_bus`, `export_gatt_interfaces`, `start`, `stop`).
- `backend/app/ble_protocol.py`: `PROTOCOL_VERSION=1`, `SERVICE_UUID`, `CHAR_*_UUID`, `fragment_message`, `BlePacketReassembler`, `encode_pi_device_info`.
- `backend/app/state_manager.py`: `CockpitStateManager` (`apply_patch`, `handle_command`, `MEDIA_SEEK` `pos_ms`/`position_ms`).
- `app/.../ble/VisteonBleManager.kt`: `VisteonBleManager`, `gattCallback`, `attemptGattCacheRecovery`, `tryRefreshDeviceCache`, `discoverServicesStep`, `subscribeToCommandNotifications`, `markConnectionReady`.
- `app/.../ble/BleGattRecoveryPolicy.kt`: `GATT_INVALID_HANDLE=1`, `GATT_WRITE_NOT_PERMITTED=3`, `GATT_UNLIKELY_ERROR=14`, `isStaleCccdWriteStatus`, `resolveDeviceInfoReadOutcome`.

---

## 22. API Contracts and Component Interfaces

- **HTTP:** `GET /api/health`, `GET /api/state`, `POST /api/auth/session`, `POST /api/diag/ble-command` (`{"cmd": "PING"|"GET_SYNC"}`), `GET /api/artwork/{id}`.
- **WebSocket:** `/ws/cockpit` (`ServerEnvelope` patches, `BrowserMessage` commands).
- **BLE GATT:** Service `7a540001-...` (`0x0040`), Telemetry `0x0042`, Command Notify `0x0044` + CCCD `0x0045`, Command Result `0x0047`, Device Info `0x0049`.

---

## 23. Git and Filesystem State at Handoff

- **Dashboard (`D:\Projects\visteon-cockpit-display`)**: Branch `day7-pi-integration`, HEAD `62da0514f70550c81142a931b374821cdefbc3c9`. Only newly added `AGENTS.md` and `PROJECT_CONTEXT.md` are untracked; no source modifications.
- **Android (`D:\Projects\maplibre-navigation-android`)**: Branch `visteon-development`, HEAD `eff5e6b0d9cf59caef138989ddde2583e51e651d`. Clean working tree.
- **Preserved APKs:** `app\build\outputs\apk\debug\app-debug.apk` and `app\build\outputs\apk\androidTest\debug\app-debug-androidTest.apk`.

---

## 24. All Known Errors

1. **HISTORICAL PAIRING FAILURE (Pi BlueZ 5.82, 2026-12-09):** `SMP: Pairing Failed (0x05) Reason: DHKey check failed (0x0b)` during LE Secure Connections (`KeyboardDisplay 0x04`, `AuthReq 0x2d` `Bonding|MITM|SC|CT2`), causing Android `writeCccd` 5000ms timeout (`CCCD write failed or timed out`). The current bond passed encrypted CCCD and command tests. Fresh pairing remains unverified.
2. **Resolved (Day 7A.4):** `dbus_next.errors.DBusError: Unauthorized BLE device` (missing `paired_or_trusted` in `WriteValue`), CCCD `Invalid Handle (0x01)` & off-by-one handles, `DeviceInfo` `status=133` (`252 B` > `246 B` at MTU 247), `dbus-next 0.2.3` `SendReply.__exit__` traceback leak, `status=14`/`status=3` stale bonded cache, mid-restart `service == null` reconnect lockout.
3. **Accepted Limitation:** BlueZ probes optional `LEAdvertisement1.TxPower`, logging harmless `DBusError` on startup; advertising succeeds.
4. **Tooling (Historical):** `Failed to establish ACP connection with agent 'antigravity-acp': handshake timed out after 1m.` in Android Studio; `bash: SERVICE_UUID: command not found` when pasting Python in Bash.

---

## 25–27. Attempted, Unsuccessful, and Confirmed Successful Fixes

- **Unsuccessful:** Setting `VISTEON_BLE_AUTH_POLICY=open_lab` as a workaround (rejected for security); assuming `GattCharacteristic1.Handle` was declaration handle (caused off-by-one); treating `status=1` alone as stale cache (missed `status=14`/`3`); pairing without an active `NoInputNoOutput` agent (`SMP_Pair` stalled/failed).
- **Confirmed Successful:** Value-handle allocation `0x0040..0x0049`; `BluezDeviceAuthorizer` `get_proxy_object`; `_SendReplyProxy` in `create_message_bus()`; 162 B `encode_pi_device_info`; `isStaleCccdWriteStatus(1/3/14)` + `tryRefreshDeviceCache` + `hasEstablishedSession` restart handling; `pairable on` + `NoInputNoOutput` agent in WSL2.

---

## 28. Technical Decisions and Rationale

- **BLE GATT over Classic RFCOMM:** Lower power, structured characteristic separation, native BlueZ D-Bus server without pairing-only socket blocking.
- **`paired_or_allowlist` + `encrypt-notify`:** Prevents unauthorized nearby devices from writing telemetry or subscribing to command notifications over unencrypted links.
- **`NoInputNoOutput` for Headless Pi Initial Pairing:** Avoids `KeyboardDisplay` + `MITM` Numeric Comparison desyncs/timeouts on headless automotive hardware.

---

## 29–30. Testing Procedures & Actual Test Results

- **Backend WSL2 (`dbus-run-session -- ... -m pytest tests -q`):** `38 passed, 1 warning` (2026-12-08).
- **Backend Windows (`python -m pytest tests -q`):** `36 passed, 2 skipped, 1 warning` (2026-12-08).
- **Android Unit Tests (`:app:testDebugUnitTest`):** `BUILD SUCCESSFUL` (2026-12-08).
- **WSL2 Physical Acceptance (`8087:0aaa` + Realme Narzo 30):** `G1`–`G7`, `G9` PASS; `A4` (`mtu=517, notify_subscribed=True`), `A5 PING` (`109.2 ms`), `A6 GET_SYNC` (`331.6 ms`) PASS; **10/10** backend restart/auto-reconnect cycles PASS.

---

## 31–32. Unverified Functionality, Known Bugs, and Limitations

- **Fresh pairing on Pi:** The historical `0x0b DHKey check failed` remains unexplained. Existing-bond GATT acceptance passed.
- **Open verification:** Physical carrier SIM call/SMS test. For the latest Pi E2 and E3 evidence, see the 10 December continuation below.
- **BlueZ `StartNotify` Limitation:** Cannot isolate simultaneous encrypted subscribers at the BlueZ notification broadcast layer.

---

## 33–39. Current Checkpoint, Remaining Tasks & Exact Codex Continuation Instructions

**Current Checkpoint:** On 10 December, the Pi and Realme established a new explicitly confirmed bond. Physical GATT G1–G9, production A1–A6, 10 backend restarts, 10 adapter toggles, a physical Pi reboot, and the 30-minute mixed soak were verified. The historical initial-pairing SMP `0x0b` was not reproduced and remains unresolved.

**Continuation:** Complete the remaining Pi endurance checks using the working bond. If the pairing issue recurs, preserve an HCI capture, inspect ATT/SMP direction and pairing-agent evidence, and collect only bond-section presence. The original capture was unavailable in the accessible Pi paths. A future fresh-pairing test can use a separate peer or an explicitly planned reset with evidence preserved.

### 2026-12-09 continuation — repository reconciliation and Pi access

- **Confirmed by repository inspection:** Dashboard `day7-pi-integration` at `62da051` had only the two untracked handoff files before this update. Android `visteon-development` at `eff5e6b0` was clean, with both debug APKs present. The Python and Android golden vector files matched byte-for-byte by SHA-256.
- **Confirmed by source inspection:** The dashboard retains the documented `0x0040..0x0049` GATT layout, `BluezDeviceAuthorizer`, `SendReply` wrapper, MTU-aware DeviceInfo reads, and `encrypt-notify` under `paired_or_allowlist`. Android retains stale CCCD handling for status `1/3/14` and established-session restart recovery.
- **Latest verified physical checkpoint:** The recorded WSL2 run remains the latest successful end-to-end result, with production `PING`/`GET_SYNC` and 10/10 backend restarts retaining the bond. The later Pi pairing failure at CCCD `0x0045` is user-reported. The reason for SMP `0x0b` remains unresolved.
- **Read-only access attempt:** Windows SSH could not resolve `raspberrypi`. The escalated SSH probe to `raspberrypi.local` failed during banner exchange with `Connection refused`. Windows ADB listed no devices. The Pi capture and bond metadata could not be inspected, and there was no new test execution or deployment. This milestone changed documentation only.
- **Resume point:** Restore SSH access or obtain the existing Pi capture's filtered ATT/SMP event summary, then establish packet direction and inspect bond-section presence and pairing-agent evidence before considering a one-time bond reset. Keep bond keys and raw capture payloads out of the project record. Physical Pi acceptance and endurance checks remain pending.

### 2026-12-09 continuation — Raspberry Pi physical GATT pass

- **Live inspection:** SSH and Realme USB ADB worked. The Pi ran Linux `6.18.65+rpt-rpi-v8` (aarch64), BlueZ `5.82-1.1+rpt2`, and the onboard Broadcom BCM4345C0 with firmware patch build 0382. Its clean checkout at `62da051` matched local SHA-256 hashes for the GATT server, codec, and golden vectors. The adapter was dual-mode, alias `PI-CLUSTER`, pairable and discoverable, with the Realme already paired, bonded, and trusted on BlueZ and the Pi present in Android's bonded list.
- **Historical evidence:** The original `/tmp/visteon-pi-day7a4.btsnoop` and any replacement capture were absent from the inspected locations. The journal listed only the current boot and contained no matching SMP failure. The pre-existing BlueZ configuration differed from its saved original by `JustWorksRepairing = always`. The desktop panel was running, but the agent that handled the historical attempt and the direction of its SMP failure remain unknown. Protected on-disk bond metadata was outside the SSH user's direct read access. Existing bonds were retained.
- **Startup and physical test:** No system service was installed and no backend was listening. Started a temporary, loopback-only user service from the existing checkout and environment. Pi acceptance checks A1–A3 passed. Android G1 timed out after 6 seconds when using the direct-address shortcut. A scan-by-service rerun with a 16-second connection timeout passed G1–G9, including CCCD status 0, MTU 247, 162-byte DeviceInfo, telemetry and malformed-frame checks, command result, and one reconnect. The Pi returned an acknowledged GATT `PING` in 63.5 ms. The test changed no Bluetooth configuration, pairing state, source, or protocol settings.
- **WSL2 comparison:** The successful WSL2 run used Intel `8087:0aaa`, BlueZ 5.72 and an explicit `NoInputNoOutput` agent for initial bonding. This Pi run used an existing bond on Broadcom/BlueZ 5.82 and verified the same protected GATT path. Fresh Pi pairing and the historical cause remain unverified.
- **Production app:** The first post-instrumentation API check showed a subscribed backend session, but both commands timed out. A subsequent backend restart with the handset locked did not establish an authorized command session. After the handset was unlocked, the first remembered-device attempt failed. Refreshing the scan and reconnecting to the Pi produced a verified production session at MTU 517. Pi acceptance A1–A6 passed, with `PING` at 81.3 ms and `GET_SYNC` at 337.5 ms.
- **Acceptance runner correction:** The HTTP client and backend both used a five-second timeout, masking the backend's structured command error when the timers expired together. The runner now gives A5/A6 ten seconds to collect the response. A mocked HTTP check verified the command timeout, the unchanged five-second health timeout, and structured response parsing. The live A1–A6 pass used the runner already installed at `62da051`.
- **First Pi E1 runs:** The first run passed cycle 1 and stopped when cycle 2's immediate `PING` returned `TIMED_OUT`. Later probes passed both commands on that same session. The second run used bounded command retries and a 40-second subscription deadline. Cycles 1–7 passed, with cycle 2 requiring two retries. Cycle 8 missed the deadline; Android logged GATT status 133 and subsequently connected with status 0. A follow-up then passed A1–A6 (`PING` 146.7 ms, `GET_SYNC` 331.5 ms) without touching the handset or bond. The Pi logs also showed generic telemetry `ValidationError` messages. Their field, payload type, and relationship to reconnection are unverified.
- **Adapter-off defect and fix:** The first E2 attempt powered the Pi adapter off. BlueZ reported `Device1.Connected=false`, but the backend still showed an authorized and subscribed session. The original handler lacked D-Bus match subscriptions for broadcast signals. The backend now subscribes to `Device1` property changes and removals from the registered BlueZ owner, filters events to its adapter, and resets media to the model's supported `none` state on disconnect. A real D-Bus IPC regression test delivered both signals and verified session and subscription cleanup. The full Pi backend suite passed with 39 tests in a private D-Bus session, separate from the physical test.
- **Patched physical follow-up:** Ran the backend and updated runner from an isolated Pi test directory using the existing virtual environment and configuration. A1–A6 passed (`PING` 665.3 ms, `GET_SYNC` 1801.3 ms). E2 then cleared readiness when power went off. After power-on, the adapter advertised and authorized telemetry returned at MTU 517, but `notify_subscribed` remained false past 75 seconds. BlueZ 5.82 retains bonded CCCD state on disconnect and can accept a same-value write without invoking `StartNotify`. The Android app previously wrote only the enable value. The Android change stages a disable followed by enable using the existing GATT queue, with readiness after the successful enable and the existing stale-cache recovery for either write. A capture is needed to verify the observed failure on the wire. [BlueZ 5.82 GATT database source](https://raw.githubusercontent.com/bluez/bluez/5.82/src/gatt-database.c)
- **Pi E1 with the patched backend and original APK:** 10/10 consecutive backend restarts recovered automatically. Every cycle retained the bond and passed both commands on the first probe after the backend reported the subscription. End-to-end recovery took 6.6–47.5 seconds against a 75-second subscription deadline.
- **Targeted HCI capture with the original APK:** The user authorized a short Pi-side capture, retained locally with mode 0600. In the captured adapter-toggle reproduction, the patched backend showed authorization and subscription both false during power-off. After power-on, the central wrote `0100` to CCCD `0x0045`, and the Pi returned an ATT Write Response. At MTU 517, telemetry authorization was true and the command subscription remained false. No SMP Pairing Failed event appeared in the reviewed capture. This confirms a separate reconnect failure, with the prior `0x0b` fresh-pairing issue still unresolved.
- **Android build:** `:app:testDebugUnitTest` and `:app:assembleDebug` passed using the installed Android Studio JDK and existing Gradle cache. The first default-shell build could not fetch the wrapper distribution in the sandbox. This change affects only the CCCD write sequence and leaves the wire protocol and encryption policy intact.
- **Pi E2 with both fixes:** Installed the rebuilt APK in place over ADB. Its first connection attempts failed while the Pi had zero advertising instances. Restarting the test service on port 8000 then hit an unrelated `pi-cluster` listener, so the patched backend moved to loopback port 8001 without stopping the other process. After an Android retry, baseline `PING`/`GET_SYNC` passed. Adapter-toggle cycles 1–4 cleared both backend session flags while off, retained the bond, and recovered both commands in 5.4–18.5 seconds. Cycle 5 missed the 75-second deadline. Pi advertising was active, but BlueZ no longer listed the Realme's identity as bonded, and Android no longer listed the Pi in its bonded devices. No deliberate bond removal occurred. The mechanism of bond loss and the fifth cycle's SMP outcome need fresh capture evidence. E2 remains incomplete.
- **Pairing failure after E2:** Android logged Secure Connections DHKey computation, `PAIRING_FAILED_EVT`, `btif_dm_remove_ble_bonding_keys`, and `BOND_BONDING => BOND_NONE` at 14:27:03 IST during a subsequent automatic attempt. The Android log does not establish SMP reason or packet direction. Neither preserved Pi-side capture overlaps that event. The user subsequently reported disconnecting the phone over Bluetooth. The Pi rebooted at 14:27:04 IST, and the temporary patched user service stopped with that boot. SSH verified the same Pi via `10.0.5.148` using the configured hostname key when mDNS resolution stopped working. The two Pi-side captures remain private, and the checked-out Pi repository is clean. No deliberate bond reset or BlueZ configuration change was performed.
- **Resume point:** The Android diagnostic APK is installed and the tested patched backend remains staged on the Pi. Resume with the user ready to reconnect, a new privileged Pi HCI capture already running, and the staged service on loopback port 8001. Collect pairing reason and direction, then confirm encrypted GATT and repeat E2 before E3. The available snapshots had no active route or artwork, so E3 still needs that workload plus its 30-minute capture.
- **User clarification:** The user manually disconnected the Bluetooth connection and did not report choosing Forget or Unpair. The timing relative to cycle 5 is unknown. Cycle 5 is inconclusive as an unattended endurance result because a manual disconnect may have overlapped it. The subsequent Android pairing log still lacks a wire-level failure reason.
- **Android debug APK rebuild and verification:** Repackaged the Android working tree at `eff5e6b0`, including the local CCCD disable–enable change. Gradle completed successfully and all 94 JVM unit tests passed. Android SDK signature verification passed, and inspection of the packaged DEX confirmed the CCCD disable and enable operations. The artifact is `D:\Projects\maplibre-navigation-android\app\build\outputs\apk\debug\app-debug.apk`. This milestone verified the build and package without a new device installation or physical BLE run.

### 2026-12-09 continuation — IPv6 SSH and post-reboot GATT registration

- **Access and artifact:** On the iPhone hotspot, verified SSH using `ssh -6` and the existing hostname key for `raspberrypi.local`. The Pi checkout remained at `62da051`; the staged GATT server and acceptance runner matched local SHA-256 hashes. The latest compiled Android debug APK installed successfully in place over USB ADB. Neither peer listed the other as bonded. The app was left closed while the privileged Pi capture was being prepared.
- **Service restoration:** Restarted the staged backend on Pi loopback port 8001 with the existing virtual environment and configuration. The separate `pi-cluster` service continued listening on port 8000. The Visteon HTTP API came up, but BlueZ rejected all three GATT registration attempts at the existing base handle `0x0040` with `Failed to create entry in database`. BlueZ reported `Failed to add service`; the adapter remained powered with zero advertising instances.
- **New configuration evidence:** A BlueZ systemd override written after the previous test runs adds `bluetoothd -E`. The current adapter exposes additional experimental GATT audio services. An occupied handle range is a suspected explanation, pending a comparison with the stock daemon command. Requested a privileged, runtime-only override to test registration with the stock command while preserving the saved override, bond files, security policy, and GATT layout.
- **Recovery verified:** The user applied a runtime-only systemd override and restarted Bluetooth using the stock daemon command. Restarted the staged Visteon backend. A1–A3 passed and one advertisement instance became active with the existing GATT layout. The runtime override expires on reboot. No exact conflicting ATT allocation was captured.
- **Fresh pairing capture:** With the latest APK, the phone wrote `0000` to encrypted CCCD `0x0045`. The Pi responded with ATT `0x0f`, then replied to a pairing request with `NoInputNoOutput`. The Pi-side capture showed a BlueZ management confirmation negative reply followed by a Pi-to-phone SMP `Numeric comparison failed (0x0c)`. This is distinct from the historical reported `0x0b`. GATT advertising was up, but this attempt did not establish a bond or command session.
- **Next checkpoint:** Repeat fresh pairing under an active HCI capture with a temporary numeric-comparison agent. The agent had not started when `raspberrypi.local` stopped resolving on repeated IPv6 SSH attempts. Windows remained connected to Wi-Fi and USB ADB still saw the Realme. Resume after IPv6 hostname access is restored. No equivalent IPv4 connection was used.

### 2026-12-09 continuation — explicit pairing confirmation and persistent deployment preparation

- **Access was intermittent:** The user's IPv6 SSH check passed. The first session-side probe then timed out on port 22 and following probes failed to resolve `raspberrypi.local`. USB ADB still detected the Realme. Requested a new privileged HCI capture, but did not initiate another pairing attempt or accept any request without verified Pi access and explicit user confirmation.
- **Persistent configuration prepared:** Added systemd drop-ins for the stock BlueZ invocation and Visteon on loopback port 8001, with startup ordered after Bluetooth. The original port 8000 base unit is preserved for standalone deployments. An isolated WSL systemd fixture passed unit verification and boot enablement. Updated the deployment guide to use a temporary `DisplayYesNo` agent over SSH with explicit six-digit comparison. The drop-ins have not been installed or reboot-tested on the Pi. A4–A6, post-reboot bond retention, and automatic reconnection need live verification after access returns. The original SMP `0x0b` remains unresolved.

### 2026-12-10 continuation — Ethernet IPv4, persistent service, and pairing deadline

- **Physical access:** Verified host-key-checked SSH to `raspi@10.0.5.148` and USB ADB. Confirmed physical Raspberry Pi 4B Rev 1.5, Debian 13, aarch64 kernel `6.18.65+rpt-rpi-v8`, BlueZ `5.82-1.1+rpt2`, and Broadcom BCM4345C0 firmware patch build 0382. The boot restored the old experimental BlueZ invocation. Both GATT managers existed, there were zero advertising instances, and neither side listed the other as bonded. The Pi checkout was clean at `62da051` and the validated patches remained staged.
- **Deployment:** Backed up the affected files under `/home/raspi/.cache/visteon-deploy-backup.O8F9Ji`. Installed the validated backend and persistent BlueZ and Visteon systemd units. Started stock BlueZ and enabled Visteon on loopback port 8001. GATT registered and advertised at the existing handles. The `pi-cluster` PID on port 8000 remained unchanged during installation. Post-install reboot verification remains pending.
- **Captured secure pairing:** Started an SSH-independent mode-0600 Pi HCI capture and timestamped Android logcat. A temporary `DisplayYesNo` Pi agent registered before the production app connection. The trace showed ATT `0x0f`, SMP `KeyboardDisplay` / `DisplayYesNo` with Secure Connections and MITM requested, and a handset DHKey Check. The user explicitly approved matching codes. Android's GATT client disconnected about five seconds after the initial descriptor write while confirmation was pending. BlueZ later cancelled confirmation and Android returned to `BOND_NONE`. No `0x0b` or `0x0c` was recorded for this attempt.
- **Android correction:** Give the first protected CCCD write against an unbonded peer a 30-second SMP window plus the normal 5-second GATT budget. Bonded CCCD writes and other operations retain the normal deadline. Added a queue regression test that covers a pairing write completing after the normal deadline and the following operation using the default timeout. Physical retest and historical `0x0b` diagnosis are pending.
- **Fresh encrypted pairing passed:** Installed the signed APK after 95 Android JVM tests passed. In a fresh mode-0600 capture, both peers requested Secure Connections and MITM protection. The user explicitly confirmed the matching comparison code. The Pi returned its DHKey Check about 20 seconds after the first protected CCCD write, after which BlueZ reported `Paired: yes` and `Bonded: yes`. The capture showed the retried disable write followed by enable at `0x0045`. Production acceptance passed A1–A6 at MTU 517, with `PING` 86.9 ms and `GET_SYNC` 678.6 ms. The temporary agent was stopped before endurance testing. This successful attempt did not establish the cause of the historical `0x0b`.
- **Endurance and media diagnostics:** The first restart briefly subscribed then disconnected again before the immediate probes. Android automatically re-established the bonded session. A new bounded run measured recovery only after both commands passed and completed E1 10/10. Separately replayed captured telemetry privately and reproduced `media_state` validation failure on `playback_state`: the mapper emitted `idle` for a value constrained to `none` and the active playback states. Corrected the mapper and added three BLE regressions for inactive, permission-denied, and unknown states. All 42 tests passed in the staged Pi backend under a private D-Bus session.
- **Adapter endurance:** The same run completed E2 10/10. Each power-off cleared authorization and subscription, and each power-on restored the existing bond and both production commands. End-to-end recovery ranged from 7.1 to 24.8 seconds for E1 and 4.9 to 19.2 seconds for E2. The no-agent tests used the signed Android build with the pairing deadline fix and the persistent backend, before deploying the separate idle-media mapping change.
- **Reboot verified:** Deployed the tested media mapper fix, then performed a captured physical Pi reboot. The kernel boot ID changed. Bluetooth and Visteon started automatically; Visteon advertised and served loopback port 8001 while `pi-cluster` resumed port 8000. The phone retained the bond and both encrypted commands recovered without manual input in 29.4 seconds from the reboot request. Post-reboot A1–A6 passed with `PING` 183.4 ms and `GET_SYNC` 830.0 ms.
- **Independent and app lifecycle checks:** Force-stopping the Android app cleared the authorized backend session. The next independent instrumentation run passed G1–G7 and G9, but G8 could not receive its command. That independent APK still writes only the CCCD enable value, so the existing BlueZ configuration retained from the production session can suppress the `StartNotify` callback. Repeating G8 from a newly registered backend requires sudo again after reboot. The production commands had already passed independently of this instrumentation fixture.
- **Independent retest and relaunch passed:** Restarted the persistent backend with the production app stopped, which provided freshly registered GATT attributes. The raw Android client passed G1–G9 including a 101.3 ms encrypted `PING`. Relaunching the production app alone did not auto-connect after force-stop. Selecting the remembered Pi without a new scan or pairing restored A1–A6, with `PING` 91.4 ms and `GET_SYNC` 289.2 ms. The one-time boot capture was disabled for future boots and left active for the soak.
- **Verified build and commits:** Dashboard backend and deployment `148e5ba`, media mapping `d3203d1`, Android BLE `8e5f2531`. The deployed backend source hashes match the local committed files. All 42 tests passed on the final physical Pi deployment under a private D-Bus session. The signed Android APK at `D:\Projects\maplibre-navigation-android\app\build\outputs\apk\debug\app-debug.apk` passed all 95 JVM tests. The APK installed on the Realme matched SHA-256 `D816442F38498272247D88B59FBB60851A7AF0E9A698C01E6D40187C1F5E80E2`. The Android and backend golden vectors matched byte-for-byte.
- **Mixed soak passed:** Ran for 1800.24 seconds with an active navigation route and media workload. All 882 health samples showed a command-ready session. All 60 `PING` probes (87.7–331.9 ms) and all 60 `GET_SYNC` probes (272.3–677.7 ms) succeeded. The route was available in 60/60 samples, and artwork was available in 42/60. The private HCI capture contained 120 command notifications and 120 results, 65 route end messages, 45 completed artwork transfers verified by replay, and 2,775,164 bytes of telemetry ATT values (1,542 bytes/s over the timed interval). Artwork transfers were also cancelled during changing media and resync activity. The final backend journal had no repeat of the idle-media `ValidationError`.
- **Final-build confirmation after the soak:** With the media fix deployed and both workloads still active, ran a fresh protected HCI capture and repeated E1 and E2. E1 passed 10/10 with end-to-end recovery in 7.282–23.900 seconds, `PING` 101.7–489.8 ms, and `GET_SYNC` 396.3–1126.9 ms. E2 passed 10/10 with recovery in 5.145–13.105 seconds, `PING` 67.0–273.0 ms, and `GET_SYNC` 296.6–783.0 ms. All cycles retained the bond and both command probes passed without retries once the session came up. The one-time boot capture unit, final monitor, and Android log collector were cleaned up. Private captures remain, and Visteon and `pi-cluster` are running on their intended ports.
- **Completion decision:** The tested physical Pi deployment passed fresh secure pairing, independent and production acceptance, both endurance suites, reboot recovery, and the mixed soak. The original `0x0b` remains an unresolved historical failure because its capture is missing and the code was not reproduced. Current acceptance does not close that investigation.


---

## Day 7A.5.1 Checkpoint (2026-12-10)
- **Tags Preserved:** `day7a4-ble-validated` on both repos (`f31581e` dashboard, `8e5f2531` Android).
- **M1–M10 Manual Acceptance:** M1–M2 PASS, M3 unassisted FAIL (SMP `0x0c`) / assisted PASS, M4 initial FAIL / reconnect PASS, M5 PASS, M6 PARTIAL, M7 auto FAIL / manual PASS, M8–M10 PASS; `ble_acceptance_suite.py` 4 BLOCKED (`G0`, `E1`, `E2`, `E3`).
- **Day 7A.5.1 Fixes:** Added backend `_send_readiness_ping` on `dev_info` + Android `verifyCommandChannelReady` (`allowDuringProbe` scoped to `waitingForCommandChannelProbe`) before `READY`; fixed `STATE_TURNING_OFF`/`STATE_OFF` clobbering `pendingAdapterOnReconnectAddress`; guarded auto-reconnect with `BOND_BONDED`; updated `IndependentBleGattInstrumentationTest` `G5` to `0000`→`0100`.
- **Verification:** Backend `42 passed` (WSL2 `dbus-run-session`) / `39 passed, 3 skipped` (Windows); Android `97` unit tests passed; installed `app-debug.apk` SHA-256 `9A4B3DCF774BE44B396788E30F2223F26243C93468E8A1CE5615DB19B1411BF2`. Physical R1 functional PASS (latency pending assessment), R2 PASS; R3 & R4 deferred to Day 7A.5.2/7A.5.3; `IndependentBleGattInstrumentationTest` BLOCKED (`G1`).
- **Next (Day 7A.5.2):** Persistent `DisplayYesNo` BlueZ `Agent1` + dashboard numeric confirmation, and M6 artwork transfer reliability (`VisteonCommCoordinator.mediaCoalesceJob` / `startArtworkTransfer`).
