"""Transport-agnostic mapper from frozen Android v1 envelopes to CockpitStatePatch."""

from __future__ import annotations

import math
import time
from typing import Any

from .models import (
    AndroidPermissions,
    CapabilitiesState,
    CockpitSnapshot,
    CockpitStatePatch,
    ConnectionState,
    LaneGuidance,
    MediaState,
    NavigationState,
    NotificationItem,
    NotificationsState,
    PlaybackState,
    SupportedCommand,
    VehicleState,
)
from .state_manager import SUPPORTED_COMMANDS


def _finite_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _valid_lat_lon(lat_val: Any, lon_val: Any) -> tuple[float, float] | None:
    lat = _finite_float(lat_val)
    lon = _finite_float(lon_val)
    if lat is None or lon is None:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return (lat, lon)


def _normalize_heading(val: Any) -> float | None:
    h = _finite_float(val)
    if h is None:
        return None
    return round(h % 360.0, 2)


def _normalize_speed_kmh(spd_kmh: Any, spd_mps: Any) -> float | None:
    k = _finite_float(spd_kmh)
    if k is not None and k >= 0.0:
        return round(k, 2)
    m = _finite_float(spd_mps)
    if m is not None and m >= 0.0:
        return round(m * 3.6, 2)
    return None


def map_android_envelope_to_patch(
    envelope: dict[str, Any],
    current: CockpitSnapshot,
    now_ms: int | None = None,
    artwork_cache: dict[str, tuple[bytes, str]] | None = None,
    transport_hint: str = "ble",
) -> CockpitStatePatch | None:
    """Map a decoded Android JSON envelope into a normalized CockpitStatePatch."""
    msg_type = envelope.get("t")
    payload = envelope.get("p")
    if not isinstance(msg_type, str) or not isinstance(payload, dict):
        return None

    ts_now = now_ms if now_ms is not None else int(time.time() * 1000)

    if msg_type == "dev_info":
        return _map_dev_info(payload, current, ts_now, transport_hint=transport_hint)
    if msg_type == "veh_state":
        return _map_veh_state(payload, current, ts_now)
    if msg_type == "nav_state":
        return _map_nav_state(payload, current, ts_now)
    if msg_type == "media_state":
        return _map_media_state(payload, current, ts_now, artwork_cache)
    if msg_type == "notif_event":
        return _map_notif_event(payload, current, ts_now)
    if msg_type == "notif_state":
        return _map_notif_state(payload, current, ts_now)

    # Route and artwork chunked messages are handled by RouteTransferReceiver / ArtworkTransferReceiver
    return None


def _map_dev_info(
    p: dict[str, Any],
    current: CockpitSnapshot,
    now_ms: int,
    transport_hint: str = "ble",
) -> CockpitStatePatch:
    avail = p.get("avail") if isinstance(p.get("avail"), dict) else {}
    raw_cmds = p.get("cmds")
    supported: list[SupportedCommand] = []
    if isinstance(raw_cmds, list):
        valid_set = set(SUPPORTED_COMMANDS)
        supported = [c for c in raw_cmds if isinstance(c, str) and c in valid_set]  # type: ignore[misc]
    if not supported:
        supported = list(current.capabilities.supported_commands)

    proto_v = p.get("proto_v")
    proto_ok = proto_v == 1 if isinstance(proto_v, int) else current.connection.protocol_compatible

    device_name = current.connection.device_name
    for key in ("device_name", "friendly_name", "name", "model"):
        candidate = p.get(key)
        if isinstance(candidate, str) and candidate.strip():
            device_name = candidate.strip()
            break

    tx_val = transport_hint if transport_hint in ("rfcomm", "ble") else current.connection.transport
    conn = current.connection.model_copy(
        update={
            "android_connected": True,
            "android_available": True,
            "transport": tx_val,
            "protocol_compatible": proto_ok,
            "device_name": device_name,
            "last_comm_ms": now_ms,
        }
    )
    caps = CapabilitiesState(
        protocol_version=1,
        supported_commands=supported,
        android_permissions=AndroidPermissions(
            location=bool(avail.get("perm_loc", current.capabilities.android_permissions.location)),
            notifications=bool(
                avail.get("perm_notif", current.capabilities.android_permissions.notifications)
            ),
            gps_available=bool(
                avail.get("gps_avail", current.capabilities.android_permissions.gps_available)
            ),
        ),
        sensors=current.capabilities.sensors,
        preconditions=current.capabilities.preconditions,
    )
    return CockpitStatePatch(connection=conn, capabilities=caps)


def _map_veh_state(
    p: dict[str, Any],
    current: CockpitSnapshot,
    now_ms: int,
) -> CockpitStatePatch:
    trk = str(p.get("trk") or "").upper()
    src = str(p.get("src") or "").lower()
    is_sim = trk == "SIMULATED" or src == "simulated"
    gps_valid = bool(p.get("vld", False)) and bool(p.get("frsh", True))
    coords = _valid_lat_lon(p.get("lat"), p.get("lon")) if gps_valid else None
    if coords is None:
        gps_valid = False

    speed_kmh = _normalize_speed_kmh(p.get("spd_kmh"), p.get("spd_mps"))
    accel = _finite_float(p.get("acc_mps2"))
    heading = _normalize_heading(p.get("brg"))
    hacc = _finite_float(p.get("hacc_m"))
    if hacc is not None and hacc < 0:
        hacc = None

    slim_valid = bool(p.get("slim_vld", False))
    slim_kmh = _finite_float(p.get("slim_kmh"))
    if slim_kmh is not None and slim_kmh < 0:
        slim_kmh = None
    if not slim_valid:
        slim_kmh = None

    fix_ms = p.get("fix_ms")
    gps_ts_ms = int(fix_ms) if isinstance(fix_ms, int) and fix_ms >= 0 else (now_ms if gps_valid else None)

    veh = current.vehicle.model_copy(
        update={
            "speed_kmh": speed_kmh,
            "accel_mps2": round(accel, 2) if accel is not None else None,
            "speed_limit_kmh": round(slim_kmh, 1) if slim_kmh is not None else None,
            "speed_limit_valid": slim_valid and slim_kmh is not None,
            "speed_limit_source": p.get("slim_src") if isinstance(p.get("slim_src"), str) else None,
            "lat": coords[0] if coords else None,
            "lon": coords[1] if coords else None,
            "heading_deg": heading,
            "gps_accuracy_m": round(hacc, 1) if hacc is not None else None,
            "gps_valid": gps_valid,
            "gps_ts_ms": gps_ts_ms,
            "moving": bool(p.get("mov")) if p.get("mov") is not None else bool(speed_kmh and speed_kmh > 1.0),
            "android_tracking": trk != "UNAVAILABLE",
            "simulated": is_sim,
        }
    )
    conn = current.connection.model_copy(update={"last_comm_ms": now_ms})
    caps = current.capabilities.model_copy(
        update={
            "android_permissions": current.capabilities.android_permissions.model_copy(
                update={
                    "location": bool(p.get("perm", current.capabilities.android_permissions.location)),
                    "gps_available": bool(
                        p.get("gps", current.capabilities.android_permissions.gps_available)
                    ),
                }
            )
        }
    )
    return CockpitStatePatch(connection=conn, vehicle=veh, capabilities=caps)


def _map_nav_state(
    p: dict[str, Any],
    current: CockpitSnapshot,
    now_ms: int,
) -> CockpitStatePatch:
    active = bool(p.get("act", False))
    lanes: list[LaneGuidance] = []
    raw_lanes = p.get("lanes")
    if isinstance(raw_lanes, list):
        for item in raw_lanes:
            if not isinstance(item, dict):
                continue
            ind = item.get("ind")
            dirs = [str(d) for d in ind if isinstance(d, str)] if isinstance(ind, list) else []
            if not dirs:
                continue
            lane_active = item.get("act")
            if lane_active is None:
                lane_active = bool(item.get("valid", False))
            lanes.append(LaneGuidance(directions=dirs, active=bool(lane_active)))

    sdist = _finite_float(p.get("sdist_m"))
    rdist = _finite_float(p.get("rdist_m"))
    rdur = _finite_float(p.get("rdur_s"))
    rtrav = _finite_float(p.get("rtrav_m"))
    rprog = _finite_float(p.get("rprog"))
    if rprog is not None:
        rprog = round(max(0.0, min(100.0, rprog * 100.0 if rprog <= 1.0 else rprog)), 1)

    rext = p.get("rext")
    roundabout_exit = int(rext) if isinstance(rext, int) and rext > 0 else None

    eta_raw = p.get("eta_ms")
    eta_ms = int(eta_raw) if isinstance(eta_raw, int) and eta_raw >= 0 else None

    rev_raw = p.get("rev")
    route_rev = int(rev_raw) if isinstance(rev_raw, int) and rev_raw >= 0 else None

    nav = NavigationState(
        active=active,
        session_id=p.get("sid") if isinstance(p.get("sid"), str) else None,
        route_id=p.get("rid") if isinstance(p.get("rid"), str) else None,
        route_rev=route_rev,
        destination=p.get("dst") if isinstance(p.get("dst"), str) else None,
        current_road=p.get("rd") if isinstance(p.get("rd"), str) else None,
        next_road=None,
        maneuver_type=p.get("mt") if isinstance(p.get("mt"), str) else None,
        maneuver_modifier=p.get("mm") if isinstance(p.get("mm"), str) else None,
        instruction=p.get("ins") if isinstance(p.get("ins"), str) else None,
        lanes=lanes,
        roundabout_exit=roundabout_exit,
        step_distance_m=round(sdist, 1) if sdist is not None and sdist >= 0 else None,
        remaining_distance_m=round(rdist, 1) if rdist is not None and rdist >= 0 else None,
        remaining_time_s=round(rdur, 1) if rdur is not None and rdur >= 0 else None,
        eta_ms=eta_ms,
        route_distance_traveled_m=round(rtrav, 1) if rtrav is not None and rtrav >= 0 else None,
        progress_pct=rprog,
        rerouting=bool(p.get("rrt", False)),
        arrived=bool(p.get("arr", False)),
        muted=bool(p.get("mute", False)),
    )

    # Also update vehicle fields if embedded in nav_state
    coords = _valid_lat_lon(p.get("lat"), p.get("lon"))
    speed_kmh = _normalize_speed_kmh(p.get("spd_kmh"), p.get("spd_mps"))
    accel = _finite_float(p.get("acc_mps2"))
    heading = _normalize_heading(p.get("brg"))
    is_sim = bool(p.get("sim", current.vehicle.simulated))
    slim_valid = bool(p.get("slim_vld", current.vehicle.speed_limit_valid))
    slim_kmh = _finite_float(p.get("slim_kmh"))

    veh_updates: dict[str, Any] = {"simulated": is_sim}
    if coords is not None:
        veh_updates["lat"] = coords[0]
        veh_updates["lon"] = coords[1]
        veh_updates["gps_valid"] = True
        fix_ms = p.get("fix_ms")
        veh_updates["gps_ts_ms"] = (
            int(fix_ms) if isinstance(fix_ms, int) and fix_ms >= 0 else now_ms
        )
    if speed_kmh is not None:
        veh_updates["speed_kmh"] = speed_kmh
    if accel is not None:
        veh_updates["accel_mps2"] = round(accel, 2)
    if heading is not None:
        veh_updates["heading_deg"] = heading
    if p.get("mov") is not None:
        veh_updates["moving"] = bool(p.get("mov"))
    if "slim_vld" in p:
        veh_updates["speed_limit_valid"] = slim_valid and slim_kmh is not None and slim_kmh >= 0
        veh_updates["speed_limit_kmh"] = (
            round(slim_kmh, 1) if slim_valid and slim_kmh is not None and slim_kmh >= 0 else None
        )
        veh_updates["speed_limit_source"] = (
            p.get("slim_src") if isinstance(p.get("slim_src"), str) else None
        )

    veh = current.vehicle.model_copy(update=veh_updates)
    conn = current.connection.model_copy(update={"last_comm_ms": now_ms})
    return CockpitStatePatch(connection=conn, vehicle=veh, navigation=nav)



def _map_playback_state(raw_state: Any, permission_granted: bool, is_active: bool) -> PlaybackState:
    if not permission_granted or not is_active:
        return "none"
    s = str(raw_state or "").strip().upper()
    if s in ("PLAYING", "PLAY"):
        return "playing"
    if s in ("PAUSED", "PAUSE"):
        return "paused"
    if s in ("STOPPED", "STOP"):
        return "stopped"
    if s in ("BUFFERING", "CONNECTING", "FAST_FORWARDING", "REWINDING"):
        return "buffering"
    return "none"


def _map_media_state(
    p: dict[str, Any],
    current: CockpitSnapshot,
    now_ms: int,
    artwork_cache: dict[str, tuple[bytes, str]] | None = None,
) -> CockpitStatePatch:
    perm = bool(p.get("perm", current.media.permission_granted))
    is_active = bool(p.get("act", False))
    playback_state = _map_playback_state(p.get("state"), perm, is_active)

    source_app: str | None = None
    for k in ("app", "pkg"):
        val = p.get(k)
        if isinstance(val, str) and val.strip():
            source_app = val.strip()
            break

    acts_raw = p.get("acts") if isinstance(p.get("acts"), dict) else {}
    supported_actions = [
        name
        for name in ("play", "pause", "next", "prev", "seek")
        if bool(acts_raw.get(name, False))
    ]

    pos_ms_raw = p.get("pos_ms")
    dur_ms_raw = p.get("dur_ms")
    pos_ts_raw = p.get("pos_ts")
    spd_raw = _finite_float(p.get("spd"))

    vol_raw = p.get("vol")
    max_vol_raw = p.get("max_vol")
    vol_pct: float | None = current.media.volume_pct
    max_steps: int | None = current.media.max_volume_steps
    if isinstance(vol_raw, int) and isinstance(max_vol_raw, int) and max_vol_raw > 0:
        vol_pct = round(max(0.0, min(100.0, (vol_raw / max_vol_raw) * 100.0)), 1)
        max_steps = max_vol_raw

    art_avail = bool(p.get("art", False))
    art_id_raw = p.get("art_id")
    art_id = (
        art_id_raw.strip()
        if art_avail and isinstance(art_id_raw, str) and art_id_raw.strip()
        else None
    )
    art_url = (
        f"/api/artwork/{art_id}"
        if art_id is not None and artwork_cache is not None and art_id in artwork_cache
        else None
    )

    media = MediaState(
        source_app=source_app if is_active else None,
        permission_granted=perm,
        title=p.get("title").strip() if is_active and isinstance(p.get("title"), str) and p["title"].strip() else None,
        artist=p.get("artist").strip() if is_active and isinstance(p.get("artist"), str) and p["artist"].strip() else None,
        album=p.get("album").strip() if is_active and isinstance(p.get("album"), str) and p["album"].strip() else None,
        playback_state=playback_state,
        position_ms=int(pos_ms_raw) if is_active and isinstance(pos_ms_raw, int) and pos_ms_raw >= 0 else None,
        duration_ms=int(dur_ms_raw) if is_active and isinstance(dur_ms_raw, int) and dur_ms_raw >= 0 else None,
        playback_speed=spd_raw if is_active and spd_raw is not None and spd_raw >= 0 else None,
        pos_monotonic_ms=int(pos_ts_raw) if is_active and isinstance(pos_ts_raw, int) and pos_ts_raw >= 0 else None,
        receipt_ts_ms=now_ms,
        supported_actions=supported_actions if is_active else [],
        volume_pct=vol_pct,
        max_volume_steps=max_steps,
        artwork_id=art_id if is_active else None,
        artwork_url=art_url if is_active else None,
    )

    conn = current.connection.model_copy(update={"last_comm_ms": now_ms})
    caps = current.capabilities.model_copy(
        update={
            "android_permissions": current.capabilities.android_permissions.model_copy(
                update={"notifications": perm}
            )
        }
    )
    return CockpitStatePatch(connection=conn, media=media, capabilities=caps)


def _normalize_notif_source(p: dict[str, Any]) -> str:
    cat = str(p.get("cat") or "").strip().upper()
    if cat == "WHATSAPP":
        return "WhatsApp"
    if cat == "INSTAGRAM":
        return "Instagram"
    if cat == "SMS":
        return "SMS"
    if cat in ("PHONE_CALL", "CALL"):
        return "Phone"
    app = p.get("app")
    if isinstance(app, str) and app.strip():
        return app.strip()
    pkg = p.get("pkg")
    if isinstance(pkg, str) and pkg.strip():
        return pkg.strip()
    return "Android"


def _to_notification_item(p: dict[str, Any], now_ms: int) -> NotificationItem | None:
    eid = str(p.get("eid") or "").strip()
    if not eid:
        return None

    op = str(p.get("op") or "POSTED").strip().upper()
    ev_type = str(p.get("type") or "").strip().upper()
    lifecycle = (
        "removed"
        if op in ("REMOVED", "SYNC_CLEAR") or ev_type in ("REMOVED", "SYNC_CLEAR")
        else ("updated" if op == "UPDATED" else "posted")
    )

    cat = str(p.get("cat") or "").strip().upper()
    category = (
        "call"
        if (ev_type in ("CALL_ALERT", "CALL_UPDATE", "CALL") or cat in ("PHONE_CALL", "CALL"))
        else "message"
    )

    prio_raw = str(p.get("prio") or "NORMAL_MESSAGE").strip().upper()
    if prio_raw == "HIGH_CALL":
        priority = "urgent"
    elif prio_raw == "NORMAL_MESSAGE":
        priority = "normal"
    elif prio_raw in ("LOW", "NORMAL", "HIGH", "URGENT"):
        priority = prio_raw.lower()
    else:
        priority = "normal"

    # Fail closed on unknown/missing privacy modes: only SENDER_AND_PREVIEW reveals preview,
    # SENDER_ONLY reveals sender without preview, APP_ONLY or unknown strips both sender and preview.
    priv_raw = str(p.get("priv") or "").strip().upper()
    raw_sender = p.get("sender").strip() if isinstance(p.get("sender"), str) and p["sender"].strip() else None
    raw_grp = p.get("grp").strip() if isinstance(p.get("grp"), str) and p["grp"].strip() else None
    raw_preview = p.get("preview").strip() if isinstance(p.get("preview"), str) and p["preview"].strip() else None

    if priv_raw == "SENDER_AND_PREVIEW":
        is_private = False
        sender = raw_sender
        title = raw_grp or raw_sender
        preview = raw_preview
    elif priv_raw == "SENDER_ONLY":
        is_private = True
        sender = raw_sender
        title = raw_grp or raw_sender
        preview = None
    else:
        is_private = True
        sender = None
        title = None
        preview = None

    ts_raw = p.get("ts_ms")
    ts_ms = int(ts_raw) if isinstance(ts_raw, int) and ts_raw >= 0 else now_ms

    exp_raw = p.get("exp_ms")
    ttl_raw = p.get("ttl_ms")
    expires_ms: int | None = None
    if isinstance(exp_raw, int) and exp_raw >= 0:
        expires_ms = exp_raw
    elif isinstance(ttl_raw, int) and ttl_raw > 0:
        expires_ms = now_ms + ttl_raw

    return NotificationItem(
        id=eid,
        lifecycle=lifecycle,  # type: ignore[arg-type]
        category=category,  # type: ignore[arg-type]
        source=_normalize_notif_source(p),
        priority=priority,  # type: ignore[arg-type]
        sender=sender,
        title=title,
        preview=preview,
        private=is_private,
        ts_ms=ts_ms,
        expires_ms=expires_ms,
        dismissed_locally=False,
    )


def _prune_expired_notifications(items: list[NotificationItem], now_ms: int) -> list[NotificationItem]:
    return [
        item
        for item in items
        if item.expires_ms is None or item.expires_ms > now_ms
    ]


def _upsert_notification(
    items: list[NotificationItem],
    new_item: NotificationItem,
    limit: int | None = None,
) -> list[NotificationItem]:
    filtered = [item for item in items if item.id != new_item.id]
    updated = [new_item, *filtered]
    if limit is not None:
        return updated[:limit]
    return updated


def _map_notif_event(
    p: dict[str, Any],
    current: CockpitSnapshot,
    now_ms: int,
) -> CockpitStatePatch | None:
    op = str(p.get("op") or "").strip().upper()
    ev_type = str(p.get("type") or "").strip().upper()
    if op == "SYNC_CLEAR" or ev_type == "SYNC_CLEAR":
        notif_state = NotificationsState(
            incoming_call=None,
            active=[],
            history=_prune_expired_notifications(current.notifications.history, now_ms),
            warnings=current.notifications.warnings,
        )
        conn = current.connection.model_copy(update={"last_comm_ms": now_ms})
        return CockpitStatePatch(connection=conn, notifications=notif_state)

    item = _to_notification_item(p, now_ms)
    if item is None:
        return None

    active = _prune_expired_notifications(current.notifications.active, now_ms)
    history = _prune_expired_notifications(current.notifications.history, now_ms)
    incoming_call = current.notifications.incoming_call

    if item.category == "call":
        call_state = str(p.get("call_state") or "").strip().upper()
        if item.lifecycle == "removed" or call_state in ("ENDED", "IDLE", "MISSED", "DISCONNECTED"):
            if incoming_call is not None and incoming_call.id == item.id:
                incoming_call = None
            elif call_state in ("ENDED", "IDLE"):
                incoming_call = None
            history = _upsert_notification(history, item.model_copy(update={"lifecycle": "removed"}), limit=50)
        else:
            incoming_call = item
            history = _upsert_notification(history, item, limit=50)
    else:
        if item.lifecycle == "removed":
            active = [existing for existing in active if existing.id != item.id]
        else:
            active = _upsert_notification(active, item)
            history = _upsert_notification(history, item, limit=50)

    notif_state = NotificationsState(
        incoming_call=incoming_call,
        active=active,
        history=history,
        warnings=current.notifications.warnings,
    )
    conn = current.connection.model_copy(update={"last_comm_ms": now_ms})
    return CockpitStatePatch(connection=conn, notifications=notif_state)


def _map_notif_state(
    p: dict[str, Any],
    current: CockpitSnapshot,
    now_ms: int,
) -> CockpitStatePatch:
    perm = bool(p.get("perm", current.capabilities.android_permissions.notifications))
    active = _prune_expired_notifications(current.notifications.active, now_ms)
    history = _prune_expired_notifications(current.notifications.history, now_ms)

    raw_call = p.get("call")
    incoming_call: NotificationItem | None = None
    if isinstance(raw_call, dict):
        parsed_call = _to_notification_item(raw_call, now_ms)
        if parsed_call is not None and parsed_call.lifecycle != "removed":
            incoming_call = parsed_call
            history = _upsert_notification(history, parsed_call, limit=50)

    raw_msg = p.get("msg")
    if isinstance(raw_msg, dict):
        parsed_msg = _to_notification_item(raw_msg, now_ms)
        if parsed_msg is not None and parsed_msg.lifecycle != "removed":
            active = _upsert_notification(active, parsed_msg)
            history = _upsert_notification(history, parsed_msg, limit=50)

    notif_state = NotificationsState(
        incoming_call=incoming_call,
        active=active,
        history=history,
        warnings=current.notifications.warnings,
    )
    conn = current.connection.model_copy(update={"last_comm_ms": now_ms})
    caps = current.capabilities.model_copy(
        update={
            "android_permissions": current.capabilities.android_permissions.model_copy(
                update={"notifications": perm}
            )
        }
    )
    return CockpitStatePatch(connection=conn, notifications=notif_state, capabilities=caps)
