# Visteon BLE Subsystem Engineering Audit & Physical Acceptance (Day 7A.4)

## 1. Upstream & Specification Verification Summary
- **BlueZ `GattCharacteristic1.Handle` (`src/gatt-database.c`):** `database_add_chrc()` -> `gatt_db_service_insert_characteristic()` uses `GattCharacteristic1.Handle` as the **characteristic VALUE handle**, automatically placing the Characteristic Declaration (`0x2803`) at `value_handle - 1` and any auto-generated CCCD (`0x2902`) at `value_handle + 1`.
  - Verified ATT layout for `base_handle = 0x0040`:
    - `0x0040`: Service declaration (`GattService1`)
    - `0x0041`: Telemetry declaration (`0x2803`) / `0x0042`: Telemetry value
    - `0x0043`: Command Notify declaration / `0x0044`: Command Notify value / `0x0045`: BlueZ CCCD (`0x2902`)
    - `0x0046`: Command Result declaration / `0x0047`: Command Result value
    - `0x0048`: Device Info declaration / `0x0049`: Device Info value
- **`LEAdvertisement1.TxPower` (`doc/advertising-api.txt`):** Optional server property probed by BlueZ; modern BlueZ uses `Includes: ["tx-power"]` rather than a fabricated server `TxPower`.
- **`dbus-next` 0.2.3 `MessageBus._make_method_handler.done` & `DBusError`:**
  - Verified against `dbus-next 0.2.3` (`dbus_next/aio/message_bus.py` & `dbus_next/message_bus.py`): `BaseMessageBus._send_reply.<locals>.SendReply.__exit__` calls `self._exit(exc_type, exc_value, tb)` **without** returning `True`. Consequently, wrapping exceptions in `DBusError` inside an `async def` `@method()` sends the D-Bus error reply AND leaks `DBusError` out of `done(fut)` into asyncio's `loop.call_exception_handler()`.
  - `BluezBleTransport.create_message_bus()` wraps `send_reply` via `_SendReplyProxy` so `__exit__` returns `True` when an exception was handled and sent, eliminating event-loop traceback flooding while preserving exact D-Bus `InvalidOffset` / `NotAuthorized` / `Failed` replies.

---

## 2. Notification Security Verification (BlueZ 5.72 & 5.82)
- **`encrypt-notify` Semantics (`doc/gatt-api.txt` & `src/gatt-database.c`):** `encrypt-notify` is a server-only characteristic flag in `org.bluez.GattCharacteristic1.Flags` that configures the auto-generated CCCD (`0x2902`, handle `0x0045`) with ATT write-encryption permissions (`BT_ATT_PERM_WRITE_ENCRYPT` + `BT_ATT_PERM_WRITE`), blocking unencrypted centrals from enabling notifications.
- **Exported vs ObjectManager `Flags` Consistency:** Under `paired_or_allowlist`, both `CommandNotifyChar.Flags` and `ObjectManager.GetManagedObjects()` export `["encrypt-notify"]` (and `["notify"]` under `open_lab`). Verified via real D-Bus IPC in `backend/tests/test_dbus_integration.py`.
- **Link Encryption vs Application Authorization:** `encrypt-notify` enforces **LE link encryption** at the ATT/BlueZ layer (any bonded/encrypted peer on the adapter can write the CCCD), whereas **application authorization** (`BluezDeviceAuthorizer` + `BleSessionController.session_authorized`) gates `WriteValue` and `BleSessionController.send_command()`.
- **Simultaneous-Subscriber Security Limitation:** BlueZ `GattCharacteristic1.StartNotify()` passes **no `device` object path argument**, and `PropertiesChanged({"Value": payload})` broadcasts notifications to all subscribed centrals. If two bonded/encrypted centrals were simultaneously connected and subscribed to `0x0045`, BlueZ would deliver `CommandNotifyChar` notifications to both encrypted subscribers; BlueZ `StartNotify()`/`Value` alone does not provide per-device notification isolation.

---

## 3. Consolidated Defect Register

| ID | Severity | Component | Root Cause | Classification | Correction & Evidence |
| --- | --- | --- | --- | --- | --- |
| D-01 | Critical | `ble_gatt_server.py` | `WriteValue` omitted `paired_or_trusted` from BlueZ `Device1` | Confirmed Correction | Added `BluezDeviceAuthorizer` (`get_proxy_object` + `Device1` properties + RPA/bonded identity + `Blocked` check + 10s cache + invalidation). |
| D-02 | Critical | `ble_gatt_server.py` | `DeviceInfoReadChar` returned `252` B while Android Client RX MTU was `247` (`246` B max) | Confirmed Correction | Reduced bootstrap `encode_pi_device_info` to `162` B + added `read_device_info_slice(offset, mtu)` for long-read & MTU slicing. |
| D-03 | Critical | `ble_gatt_server.py` | Assumed `GattCharacteristic1.Handle` was declaration handle instead of value handle | Confirmed Correction | Corrected `allocate_gatt_handles(0x0040)` to supply value handles (`0x0042`, `0x0044`, `0x0047`, `0x0049`), occupying `0x0040..0x0049`. |
| D-04 | High | `VisteonBleManager.kt` | `readDeviceInfo` failure (`status=133`) left Android stuck in `DISCOVERING` | Confirmed Correction | Added `BleGattRecoveryPolicy.resolveDeviceInfoReadOutcome` (1 retry on generic read error, `attemptGattCacheRecovery` on `status=1`, `handleUnexpectedDisconnect` on exhaustion). |
| D-05 | High | `VisteonBleManager.kt` | `discoverServicesStep` & `writeCccd` timeouts/immediate failures could hang in `DISCOVERING` | Confirmed Correction | Added `onDone(false)` disconnect transitions guarded by `activeGatt` & `manualDisconnectRequested`. |
| D-06 | Medium | `state_manager.py` | `MEDIA_SEEK` read `pos_ms` while frontend/WS sends `position_ms` | Confirmed Correction | `args.get("pos_ms", args.get("position_ms", 0))` in `CockpitStateManager.handle_command`. |
| D-07 | Medium | `ble_gatt_server.py` | `cmd_res` ignored embedded `dev_info`/`nav`/`media` payloads | Confirmed Correction | `handle_command_result_write` now reconciles embedded `dev_info`, `nav`, and `media` patches. |
| D-08 | Medium | `ble_gatt_server.py` | `CommandNotifyChar` used `["notify"]` even under `paired_or_allowlist` | Confirmed Correction | Uses `["encrypt-notify"]` when `auth_policy == "paired_or_allowlist"`. |
| D-09 | Low | `ble_gatt_server.py` | BlueZ probes optional `LEAdvertisement1.TxPower` | Accepted Limitation | Harmless optional property probe; advertising succeeds; no fake TxPower invented. |
| D-10 | Medium | `ble_gatt_server.py` | `dbus-next 0.2.3` `SendReply.__exit__` omits `return True`, leaking `DBusError` into `loop.call_exception_handler()` | Confirmed Correction | Added `BluezBleTransport.create_message_bus()` (`_SendReplyProxy`) and verified via real D-Bus IPC in `test_dbus_integration.py`. |

---

## 4. Test Coverage Matrix (Unit vs Integration vs Instrumentation vs Physical)

| Layer | Scope | Implementation | Execution Environment |
| --- | --- | --- | --- |
| **Unit / Shared Golden Vectors** | UUIDs, MTU 23/185/247/517, single & multi-chunk exact bytes, out-of-order, malformed headers, duplicate/conflicting chunks, interleaved rollover (`65534..2`), 1024 B boundary, 5000 ms expiration | Canonical `shared/protocol/ble_golden_vectors.json` + `backend/tests/test_ble_cross_platform.py` + `BleCrossPlatformGoldenTest.kt` (with byte-for-byte sync assertion) | Windows/Linux `pytest` + JVM `./gradlew :app:testDebugUnitTest` |
| **Unit / Mocked BlueZ** | Handle layout, registration retries & cleanup, authorization caching & invalidation, `cmd_res` reconciliation | `backend/tests/test_day7a4_ble_auth.py`, `backend/tests/test_ble_gatt.py` | Windows/Linux `pytest` |
| **Actual D-Bus Integration** | Real `dbus-next` `MessageBus` IPC over `dbus-run-session`: XML signatures, `Properties.GetAll()` vs `ObjectManager`, `Flags`, `ReadValue`, `WriteValue`, `InvalidOffset`/`NotAuthorized`/`Failed`, and `_make_method_handler.done` leak prevention | `backend/tests/test_dbus_integration.py` | Linux / WSL2 `dbus-run-session -- pytest tests/test_dbus_integration.py` |
| **Independent Android Instrumentation** | Direct `android.bluetooth.BluetoothGatt` client (no `VisteonBleManager`/`VisteonCommCoordinator`): scan/connect, MTU, discovery, independent Device Info read, CCCD, valid telemetry, malformed packet, cmd notify/result, reconnect cycles | `app/src/androidTest/.../IndependentBleGattInstrumentationTest.kt` (`app-debug-androidTest.apk`) | Realme Narzo 30 via `adb shell am instrument` against WSL2/Pi BlueZ |
| **Physical Acceptance Runner** | Coordinates backend/BlueZ checks (`A1`-`A6`), independent Android instrumentation (`G1`-`G9`), and endurance status (`E1`-`E3`), producing JSON + human summary and exit code `0`/`1`/`2` | `scripts/ble_acceptance_suite.py` | WSL2 / Pi + Realme Narzo 30 |

---

## 5. Exact Execution Commands

### Windows (Backend Unit + Android Unit & Instrumentation APK Build)
```powershell
cd D:\Projects\visteon-cockpit-display\backend
python -m pytest tests -q

cd D:\Projects\maplibre-navigation-android
.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest
```

### WSL2 (Actual D-Bus Integration Tests)
```bash
cd /mnt/d/Projects/visteon-cockpit-display/backend
dbus-run-session -- /home/samhita010304/.venvs/visteon-wsl/bin/python -m pytest tests/test_dbus_integration.py -v
```

### Physical Acceptance (WSL2 Peripheral + Windows ADB + Realme Narzo 30)
```bash
# In WSL2 (with USB/IP Intel 8087:0aaa attached and VISTEON_BLE_AUTH_POLICY=paired_or_allowlist):
sudo btmon -w visteon_ble_capture.btsnoop
python3 scripts/ble_acceptance_suite.py http://127.0.0.1:8000 --json-out ble_acceptance_report.json
```
```powershell
# On Windows (install debug + androidTest APKs and run independent GATT instrumentation):
adb install -r D:\Projects\maplibre-navigation-android\app\build\outputs\apk\debug\app-debug.apk
adb install -r D:\Projects\maplibre-navigation-android\app\build\outputs\apk\androidTest\debug\app-debug-androidTest.apk
python D:\Projects\visteon-cockpit-display\scripts\ble_acceptance_suite.py http://127.0.0.1:8000 --run-android-client --cycles 1 --json-out ble_acceptance_report.json
```

---

## 6. Physical Acceptance Results (WSL2 BlueZ 5.72 + Realme Narzo 30)

### Independent Android GATT Instrumentation (`IndependentBleGattInstrumentationTest`)
- `G1 Scan and Connect`: **PASS** (`78:2B:46:E1:E5:DC`, 1384 ms)
- `G2 MTU Negotiation`: **PASS** (`mtu=517`, 113 ms)
- `G3 GATT Service Discovery`: **PASS** (all 4 Visteon characteristics + CCCD `0x0045` discovered, 8 ms)
- `G4 Device Info Read`: **PASS** (`bytes=163 device_id=Visteon-WSL proto_v=1`, 236 ms)
- `G5 CCCD Subscription`: **PASS** (`CCCD enabled (status=0)`, 195 ms)
- `G6 Valid Telemetry Write`: **PASS** (`len=64 status=0`, 195 ms)
- `G7 Malformed Packet Rejection`: **PASS** (242 ms; malformed frame rejected by backend session without state mutation)
- `G8 Command Notify & Result Write`: **BLOCKED** in standalone instrumentation (no external command triggered during 3000 ms window; verified in production session below)
- `G9 Disconnect & Reconnect Cycles`: **PASS** (`cycles=1`, 51 ms)

### Production App Live Session (`VisteonMainActivity` -> `DESKTOP-AHUEPIJ`)
- `A1 Backend /api/health`: **PASS** (`source_mode=live`)
- `A2 BlueZ GATT & Advertising active`: **PASS** (`running=True, advertising=True`)
- `A4 Backend active BLE session state`: **PASS** (`notify_subscribed=True, mtu=517`)
- `A5 Backend BLE PING`: **PASS** (`rtt_ms=109.2`)
- `A6 Backend BLE GET_SYNC`: **PASS** (`rtt_ms=331.6`)

### 10 Backend Restart / Reconnect Cycles (Bond Retained)
All **10/10** consecutive backend stop/start cycles auto-reconnected from the production Android app without touching the phone or removing the Bluetooth bond:
- Cycles 1–10: `connected=true`, `bonded_retained=true`, `mtu=517`, `ping_ok=true` (99.8–478.5 ms), `sync_ok=true` (284.6–584.5 ms), cycle elapsed 9.56–19.50 s.

---

## 7. Raspberry Pi Pairing Agent Requirements & Outstanding Hardware Tests

- **Pairing Agent Requirement:** Initial pairing with `encrypt-notify` requires `bluetoothctl pairable on` and an active BlueZ agent (`DisplayYesNo` or `NoInputNoOutput` for headless setup). Once bonded, subsequent reconnections encrypt automatically using the stored LTK/IRK without an interactive agent. See `docs/FINAL_DEPLOYMENT_GUIDE.md` Section 11.
- **Pi checkpoint (2026-12-09):** The reported Pi trace reaches encrypted CCCD `0x0045`, receives ATT `Insufficient Encryption (0x0f)`, and then shows SMP `DHKey check failed (0x0b)` before the Android CCCD write times out. The Windows SSH probe to `raspberrypi.local` failed with `Connection refused`, and Windows ADB listed no handset. Review the existing Pi capture for the direction of the SMP failure and check pairing-agent evidence and bond-section presence before resetting the bond. See the continuation entry in `PROJECT_CONTEXT.md`.
- **Physical Pi follow-up (2026-12-09):** After SSH and ADB became available, the existing Pi/Realme bond passed G1–G9 through the protected CCCD, with MTU 247 and a 63.5 ms acknowledged `PING`. A 6-second direct-address attempt timed out at G1. Scanning by service with a 16-second connection timeout connected in 4.1 seconds. The historical capture was absent from the inspected locations, and the current journal did not cover the failure. The Pi had `JustWorksRepairing = always` before this investigation. The cause of the historical SMP failure and fresh-pairing behavior remain unverified. The successful run preserved the bond and the deployed configuration.
- **Production Pi session:** After the app refreshed its Bluetooth scan and connected to the remembered Pi, A1–A6 passed. The session negotiated MTU 517, `PING` returned in 81.3 ms, and `GET_SYNC` returned in 337.5 ms. An earlier post-instrumentation check showed a subscribed backend session with no command response. The acceptance runner's command HTTP timeout was increased to ten seconds so the backend can return its own five-second command error.
- **Pi E1 attempts:** An immediate `PING` timeout stopped the first run at cycle 2. The retry-aware run passed cycles 1–7 and missed the 40-second reconnect deadline in cycle 8. Android logged status 133 before recovering with status 0. A follow-up passed both commands without manual reconnection or bond removal.
- **Pi E2 defect:** Switching off the Pi adapter initially left stale backend authorization and notification state even after BlueZ reported the phone disconnected. Added D-Bus subscriptions for the existing BlueZ `Device1` change/removal handler and corrected the cleared media state. The new real D-Bus IPC regression test passed as part of the 39-test Pi backend suite.
- **Pi E2 follow-up:** With the patched backend, the off-state check passed and after power-on, the Pi advertised and accepted authorized telemetry. Command subscription stayed false past 75 seconds. BlueZ 5.82 can acknowledge an unchanged bonded CCCD value without calling `StartNotify`. The Android change explicitly resets and enables the encrypted CCCD before marking the session ready. [BlueZ 5.82 GATT database source](https://raw.githubusercontent.com/bluez/bluez/5.82/src/gatt-database.c)
- **Pi E1 with patched backend:** 10/10 restart cycles retained the existing bond and recovered both production commands without user interaction. End-to-end recovery took 6.6–47.5 seconds. This run used the original Android APK.
- **Pi HCI reproduction:** After adapter power-on, the original APK sent `0100` to CCCD `0x0045` and received a Write Response. The authorized telemetry session returned while the backend still reported no command subscription. The reviewed capture contained no SMP Pairing Failed event. The revised Android CCCD sequence built successfully and passed JVM unit tests.
- **Pi E2 with both fixes:** Four consecutive adapter toggles recovered both production commands with the bond retained in 5.4–18.5 seconds. The fifth missed the 75-second deadline. The expected peer disappeared from the bonded-device lists on both systems, although the Pi was still advertising. No explicit bond removal was performed. The full E2 run and subsequent mixed soak remain pending.
- **Post-E2 pairing evidence:** Android logged Secure Connections DHKey computation, an SMP pairing failure event, and removal of local BLE bonding keys during a subsequent reconnect. Neither retained Pi capture overlaps this event, so the packet direction and SMP reason are unknown. The user disconnected Bluetooth, and a Pi reboot stopped the temporary test service. Run the next pairing attempt under an active Pi HCI capture and retain the current pairing evidence.
- **Manual disconnect clarification:** The user reported disconnecting Bluetooth. The timing relative to the fifth toggle is unknown, so cycle 5 is inconclusive as a measure of unattended recovery.
- **Post-reboot IPv6 continuation:** The experimental BlueZ invocation rejected Visteon GATT registration at `0x0040`; stock BlueZ under a runtime override restored registration and advertising (A1–A3). An active HCI capture of a fresh pairing attempt showed the protected CCCD first returning ATT `0x0f`, then a management confirmation negative reply and Pi-to-phone SMP `0x0c` (Numeric Comparison failed). The historical `0x0b` remains unresolved. The new run did not pass A4–A6.
- **Headless commissioning and co-host boot configuration:** Added deployment drop-ins for stock BlueZ and Visteon on loopback port 8001 alongside `pi-cluster` on port 8000. The deployment guide uses a temporary SSH pairing agent and explicit comparison of the code shown on both devices. The drop-ins passed offline systemd verification and enablement in WSL. Installation, reboot, and explicitly confirmed fresh pairing on the Pi are pending.
- **10 December physical Pi deployment:** Restored access over direct IPv4 Ethernet. Installed the backed-up, persistent stock BlueZ and Visteon units. Existing GATT registration and advertising returned on the fixed handle range. The `pi-cluster` process remained on port 8000 with the same PID. All 39 deployed backend regression tests passed on the Pi under private D-Bus IPC. Physical reboot and endurance remain pending.
- **10 December captured pairing attempt:** BlueZ advertised `DisplayYesNo` and requested numeric confirmation. The app's five-second protected-write timeout closed GATT while confirmation was pending. The phone sent a DHKey Check, BlueZ eventually cancelled confirmation, and the phone returned to `BOND_NONE`. This attempt contained neither the historical `0x0b` nor the earlier `0x0c`. The Android fix gives only the initial unbonded CCCD write a 35-second budget for SMP and the descriptor response.
- **10 December fresh paired acceptance:** The rebuilt Android APK passed 95 JVM tests. Under a fresh capture, explicit user confirmation completed Secure Connections with MITM requested by both peers. Both DHKey Check packets and the retried CCCD disable/enable writes were observed. BlueZ confirmed the bond and A1–A6 passed with `PING` 86.9 ms and `GET_SYNC` 678.6 ms. The historical `0x0b` remains unresolved.
- **10 December endurance:** With the temporary pairing agent stopped, E1 and E2 passed 10/10 each, retaining the bond and waiting for both commands before counting recovery. End-to-end recovery ranged from 7.1–24.8 seconds for backend restart and 4.9–19.2 seconds for adapter toggles. During each adapter-off phase the backend cleared authorization and subscription. The separate idle-media mapper fix was staged and regression-tested while these cycles ran.
- **10 December reboot:** After deploying the media fix, the real Pi booted into stock BlueZ and started the Bluetooth-dependent Visteon service on port 8001. The separate `pi-cluster` resumed port 8000. The Realme kept its bond, and production commands recovered automatically in 29.4 seconds from the reboot request. Post-reboot `PING` and `GET_SYNC` were 183.4 ms and 830.0 ms.
- **10 December independent acceptance:** G1–G9 passed on the final deployed backend after clean GATT registration, including an encrypted independent `PING` at 101.3 ms. An earlier instrumentation attempt did not reach G8 because it used the old single-write subscription against retained BlueZ CCCD state. The production app intentionally tested separately recovered after force-stop and relaunch once the remembered Pi was selected, without another scan or pairing.
- **10 December E3 mixed soak:** 1800.24 seconds on the physical Pi with zero unavailable samples out of 882, 60/60 successful `PING` probes at 87.7–331.9 ms, and 60/60 successful `GET_SYNC` probes at 272.3–677.7 ms. Route availability was 60/60 and artwork availability 42/60. The HCI capture contained 120 command notifications/results, 65 route end messages, and 45 replay-verified artwork completions. Telemetry ATT values totalled 2,775,164 bytes at about 1,542 bytes/s. The capture and Android logcat files remain private.
- **10 December final-build endurance:** Repeated E1 and E2 after deploying the idle-media mapper fix and completing the soak. Each suite passed 10/10 with no command retries after subscription and the bond retained. E1 recovered both commands in 7.282–23.900 seconds (`PING` 101.7–489.8 ms, `GET_SYNC` 396.3–1126.9 ms). E2 recovered both in 5.145–13.105 seconds (`PING` 67.0–273.0 ms, `GET_SYNC` 296.6–783.0 ms). The persistent Visteon backend and the separate `pi-cluster` listener remained active. The historical SMP `0x0b` remains open despite passing current physical acceptance.
- **Outstanding Hardware-Specific Acceptance Tests:**
  - `E2`: 10x Bluetooth adapter off/on toggle cycles without bond removal.
  - `E3`: 30-minute sustained mixed telemetry + route + artwork + command traffic soak with `btmon`.
  - Final physical acceptance run on Raspberry Pi 4 (Debian 13 / BlueZ 5.82).


---

## 8. Supervised Manual Acceptance (M1–M10) & Day 7A.5.1 Reliability Hardening (2026-12-10)

### 8.1 Supervised Manual Acceptance (M1–M10) Summary
- **M1 (Controlled Bond Removal):** **PASS** — bond removed cleanly on both Pi and Realme.
- **M2 (Manual Discovery):** **PASS** — `Visteon-Pi` discovered; however, remembered `AuthorizedDeviceStore` entry triggered automatic pairing/connection before user tapped Connect.
- **M3 (Fresh Secure Pairing):** **Unassisted FAIL** (SMP `0x0c` Numeric comparison failed without an active BlueZ agent); **Assisted PASS** with temporary `DisplayYesNo` agent and matching numeric-code confirmation.
- **M4 (Initial Command Readiness):** **Initial FAIL** (`notify_subscribed=false`, `NOTIFY_NOT_READY` on `PING`/`GET_SYNC` despite `0000`→`0100` CCCD writes); **PASS** after bonded reconnect.
- **M5 (Simulated Navigation Transfer):** **PASS** — live route, maneuver, and distance telemetry verified with `PING`/`GET_SYNC`.
- **M6 (Media Metadata & Artwork):** **PARTIAL** — track metadata and playback state verified; artwork `65e5aaabafb43fb2` was advertised in `media_state` without transfer frames before Spotify ad transition (`art=false`), and `/api/artwork/{id}` returned HTTP `401` without dashboard auth.
- **M7 (Phone Bluetooth OFF/ON):** **Automatic FAIL**; **Manual bonded reconnect PASS**.
- **M8 (App Close & Relaunch):** **PASS**.
- **M9 (Physical Pi Reboot Recovery):** **PASS**.
- **M10 (Mixed Navigation + Media):** **PASS**.
- **Acceptance Runner Blocked Tests (`ble_acceptance_suite.py` exit code `2` when `FAIL=0, BLOCKED=4`):** `G0` (Android instrumentation runner), `E1` (backend restart endurance), `E2` (Bluetooth adapter-toggle endurance), and `E3` (sustained soak) were reported **BLOCKED** (not executed in that standalone run).

### 8.2 Day 7A.5.1 Fixes Implemented
1. **Command-Channel Readiness Verification (M4):**
   - `backend/app/ble_gatt_server.py`: `BleSessionController` sends a single non-blocking `PING` (`_send_readiness_ping`) when `dev_info` arrives on an authorized, `notify_subscribed` session.
   - `VisteonBleManager.kt` + `BleGattRecoveryPolicy.kt`: `verifyCommandChannelReady(gatt)` sends `dev_info_probe` (`allowDuringProbe = true` scoped strictly to `waitingForCommandChannelProbe`) and requires a live encrypted command notification before transitioning to `READY`, escalating `RESUBSCRIBE_CCCD` → `RECONNECT_CLEAN` → `FAIL_DISCONNECT`.
2. **Phone Bluetooth OFF/ON Auto-Reconnect & Unbonded Guard (M7 / M2):**
   - `VisteonBleManager.kt`: `onBluetoothAdapterStateChanged` preserves `pendingAdapterOnReconnectAddress` across `STATE_TURNING_OFF` / `STATE_OFF` and duplicate broadcasts (unless `manualDisconnectRequested == true`), resuming bonded reconnection on `STATE_ON`. `shouldAutoReconnect` requires `bondState == BOND_BONDED`.
3. **Independent Instrumentation Update:**
   - `IndependentBleGattInstrumentationTest.kt`: updated `G5` to perform disable (`0000`) → enable (`0100`) CCCD subscription.

### 8.3 Day 7A.5.1 Verification & Deferred Items
- **Automated Suites:** Backend `42 passed` in WSL2 `dbus-run-session` (`39 passed, 3 skipped` on Windows); Android `:app:testDebugUnitTest` `97 passed, 0 failed, 0 skipped`; `:app:assembleDebug` + `:app:assembleDebugAndroidTest` succeeded (installed `app-debug.apk` SHA-256 `9A4B3DCF774BE44B396788E30F2223F26243C93468E8A1CE5615DB19B1411BF2`).
- **Physical Regression (Existing Bond):**
  - **Connected Sanity:** `PING` `78.2 ms`, `GET_SYNC` `337.9 ms`, `notify_subscribed: true`, `negotiated_mtu: 517`.
  - **R1 (Phone BT OFF/ON):** **Functional PASS** (`PING` `73.2 ms`, `GET_SYNC` `284.4 ms`, bond retained; reconnection latency measurement **pending assessment** — deferred to final integrated regression with larger/filtered logcat capture).
  - **R2 (Intentional Disconnect + BT Toggle):** **PASS** (remained disconnected, bond retained).
  - **Independent Instrumentation (`am instrument`):** **BLOCKED** (`G1: Target BLE peripheral not found`).
  - **R3 (Bond Removal & Remembered-Device Auto-Pair Guard) & R4 (Fresh Secure Pairing + Immediate Command Readiness):** **DEFERRED** to Day 7A.5.2/7A.5.3.

### 8.4 Day 7A.5.2 Investigation Findings (Prep Only)
- **Persistent `DisplayYesNo` BlueZ `Agent1`:** Unassisted pairing failed with SMP `0x0c` without an active agent. Next phase will register a persistent `org.bluez.Agent1` (`DisplayYesNo`) on D-Bus, surface numeric-code confirmation/rejection/timeout on the dashboard UI, and preserve `paired_or_allowlist`.
- **Artwork Reliability (M6):** `VisteonMediaManager` emits `art_id=null` followed ~42 ms later by `art_id` when artwork loads, while `VisteonCommCoordinator.mediaCoalesceJob` only calls `pushMediaToTransport` without triggering `startArtworkTransfer`, and ad transitions clear `art=false`. Next phase will address artwork coalescing/transfer triggering and authenticated `/api/artwork/{id}` verification.
