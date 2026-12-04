# Pi-to-Browser Cockpit Protocol v1

**WebSocket Endpoint:** `/ws/cockpit`  
**REST Endpoints:** `/api/health`, `/api/capabilities`, `/api/artwork/{artwork_id}`  
**Max Message Size:** `262144` bytes (256 KiB)

## Envelope Format

All messages use a versioned JSON envelope (`v: 1`):

- **Server -> Browser:** `snapshot`, `state_patch`, `heartbeat`, `cmd_res`, `protocol_error`
  - Fields: `v`, `type`, `session_id`, `rev`, `ts_ms`, `payload`
- **Browser -> Server:** `cmd`, `ping`, `request_sync`
  - Fields: `v`, `type`, `req_id`, `ts_ms`, `payload`

## Synchronization Rules

1. On WebSocket connect, the server immediately sends a `snapshot` with `session_id` and `rev`.
2. Subsequent `state_patch` messages increment `rev` by `1` and replace only the included top-level sections (`connection`, `vehicle`, `sensors`, `navigation`, `route`, `media`, `notifications`, `capabilities`).
3. If the browser detects a `session_id` change or `rev > lastRev + 1`, it sends `request_sync` to obtain a fresh `snapshot`.
4. Duplicate/stale patches (`rev <= lastRev`) are ignored.

## Commands

Supported commands:
- Sync/Info: `GET_SYNC`, `GET_CAPABILITIES`, `GET_NAV`, `GET_ROUTE`, `GET_VEHICLE`, `MEDIA_GET_STATE`
- Navigation: `MUTE_NAV`, `UNMUTE_NAV`, `STOP_NAV`
- Media: `MEDIA_PLAY`, `MEDIA_PAUSE`, `MEDIA_NEXT`, `MEDIA_PREV`, `MEDIA_SEEK` (`pos_ms`), `MEDIA_VOLUME_UP`, `MEDIA_VOLUME_DOWN`, `MEDIA_SET_VOLUME` (`volume_pct` 0..100, converted by Pi to Android `0..max_volume_steps`)

`CALL_ANSWER`, `CALL_DECLINE`, and `CALL_END` are unsupported in Android v1 and are not exposed.
