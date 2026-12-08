"""Authoritative cockpit state manager and demo/fixture state factory."""

from __future__ import annotations

import time
import uuid
from typing import Any

from .android_adapter import volume_pct_to_android_step
from .trip import TripAccumulator
from .warnings import WarningEngine
from .models import (
    AndroidPermissions,
    CapabilitiesState,
    CockpitSnapshot,
    CockpitStatePatch,
    CommandResultPayload,
    ConnectionState,
    GeoJsonLineString,
    LaneGuidance,
    MediaState,
    NavigationState,
    NotificationItem,
    NotificationsState,
    PROTOCOL_VERSION,
    RouteState,
    SensorCapabilities,
    SensorReading,
    SensorsState,
    ServerEnvelope,
    SupportedCommand,
    VehicleState,
    WarningItem,
)

SUPPORTED_COMMANDS: list[SupportedCommand] = [
    "MUTE_NAV",
    "UNMUTE_NAV",
    "STOP_NAV",
    "MEDIA_PLAY",
    "MEDIA_PAUSE",
    "MEDIA_NEXT",
    "MEDIA_PREV",
    "MEDIA_SEEK",
    "MEDIA_VOLUME_UP",
    "MEDIA_VOLUME_DOWN",
    "MEDIA_SET_VOLUME",
    "GET_SYNC",
    "GET_CAPABILITIES",
    "GET_NAV",
    "GET_ROUTE",
    "GET_VEHICLE",
    "MEDIA_GET_STATE",
]


def build_initial_snapshot(source_mode: str = "demo") -> CockpitSnapshot:
    now_ms = int(time.time() * 1000)
    is_demo = source_mode == "demo"
    return CockpitSnapshot(
        connection=ConnectionState(
            pi_connected=True,
            android_connected=is_demo,
            transport="demo" if is_demo else "none",
            device_name="Pixel 8 Pro" if is_demo else None,
            protocol_compatible=True,
            last_comm_ms=now_ms if is_demo else None,
            android_available=is_demo,
            sensors_available=is_demo,
            source_mode="demo" if is_demo else "live",
        ),
        vehicle=VehicleState(
            speed_kmh=64.0 if is_demo else None,
            accel_mps2=0.4 if is_demo else None,
            speed_limit_kmh=70.0 if is_demo else None,
            speed_limit_valid=is_demo,
            speed_limit_source="demo" if is_demo else None,
            trip_distance_m=24800.0 if is_demo else 0.0,
            lat=52.517 if is_demo else None,
            lon=13.388 if is_demo else None,
            heading_deg=90.0 if is_demo else None,
            gps_accuracy_m=3.5 if is_demo else None,
            gps_valid=is_demo,
            gps_ts_ms=now_ms if is_demo else None,
            moving=is_demo,
            android_tracking=is_demo,
            simulated=is_demo,
        ),
        sensors=SensorsState(
            fuel=SensorReading(
                value=78.0 if is_demo else None,
                unit="%",
                available=is_demo,
                valid=is_demo,
                source="demo_ads1115_a0" if is_demo else "ads1115_a0",
                sample_ts_ms=now_ms if is_demo else None,
                fresh=is_demo,
            ),
            battery=SensorReading(
                value=82.0 if is_demo else None,
                unit="%",
                available=is_demo,
                valid=is_demo,
                source="demo_ads1115_a1" if is_demo else "ads1115_a1",
                sample_ts_ms=now_ms if is_demo else None,
                fresh=is_demo,
            ),
            engine_temp=SensorReading(
                value=None,
                unit="°C",
                available=False,
                valid=False,
                source="unconfigured",
                sample_ts_ms=None,
                fresh=False,
            ),
        ),
        navigation=NavigationState(
            active=is_demo,
            session_id="demo-nav-1" if is_demo else None,
            route_id="demo-route-1" if is_demo else None,
            route_rev=1 if is_demo else None,
            destination="Alexanderplatz" if is_demo else None,
            current_road="Unter den Linden" if is_demo else None,
            next_road="Friedrichstraße" if is_demo else None,
            maneuver_type="turn" if is_demo else None,
            maneuver_modifier="left" if is_demo else None,
            instruction="Turn left onto Friedrichstraße" if is_demo else None,
            lanes=(
                [
                    LaneGuidance(directions=["left"], active=True),
                    LaneGuidance(directions=["straight"], active=False),
                    LaneGuidance(directions=["straight"], active=False),
                ]
                if is_demo
                else []
            ),
            roundabout_exit=None,
            step_distance_m=150.0 if is_demo else None,
            remaining_distance_m=1100.0 if is_demo else None,
            remaining_time_s=240.0 if is_demo else None,
            eta_ms=(now_ms + 240_000) if is_demo else None,
            route_distance_traveled_m=1400.0 if is_demo else None,
            progress_pct=56.0 if is_demo else None,
            rerouting=False,
            arrived=False,
            muted=False,
        ),
        route=RouteState(
            session_id="demo-nav-1" if is_demo else None,
            route_id="demo-route-1" if is_demo else None,
            rev=1 if is_demo else None,
            available=is_demo,
            transfer_status="complete" if is_demo else "idle",
            origin="Brandenburg Gate" if is_demo else None,
            destination="Alexanderplatz" if is_demo else None,
            distance_m=2500.0 if is_demo else None,
            duration_s=360.0 if is_demo else None,
            geojson=(
                GeoJsonLineString(
                    type="LineString",
                    coordinates=[
                        (13.3777, 52.5163),
                        (13.3889, 52.5170),
                        (13.4132, 52.5219),
                    ],
                )
                if is_demo
                else None
            ),
        ),
        media=MediaState(
            source_app="ANDROID MEDIA" if is_demo else None,
            permission_granted=is_demo,
            title="Nightline Autobahn" if is_demo else None,
            artist="Klangwerk Süd" if is_demo else None,
            album="Autobahn Sessions" if is_demo else None,
            playback_state="playing" if is_demo else "none",
            position_ms=48_000 if is_demo else None,
            duration_ms=215_000 if is_demo else None,
            playback_speed=1.0 if is_demo else None,
            pos_monotonic_ms=48_000 if is_demo else None,
            receipt_ts_ms=now_ms if is_demo else None,
            supported_actions=["play", "pause", "next", "prev", "seek"] if is_demo else [],
            volume_pct=68.0 if is_demo else None,
            max_volume_steps=15,
            artwork_id=None,
            artwork_url=None,
        ),
        notifications=NotificationsState(
            incoming_call=None,
            active=(
                [
                    NotificationItem(
                        id="demo-notif-1",
                        lifecycle="posted",
                        category="system",
                        source="Cockpit",
                        priority="normal",
                        sender=None,
                        title="Bluetooth connected",
                        preview="Pixel 8 Pro",
                        private=False,
                        ts_ms=now_ms - 30_000,
                        expires_ms=None,
                    )
                ]
                if is_demo
                else []
            ),
            history=[],
            warnings=(
                [
                    WarningItem(
                        id="demo-warn-1",
                        category="sensor",
                        severity="info",
                        message="Engine temperature sensor not configured",
                        ts_ms=now_ms,
                        active=True,
                    )
                ]
                if is_demo
                else []
            ),
        ),
        capabilities=CapabilitiesState(
            protocol_version=1,
            supported_commands=SUPPORTED_COMMANDS,
            android_permissions=AndroidPermissions(
                location=is_demo,
                notifications=is_demo,
                gps_available=is_demo,
            ),
            sensors=SensorCapabilities(
                fuel=is_demo,
                battery=is_demo,
                engine_temp=False,
            ),
            preconditions={
                "MEDIA_SEEK": "requires active media duration_ms > 0",
                "STOP_NAV": "requires active navigation",
            },
        ),
    )


class CockpitStateManager:
    def __init__(self, source_mode: str = "demo") -> None:
        self.session_id = f"sess-{uuid.uuid4().hex[:8]}"
        self.rev = 1
        self.start_time = time.monotonic()
        self.source_mode = source_mode
        self.snapshot = build_initial_snapshot(source_mode)
        self.trip_accumulator = TripAccumulator(
            total_distance_m=self.snapshot.vehicle.trip_distance_m
        )
        self.warning_engine = WarningEngine()
        self.snapshot.notifications.warnings = self.warning_engine.evaluate(self.snapshot)
        self.artwork_cache: dict[str, tuple[bytes, str]] = {}
        self._max_artwork_entries = 20

    def cache_artwork(self, artwork_id: str, data: bytes, content_type: str) -> None:
        if artwork_id in self.artwork_cache:
            self.artwork_cache.pop(artwork_id)
        elif len(self.artwork_cache) >= self._max_artwork_entries:
            oldest_key = next(iter(self.artwork_cache))
            self.artwork_cache.pop(oldest_key)
        self.artwork_cache[artwork_id] = (data, content_type)

    def make_snapshot_envelope(self) -> ServerEnvelope:
        return ServerEnvelope(
            v=PROTOCOL_VERSION,
            type="snapshot",
            session_id=self.session_id,
            rev=self.rev,
            ts_ms=int(time.time() * 1000),
            payload=self.snapshot.model_dump(mode="json"),
        )

    def make_heartbeat_envelope(self) -> ServerEnvelope:
        return ServerEnvelope(
            v=PROTOCOL_VERSION,
            type="heartbeat",
            session_id=self.session_id,
            rev=self.rev,
            ts_ms=int(time.time() * 1000),
            payload={"uptime_s": round(time.monotonic() - self.start_time, 1)},
        )

    def apply_patch(self, patch: CockpitStatePatch) -> ServerEnvelope:
        self.rev += 1
        data = patch.model_dump(exclude_unset=True)
        for key, value in data.items():
            if value is not None:
                setattr(self.snapshot, key, getattr(patch, key))
        if "vehicle" in data and patch.vehicle is not None:
            derived_trip = self.trip_accumulator.update(
                self.snapshot.vehicle, self.snapshot.connection
            )
            self.snapshot.vehicle = self.snapshot.vehicle.model_copy(
                update={"trip_distance_m": derived_trip}
            )
            patch.vehicle = self.snapshot.vehicle
        elif "connection" in data and patch.connection is not None:
            if not self.snapshot.connection.android_connected:
                self.trip_accumulator.clear_anchor()
        if any(k in data for k in ("connection", "vehicle", "sensors")):
            self.snapshot.notifications.warnings = self.warning_engine.evaluate(
                self.snapshot
            )
            patch.notifications = self.snapshot.notifications
        return ServerEnvelope(
            v=PROTOCOL_VERSION,
            type="state_patch",
            session_id=self.session_id,
            rev=self.rev,
            ts_ms=int(time.time() * 1000),
            payload=patch.model_dump(mode="json", exclude_unset=True),
        )

    def handle_command(
        self, req_id: str, cmd: str, args: dict[str, Any]
    ) -> tuple[CommandResultPayload, CockpitStatePatch | None]:
        if cmd not in SUPPORTED_COMMANDS:
            return (
                CommandResultPayload(
                    req_id=req_id,
                    cmd=cmd,
                    status="unsupported",
                    ok=False,
                    code="UNSUPPORTED_COMMAND",
                    message=f"Command {cmd} is not supported",
                    data=None,
                ),
                None,
            )

        if self.source_mode != "demo" and not self.snapshot.connection.android_connected:
            return (
                CommandResultPayload(
                    req_id=req_id,
                    cmd=cmd,
                    status="rejected",
                    ok=False,
                    code="ANDROID_DISCONNECTED",
                    message="Android device is not connected",
                    data=None,
                ),
                None,
            )

        media = self.snapshot.media.model_copy()
        nav = self.snapshot.navigation.model_copy()

        if cmd == "MEDIA_PLAY":
            media.playback_state = "playing"
            return (
                CommandResultPayload(
                    req_id=req_id,
                    cmd=cmd,
                    status="confirmed",
                    ok=True,
                    code=None,
                    message="Playback started",
                    data=None,
                ),
                CockpitStatePatch(media=media),
            )
        if cmd == "MEDIA_PAUSE":
            media.playback_state = "paused"
            return (
                CommandResultPayload(
                    req_id=req_id,
                    cmd=cmd,
                    status="confirmed",
                    ok=True,
                    code=None,
                    message="Playback paused",
                    data=None,
                ),
                CockpitStatePatch(media=media),
            )
        if cmd == "MEDIA_SET_VOLUME":
            vol_pct = float(args.get("volume_pct", 50))
            max_steps = media.max_volume_steps or 15
            step = volume_pct_to_android_step(vol_pct, max_steps)
            media.volume_pct = round(max(0.0, min(100.0, vol_pct)), 1)
            return (
                CommandResultPayload(
                    req_id=req_id,
                    cmd=cmd,
                    status="confirmed",
                    ok=True,
                    code=None,
                    message="Volume updated",
                    data={
                        "volume_pct": media.volume_pct,
                        "android_step": step,
                        "max_steps": max_steps,
                    },
                ),
                CockpitStatePatch(media=media),
            )
        if cmd == "MEDIA_SEEK":
            pos_ms = int(args.get("pos_ms", args.get("position_ms", 0)))
            media.position_ms = max(0, pos_ms)
            return (
                CommandResultPayload(
                    req_id=req_id,
                    cmd=cmd,
                    status="confirmed",
                    ok=True,
                    code=None,
                    message="Seek applied",
                    data={"pos_ms": media.position_ms},
                ),
                CockpitStatePatch(media=media),
            )
        if cmd in ("MUTE_NAV", "UNMUTE_NAV"):
            nav.muted = cmd == "MUTE_NAV"
            return (
                CommandResultPayload(
                    req_id=req_id,
                    cmd=cmd,
                    status="confirmed",
                    ok=True,
                    code=None,
                    message="Navigation audio updated",
                    data={"muted": nav.muted},
                ),
                CockpitStatePatch(navigation=nav),
            )
        if cmd == "STOP_NAV":
            nav.active = False
            return (
                CommandResultPayload(
                    req_id=req_id,
                    cmd=cmd,
                    status="confirmed",
                    ok=True,
                    code=None,
                    message="Navigation stopped",
                    data=None,
                ),
                CockpitStatePatch(navigation=nav),
            )

        return (
            CommandResultPayload(
                req_id=req_id,
                cmd=cmd,
                status="confirmed",
                ok=True,
                code=None,
                message="OK",
                data=None,
            ),
            None,
        )
