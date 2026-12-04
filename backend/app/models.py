"""Pydantic v2 models for the Pi-to-browser Cockpit Protocol v1."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


PROTOCOL_VERSION = 1
MAX_WS_MESSAGE_BYTES = 262_144

TransportType = Literal["rfcomm", "ble", "demo", "fixture", "none"]
SourceMode = Literal["live", "demo", "simulated", "fixture"]
PlaybackState = Literal["playing", "paused", "stopped", "buffering", "none"]
CommandStatus = Literal[
    "accepted", "dispatched", "confirmed", "rejected", "unsupported", "timed_out"
]
SupportedCommand = Literal[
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


class ConnectionState(BaseModel):
    pi_connected: bool
    android_connected: bool
    transport: TransportType
    device_name: str | None = None
    protocol_compatible: bool
    last_comm_ms: int | None = None
    android_available: bool
    sensors_available: bool
    source_mode: SourceMode


class VehicleState(BaseModel):
    speed_kmh: float | None = Field(default=None, ge=0)
    accel_mps2: float | None = None
    speed_limit_kmh: float | None = Field(default=None, ge=0)
    speed_limit_valid: bool
    speed_limit_source: str | None = None
    trip_distance_m: float = Field(ge=0)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    heading_deg: float | None = Field(default=None, ge=0, le=360)
    gps_accuracy_m: float | None = Field(default=None, ge=0)
    gps_valid: bool
    gps_ts_ms: int | None = Field(default=None, ge=0)
    moving: bool
    android_tracking: bool
    simulated: bool


class SensorReading(BaseModel):
    value: float | None = None
    unit: Literal["%", "°C"]
    available: bool
    valid: bool
    source: str
    sample_ts_ms: int | None = Field(default=None, ge=0)
    fresh: bool


class SensorsState(BaseModel):
    fuel: SensorReading
    battery: SensorReading
    engine_temp: SensorReading


class LaneGuidance(BaseModel):
    directions: list[str]
    active: bool


class NavigationState(BaseModel):
    active: bool
    session_id: str | None = None
    route_id: str | None = None
    route_rev: int | None = Field(default=None, ge=0)
    destination: str | None = None
    current_road: str | None = None
    next_road: str | None = None
    maneuver_type: str | None = None
    maneuver_modifier: str | None = None
    instruction: str | None = None
    lanes: list[LaneGuidance] = Field(default_factory=list)
    roundabout_exit: int | None = Field(default=None, gt=0)
    step_distance_m: float | None = Field(default=None, ge=0)
    remaining_distance_m: float | None = Field(default=None, ge=0)
    remaining_time_s: float | None = Field(default=None, ge=0)
    eta_ms: int | None = Field(default=None, ge=0)
    route_distance_traveled_m: float | None = Field(default=None, ge=0)
    progress_pct: float | None = Field(default=None, ge=0, le=100)
    rerouting: bool
    arrived: bool
    muted: bool


class GeoJsonLineString(BaseModel):
    type: Literal["LineString"] = "LineString"
    coordinates: list[tuple[float, float]] = Field(min_length=2)


class RouteState(BaseModel):
    session_id: str | None = None
    route_id: str | None = None
    rev: int | None = Field(default=None, ge=0)
    available: bool
    transfer_status: Literal["idle", "transferring", "complete", "error"]
    origin: str | None = None
    destination: str | None = None
    distance_m: float | None = Field(default=None, ge=0)
    duration_s: float | None = Field(default=None, ge=0)
    geojson: GeoJsonLineString | None = None


class MediaState(BaseModel):
    source_app: str | None = None
    permission_granted: bool
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    playback_state: PlaybackState
    position_ms: int | None = Field(default=None, ge=0)
    duration_ms: int | None = Field(default=None, ge=0)
    playback_speed: float | None = Field(default=None, ge=0)
    pos_monotonic_ms: int | None = Field(default=None, ge=0)
    receipt_ts_ms: int | None = Field(default=None, ge=0)
    supported_actions: list[str] = Field(default_factory=list)
    volume_pct: float | None = Field(default=None, ge=0, le=100)
    max_volume_steps: int | None = Field(default=None, gt=0)
    artwork_id: str | None = None
    artwork_url: str | None = None


class NotificationItem(BaseModel):
    id: str
    lifecycle: Literal["posted", "updated", "removed"]
    category: Literal["call", "message", "navigation", "media", "system", "warning"]
    source: str
    priority: Literal["low", "normal", "high", "urgent"]
    sender: str | None = None
    title: str | None = None
    preview: str | None = None
    private: bool
    ts_ms: int = Field(ge=0)
    expires_ms: int | None = Field(default=None, ge=0)
    dismissed_locally: bool = False


class WarningItem(BaseModel):
    id: str
    category: Literal["driving", "sensor", "gps", "connection"]
    severity: Literal["info", "warning", "critical"]
    message: str
    ts_ms: int = Field(ge=0)
    active: bool


class NotificationsState(BaseModel):
    incoming_call: NotificationItem | None = None
    active: list[NotificationItem] = Field(default_factory=list)
    history: list[NotificationItem] = Field(default_factory=list, max_length=50)
    warnings: list[WarningItem] = Field(default_factory=list)


class AndroidPermissions(BaseModel):
    location: bool
    notifications: bool
    gps_available: bool


class SensorCapabilities(BaseModel):
    fuel: bool
    battery: bool
    engine_temp: bool


class CapabilitiesState(BaseModel):
    protocol_version: Literal[1] = 1
    supported_commands: list[SupportedCommand]
    android_permissions: AndroidPermissions
    sensors: SensorCapabilities
    preconditions: dict[str, str] = Field(default_factory=dict)


class CockpitSnapshot(BaseModel):
    connection: ConnectionState
    vehicle: VehicleState
    sensors: SensorsState
    navigation: NavigationState
    route: RouteState
    media: MediaState
    notifications: NotificationsState
    capabilities: CapabilitiesState


class CockpitStatePatch(BaseModel):
    connection: ConnectionState | None = None
    vehicle: VehicleState | None = None
    sensors: SensorsState | None = None
    navigation: NavigationState | None = None
    route: RouteState | None = None
    media: MediaState | None = None
    notifications: NotificationsState | None = None
    capabilities: CapabilitiesState | None = None


class CommandResultPayload(BaseModel):
    req_id: str
    cmd: str
    status: CommandStatus
    ok: bool
    code: str | None = None
    message: str | None = None
    data: dict[str, Any] | None = None


class ServerEnvelope(BaseModel):
    v: Literal[1] = 1
    type: Literal["snapshot", "state_patch", "heartbeat", "cmd_res", "protocol_error"]
    session_id: str
    rev: int = Field(ge=0)
    ts_ms: int = Field(ge=0)
    payload: dict[str, Any]


class BrowserCommandPayload(BaseModel):
    cmd: SupportedCommand
    args: dict[str, Any] = Field(default_factory=dict)


class BrowserMessage(BaseModel):
    v: Literal[1] = 1
    type: Literal["cmd", "ping", "request_sync"]
    req_id: str = Field(min_length=1)
    ts_ms: int = Field(ge=0)
    payload: dict[str, Any]
