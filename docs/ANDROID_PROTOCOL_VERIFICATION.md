# Android Protocol Verification

**Source Repository:** `D:\Projects\maplibre-navigation-android` (read-only)  
**Verified Checkpoint:** `visteon-day6c-v0.10` (`0e026549`)  
**Authority Rule:** Production Kotlin serializers, command dispatchers, and transport implementations take precedence over prose documentation when conflicts exist.

---

## 1. Resolved Discrepancies

### 1.1 Supported Media & Call Commands
- **Discrepancy:**
  - `docs/VISTEON_BLUETOOTH_CLASSIC_PROTOCOL.md` (Section 3.2, lines 112–113) lists only `PING`, `GET_NAV`, `MUTE_NAV`, `UNMUTE_NAV`, `STOP_NAV` as supported and marks `MEDIA_PLAY/PAUSE/NEXT/PREV` as `UNSUPPORTED_COMMAND`, contradicting Section 6.2 (lines 217–227).
  - `docs/VISTEON_ESP32_BLE_PROTOCOL.md` (lines 61, 118–119) similarly lists `media_state` and `MEDIA_*` commands as reserved/unsupported.
- **Verified Production Code (`BleProtocolModels.kt:44-69`, `BleCommandDispatcher.kt:107-313`):**
  - **Supported Sync/Info:** `PING`, `GET_CAPABILITIES`, `GET_SYNC`
  - **Supported Navigation:** `GET_NAV`, `GET_ROUTE`, `GET_VEHICLE`, `MUTE_NAV`, `UNMUTE_NAV`, `STOP_NAV`
  - **Supported Media:** `MEDIA_GET_STATE`, `MEDIA_PLAY`, `MEDIA_PAUSE`, `MEDIA_NEXT`, `MEDIA_PREV`, `MEDIA_SEEK`, `MEDIA_VOLUME_UP`, `MEDIA_VOLUME_DOWN`, `MEDIA_SET_VOLUME`
  - **Unsupported Call Commands:** `CALL_ANSWER`, `CALL_DECLINE`, `CALL_END` are in `BleCommandName.RESERVED_CALL_COMMANDS` and always return `ok = false, code = "UNSUPPORTED_COMMAND"` in `BleCommandDispatcher.kt:294-302`.

### 1.2 Command Argument Schemas & Units
- `PING`: optional `args["t0"]` or `args["ts_ms"]` (echoed as `data.echo_t0`).
- `MEDIA_SEEK`: `args["pos_ms"]` (also accepts `position_ms` or `ms`), non-negative integer in **milliseconds** (`>= 0L`).
- `MEDIA_SET_VOLUME`: `args["vol"]` (also accepts `volume` or `level`), integer **volume step** (`0..max_vol` on Android `STREAM_MUSIC`), **not** percentage.
  - The Pi backend normalizes browser volume (`0..100%`) to Android `0..max_vol` integer steps: `round((percent / 100) * max_vol)`.
- `MEDIA_VOLUME_UP` / `MEDIA_VOLUME_DOWN`: no arguments; adjusts `STREAM_MUSIC` by ±1 step.

### 1.3 RFCOMM Route & Artwork Chunk Limits
- **Discrepancy:** `docs/VISTEON_DASHBOARD_INTEGRATION.md` (lines 22, 73) and `docs/protocol-fixtures/01_initial_sync_capabilities.json` (lines 19–20) state `max_rte_chunk: 1800` and `max_art_chunk: 1800` for RFCOMM.
- **Verified Production Code:**
  - `VisteonRouteProcessor.RFCOMM_RAW_ROUTE_CHUNK_BYTES = 2048` (`VisteonRouteTransfer.kt:87`)
  - `VisteonArtworkProcessor.RFCOMM_RAW_CHUNK_BYTES = 2048` (`VisteonArtworkProcessor.kt:30`)
  - BLE chunk limits are `450` bytes for both (`VisteonRouteTransfer.kt:86`, `VisteonArtworkProcessor.kt:29`).
  - `docs/VISTEON_BLUETOOTH_CLASSIC_PROTOCOL.md:234` agrees with `2048 B` for artwork over RFCOMM.
- **Resolution:** RFCOMM raw chunk limit is **2048 bytes**; BLE raw chunk limit is **450 bytes**.

### 1.4 BLE Binary Header Length
- **Discrepancy:** `docs/VISTEON_ESP32_BLE_PROTOCOL.md` (lines 158, 170) mentions `4`-byte ATT framing, while lines 29, 180, 189 and `docs/VISTEON_DASHBOARD_INTEGRATION.md:45` state `6`-byte header.
- **Verified Production Code (`VisteonBleConstants.kt:30`, `BleProtocolCodec.kt:722-728`):**
  - `FRAME_HEADER_BYTES = 6`:
    - `[0]` `protoVersion` (1B, `1`)
    - `[1..2]` `messageId` (2B uint16 big-endian)
    - `[3]` `chunkIndex` (1B)
    - `[4]` `chunkCount` (1B)
    - `[5]` `flags` (1B: `0x01 = START`, `0x02 = END`)
- **Resolution:** BLE binary frame header is **6 bytes**.

### 1.5 Additional Verified Details
- **Capabilities list (`caps`):** `01_initial_sync_capabilities.json:22` omits `"sim_scenarios"`, whereas `BleProtocolCodec.buildAndroidCapabilitiesPayload` (`BleProtocolCodec.kt:262-272`) includes it.
- **Timestamps:** `pos_ts` in `media_state` is Android monotonic `elapsedRealtime()` ms, whereas `ts_ms`, `fix_ms`, `eta_ms`, `exp_ms` are UTC epoch ms.
- **Route Polyline6:** `VisteonRouteProcessor` encodes `polyline6` (`prec = 6`, `lat, lon` order; `VisteonRouteTransfer.kt:83-84`). The Pi backend decodes `polyline6` to GeoJSON `LineString` (`[lon, lat]` order) before sending to the browser.

---

## 2. Fixture Limitations Observed
- `01_initial_sync_capabilities.json`: Uses `1800` for `max_rte_chunk`/`max_art_chunk` and omits `"sim_scenarios"` in `caps`.
- `04_route_geometry_transfer.json` and `07_media_and_artwork_transfer.json`: Use single-chunk BLE-sized (`450 B`) synthetic payloads (`chunks: 1`) rather than multi-chunk RFCOMM (`2048 B`) transfers.
- `09_commands_and_results.json`: Includes `GET_CAPABILITIES` `cmd` frame (`id: 802`) without a corresponding `cmd_res` frame.
