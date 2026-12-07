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
    NavigationState,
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
) -> CockpitStatePatch | None:
    """Map a decoded Android JSON envelope into a normalized CockpitStatePatch."""
    msg_type = envelope.get("t")
    payload = envelope.get("p")
    if not isinstance(msg_type, str) or not isinstance(payload, dict):
        return None

    ts_now = now_ms if now_ms is not None else int(time.time() * 1000)

    if msg_type == "dev_info":
        return _map_dev_info(payload, current, ts_now)
    if msg_type == "veh_state":
        return _map_veh_state(payload, current, ts_now)
    if msg_type == "nav_state":
        return _map_nav_state(payload, current, ts_now)

    # Known Day 7A.3 message types handled safely as no-op in Day 7A.2
    if msg_type in {
        "route_meta",
        "route_chunk",
        "route_end",
        "route_clear",
        "media_state",
        "artwork_meta",
        "artwork_chunk",
        "artwork_end",
        "notif_event",
        "notif_state",
    }:
        return None

    return None


def _map_dev_info(
    p: dict[str, Any],
    current: CockpitSnapshot,
    now_ms: int,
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
    if isinstance(p.get("model"), str) and p["model"].strip():
        device_name = p["model"].strip()

    conn = current.connection.model_copy(
        update={
            "android_connected": True,
            "android_available": True,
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
