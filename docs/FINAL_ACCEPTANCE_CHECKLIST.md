# Final Manual Acceptance Checklist

## Phase A — Main Dashboard Appearance
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| A1 | Demo or live mode | Inspect `/` at 1920×1080, 1280×720, 800×480 | Fits `100dvh` with zero page scrollbars; no clipped elements | Yes | Optional |
| A2 | Demo or live mode | Inspect header | `VISTEON.` branding, BT, GPS, Bell, Alert, Settings, Clock; no permanent `DEMO` badge | Yes | Optional |
| A3 | Demo or live mode | Inspect left/right columns | Top of speedometer aligns with top of map; bottom of 3 diagnostic cards aligns with bottom of map | Yes | Optional |
| A4 | Demo mode (`?demo=1`) | Inspect speedometer panel | Large circular gauge (left ~68%), vertical accel bar + trip distance (right ~32%) | Yes | No |

## Phase B — Map & Navigation
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| B1 | Online + `?demo=1` | Inspect map | Midnight-navy VersaTiles basemap, roads, cyan remaining route, dimmer traveled route, vehicle arrow | Yes | Optional |
| B2 | Active navigation | Inspect maneuver overlay | Transparent dark glass (~82% opacity), opaque text/arrows, left-to-right lane arrows | Yes | Optional |
| B3 | Active navigation | Click Expand icon | Map expands full-area with compact speed + limit pill; Back returns without losing route | Yes | Optional |
| B4 | Active navigation | Click End Navigation (`X`) | Maneuver, route line, ETA, mute, zoom/recenter/orientation hide; `"No active navigation"` shown | Yes | Optional |
| B5 | Offline / blocked tiles | Disconnect internet | `"Map unavailable"` shown; route geometry & dashboard instruments remain functional | Yes | Optional |

## Phase C — Media
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| C1 | `?demo=1` | Click Play/Pause, Next, Prev, Volume | Controls respond via command interface; neon `.cockpit-slider` tracks & thumbs | Yes | Yes (live) |
| C2 | `?demo=1` | Click media bar / Expand | Expanded media view shows artwork/placeholder, seek bar, volume, compact speed HUD | Yes | Optional |

## Phase D — Phone Notifications
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| D1 | `?demo=1` | Click Bell icon | Shows phone messages/calls only with All/Messages/Calls filters; no unsupported call answer/decline buttons | Yes | Yes (live) |
| D2 | `?demo=1` | Click Dismiss / Clear history | Updates dashboard view and unread badge | Yes | Optional |

## Phase E — Vehicle Alerts
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| E1 | Backend demo/live | Click Warning Triangle | Shows vehicle/driving/sensor/GPS alerts separated from phone notifications | Yes | Yes (live) |
| E2 | Active warning | Click Ack | Marks `Active (Acknowledged)` without clearing underlying active condition | Yes | Yes (live) |

## Phase F — Settings
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| F1 | Any view | Click Settings gear -> Appearance | Dark / Light / Auto themes switch cleanly and persist across reload | Yes | Optional |
| F2 | Settings -> Connection | Inspect fields | Shows Dashboard connectivity, Phone status, Device name, Transport, GPS status | Yes | Yes (live) |

## Phase G — Dynamic Data & Recovery
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| G1 | Backend running | Stop backend, then restart | Top bar shows `Dashboard Offline` -> `Reconnecting`, then resyncs snapshot on recovery | Yes | Optional |

## Phase H — Responsive Layout
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| H1 | `pnpm dev` running | Run `pnpm dlx playwright test` | All 6 viewports (`1920×1080` down to `800×480`) pass bounding-box & non-overlap assertions | Yes | Optional |

## Phase I — Production Deployment
| ID | Starting Condition | Action | Expected Result | Windows | Pi/Android |
| --- | --- | --- | --- | --- | --- |
| I1 | `pnpm build` complete | Serve via FastAPI (`VISTEON_SOURCE_MODE=live`) | `http://127.0.0.1:8000/` serves SPA and `/ws/cockpit` over same origin | Yes | Yes |
| I2 | LAN client | Connect from another laptop on LAN | Read-only state syncs; control commands require `VISTEON_ACCESS_TOKEN` when configured | Yes | Yes |
