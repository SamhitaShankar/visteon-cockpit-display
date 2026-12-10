"""Raspberry Pi BlueZ BLE GATT Server & Android BLE session controller."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .android_protocol_mapper import map_android_envelope_to_patch
from .artwork_transfer import ArtworkTransferReceiver
from .ble_protocol import (
    CHAR_COMMAND_NOTIFY_UUID,
    CHAR_COMMAND_RESULT_WRITE_UUID,
    CHAR_DEVICE_INFO_READ_UUID,
    CHAR_TELEMETRY_WRITE_UUID,
    MIN_ATT_PAYLOAD_BYTES,
    SERVICE_UUID,
    BlePacketReassembler,
    compute_att_payload_size,
    decode_android_envelope,
    encode_command_envelope,
    encode_pi_device_info,
    fragment_message,
)
from .models import CockpitStatePatch, CommandResultPayload, RouteState
from .route_transfer import RouteTransferReceiver
from .state_manager import CockpitStateManager

logger = logging.getLogger("visteon.ble")


DEFAULT_GATT_BASE_HANDLE = 0x0040


@dataclass(frozen=True)
class GattHandleLayout:
    """Deterministic BlueZ GATT handle layout accounting for decls, values, and CCCD."""

    service_handle: int
    telemetry_handle: int
    command_notify_handle: int
    command_result_handle: int
    device_info_handle: int

    def as_dict(self) -> dict[str, int]:
        return {
            "service": self.service_handle,
            "telemetry": self.telemetry_handle,
            "command_notify": self.command_notify_handle,
            "command_result": self.command_result_handle,
            "device_info": self.device_info_handle,
        }


def allocate_gatt_handles(base_handle: int = DEFAULT_GATT_BASE_HANDLE) -> GattHandleLayout:
    """Allocate non-overlapping uint16 ATT handles for Visteon GATT service and chars.

    In BlueZ src/gatt-database.c (database_add_chrc -> gatt_db_service_insert_characteristic),
    GattCharacteristic1.Handle is the characteristic VALUE handle; BlueZ places the
    Characteristic Declaration (0x2803) at value_handle - 1 and the auto-generated
    CCCD (0x2902) for notify/indicate characteristics at value_handle + 1.

    Layout from base_handle (e.g. 0x0040..0x0049):
      +0: GattService1 declaration
      +1: TelemetryWriteChar declaration (+2 value)
      +3: CommandNotifyChar declaration (+4 value, +5 BlueZ-managed CCCD 0x2902)
      +6: CommandResultWriteChar declaration (+7 value)
      +8: DeviceInfoReadChar declaration (+9 value)
    """
    if not (0x0001 <= base_handle <= 0xFFFF - 9):
        raise ValueError(
            f"GATT base_handle 0x{base_handle:04x} out of valid range 0x0001..0x{0xFFFF - 9:04x}"
        )
    layout = GattHandleLayout(
        service_handle=base_handle,
        telemetry_handle=base_handle + 2,
        command_notify_handle=base_handle + 4,
        command_result_handle=base_handle + 7,
        device_info_handle=base_handle + 9,
    )
    occupied = [
        base_handle,
        base_handle + 1,
        base_handle + 2,
        base_handle + 3,
        base_handle + 4,
        base_handle + 5,
        base_handle + 6,
        base_handle + 7,
        base_handle + 8,
        base_handle + 9,
    ]
    if len(set(occupied)) != 10 or max(occupied) > 0xFFFF:
        raise ValueError("GATT handle collision detected")
    return layout


@dataclass
class BleConfig:
    enabled: bool = False
    adapter: str = "hci0"
    local_name: str = "Visteon-Pi"
    auth_policy: str = "open_lab"  # "paired_or_allowlist" | "allowlist" | "open_lab"
    allowed_devices: set[str] = field(default_factory=set)
    gatt_base_handle: int = DEFAULT_GATT_BASE_HANDLE
    command_timeout_s: float = 5.0
    notify_pace_s: float = 0.015
    register_retries: int = 3
    register_retry_delay_s: float = 2.0

    @classmethod
    def from_env(cls) -> BleConfig:
        transport = os.getenv("VISTEON_TRANSPORT", "ble").strip().lower()
        enabled_env = os.getenv("VISTEON_BLE_ENABLED", "false").strip().lower()
        enabled = enabled_env == "true" and transport in ("ble", "auto")
        raw_allowed = os.getenv("VISTEON_BLE_ALLOWED_DEVICES", "")
        allowed = {
            item.strip().upper()
            for item in raw_allowed.split(",")
            if item.strip()
        }
        local_name = os.getenv("VISTEON_BLE_LOCAL_NAME", "Visteon-Pi").strip() or "Visteon-Pi"
        raw_base = os.getenv("VISTEON_BLE_GATT_BASE_HANDLE", "").strip()
        base_handle = DEFAULT_GATT_BASE_HANDLE
        if raw_base:
            try:
                base_handle = int(raw_base, 0)
            except ValueError:
                logger.warning("Invalid VISTEON_BLE_GATT_BASE_HANDLE=%r; using 0x%04x", raw_base, DEFAULT_GATT_BASE_HANDLE)
                base_handle = DEFAULT_GATT_BASE_HANDLE
        return cls(
            enabled=enabled,
            adapter=os.getenv("VISTEON_BLE_ADAPTER", "hci0").strip() or "hci0",
            local_name=local_name[:20],
            auth_policy=os.getenv("VISTEON_BLE_AUTH_POLICY", "open_lab").strip().lower(),
            allowed_devices=allowed,
            gatt_base_handle=base_handle,
        )


def _unwrap_dbus_variant(val: Any, default: Any = None) -> Any:
    if val is None:
        return default
    return getattr(val, "value", val)


@dataclass(frozen=True)
class DeviceAuthSnapshot:
    paired: bool
    bonded: bool
    trusted: bool
    blocked: bool
    address: str | None
    address_type: str | None
    fetched_monotonic: float


class BluezDeviceAuthorizer:
    """Resolves and caches authoritative org.bluez.Device1 properties over D-Bus."""

    def __init__(
        self,
        config: BleConfig,
        bus_getter: Callable[[], Any],
        cache_ttl_s: float = 10.0,
        log_interval_s: float = 10.0,
    ) -> None:
        self.config = config
        self._bus_getter = bus_getter
        self._cache_ttl_s = cache_ttl_s
        self._log_interval_s = log_interval_s
        self._cache: dict[str, DeviceAuthSnapshot] = {}
        self._last_log_monotonic: dict[tuple[str | None, bool, str | None], float] = {}

    def invalidate(self, device_path: str | None = None) -> None:
        if device_path is None:
            self._cache.clear()
        else:
            self._cache.pop(device_path, None)

    def _log_decision(
        self,
        device_path: str | None,
        authorized: bool,
        reason: str | None,
        snapshot: DeviceAuthSnapshot | None = None,
    ) -> None:
        now = time.monotonic()
        key = (device_path, authorized, reason)
        prev = self._last_log_monotonic.get(key)
        if prev is not None and (now - prev) < self._log_interval_s:
            return
        self._last_log_monotonic[key] = now
        if len(self._last_log_monotonic) > 128:
            self._last_log_monotonic.clear()
        if authorized:
            logger.info(
                "BLE device authorized (policy=%s, path=%s, paired=%s, bonded=%s, trusted=%s, addr_type=%s)",
                self.config.auth_policy,
                device_path,
                snapshot.paired if snapshot else None,
                snapshot.bonded if snapshot else None,
                snapshot.trusted if snapshot else None,
                snapshot.address_type if snapshot else None,
            )
        else:
            logger.warning(
                "BLE device rejected (policy=%s, path=%s, reason=%s, blocked=%s)",
                self.config.auth_policy,
                device_path,
                reason,
                snapshot.blocked if snapshot else None,
            )

    async def _fetch_device_snapshot(self, device_path: str) -> DeviceAuthSnapshot | None:
        now = time.monotonic()
        cached = self._cache.get(device_path)
        if cached is not None and (now - cached.fetched_monotonic) < self._cache_ttl_s:
            return cached

        bus = self._bus_getter()
        if bus is None:
            return None

        try:
            intro = await bus.introspect("org.bluez", device_path)
            proxy = bus.get_proxy_object("org.bluez", device_path, intro)
            props_iface = proxy.get_interface("org.freedesktop.DBus.Properties")
            raw_props = await props_iface.call_get_all("org.bluez.Device1")
        except Exception as exc:
            self._log_decision(device_path, False, f"dbus_lookup_failed:{type(exc).__name__}")
            return None

        if not isinstance(raw_props, dict):
            return None

        raw_addr = _unwrap_dbus_variant(raw_props.get("Address"), "")
        addr = str(raw_addr).strip().upper() if raw_addr else None
        raw_addr_type = _unwrap_dbus_variant(raw_props.get("AddressType"), "")
        addr_type = str(raw_addr_type).strip().lower() if raw_addr_type else None

        snap = DeviceAuthSnapshot(
            paired=bool(_unwrap_dbus_variant(raw_props.get("Paired"), False)),
            bonded=bool(_unwrap_dbus_variant(raw_props.get("Bonded"), False)),
            trusted=bool(_unwrap_dbus_variant(raw_props.get("Trusted"), False)),
            blocked=bool(_unwrap_dbus_variant(raw_props.get("Blocked"), False)),
            address=addr or None,
            address_type=addr_type or None,
            fetched_monotonic=now,
        )
        self._cache[device_path] = snap
        return snap

    async def resolve_and_authorize(
        self, device_path: str | None
    ) -> tuple[bool, bool, bool, str | None, str | None]:
        """Return (authorized, paired_or_trusted, blocked, resolved_address, reject_reason)."""
        policy = self.config.auth_policy
        if not device_path or not isinstance(device_path, str) or not device_path.startswith("/org/bluez/"):
            if policy == "open_lab":
                return (True, False, False, None, None)
            self._log_decision(device_path, False, "invalid_or_missing_device_path")
            return (False, False, False, None, "Unauthorized BLE device")

        snap = await self._fetch_device_snapshot(device_path)
        if snap is not None and snap.blocked:
            self._log_decision(device_path, False, "device_blocked", snap)
            return (False, False, True, snap.address, "Unauthorized BLE device (blocked)")

        if policy == "open_lab":
            addr = snap.address if snap else BleSessionController.extract_address_from_device_path(device_path)
            self._log_decision(device_path, True, None, snap)
            return (True, bool(snap and (snap.paired or snap.bonded or snap.trusted)), False, addr, None)

        if snap is None:
            # Fail closed when Device1 properties cannot be resolved under restrictive policy
            self._log_decision(device_path, False, "device_properties_unavailable")
            return (False, False, False, None, "Unauthorized BLE device")

        path_addr = BleSessionController.extract_address_from_device_path(device_path)
        resolved_addr = snap.address or path_addr
        paired_or_trusted = snap.paired or snap.bonded or snap.trusted

        allowed_set = self.config.allowed_devices
        in_allowlist = bool(
            (resolved_addr and resolved_addr in allowed_set)
            or (path_addr and path_addr in allowed_set)
            or (device_path.upper() in allowed_set)
        )

        if policy == "allowlist":
            authorized = in_allowlist
        elif policy == "paired_or_allowlist":
            authorized = paired_or_trusted or in_allowlist
        else:
            authorized = False

        reason = None if authorized else "not_paired_or_allowlisted"
        self._log_decision(device_path, authorized, reason, snap)
        return (
            authorized,
            paired_or_trusted,
            snap.blocked,
            resolved_addr,
            None if authorized else "Unauthorized BLE device",
        )


@dataclass
class _PendingBleCommand:
    req_id: str
    msg_id: int
    cmd: str
    sent_monotonic: float
    future: asyncio.Future[tuple[bool, str | None, str | None, dict[str, Any] | None]]


class BleSessionController:
    """Pure-Python BLE GATT session, authorization, reassembly, and command state."""

    def __init__(
        self,
        state_manager: CockpitStateManager,
        config: BleConfig,
        on_patch: Callable[[CockpitStatePatch], Awaitable[None]] | None = None,
        on_notify_packet: Callable[[bytes], Awaitable[None]] | None = None,
    ) -> None:
        self.state_manager = state_manager
        self.config = config
        self._on_patch = on_patch
        self._on_notify_packet = on_notify_packet

        self.adapter_available: bool = False
        self.gatt_registered: bool = False
        self.advertising_registered: bool = False
        self.notify_subscribed: bool = False
        self._readiness_probe_sent: bool = False

        self.active_device_path: str | None = None
        self.active_device_address: str | None = None
        self.negotiated_mtu: int | None = None
        self.advertised_target_mtu: int | None = None
        self.session_authorized: bool = False

        self._telemetry_reassembler = BlePacketReassembler()
        self._cmd_res_reassembler = BlePacketReassembler()
        self._route_receiver = RouteTransferReceiver()
        self._artwork_receiver = ArtworkTransferReceiver(state_manager.artwork_cache)
        self._next_msg_id: int = 1
        self._pending_cmds: dict[int, _PendingBleCommand] = {}
        self._send_lock = asyncio.Lock()

    def _allocate_msg_id(self) -> int:
        mid = self._next_msg_id
        self._next_msg_id = 1 if self._next_msg_id >= 0xFFFF else self._next_msg_id + 1
        return mid

    @staticmethod
    def extract_address_from_device_path(device_path: str | None) -> str | None:
        if not device_path:
            return None
        tail = device_path.rsplit("/", 1)[-1]
        if tail.startswith("dev_"):
            return tail[4:].replace("_", ":").upper()
        return None

    def is_device_authorized(
        self,
        device_path: str | None,
        paired_or_trusted: bool = False,
        blocked: bool = False,
        resolved_address: str | None = None,
    ) -> bool:
        if blocked:
            return False
        policy = self.config.auth_policy
        if policy == "open_lab":
            return True
        if not device_path:
            return False
        addr = resolved_address.upper() if resolved_address else self.extract_address_from_device_path(device_path)
        path_addr = self.extract_address_from_device_path(device_path)
        if addr and addr in self.config.allowed_devices:
            return True
        if path_addr and path_addr in self.config.allowed_devices:
            return True
        if device_path.upper() in self.config.allowed_devices:
            return True
        if policy == "paired_or_allowlist" and paired_or_trusted:
            return True
        return False

    def validate_and_bind_device(
        self,
        device_path: str | None,
        paired_or_trusted: bool = False,
        mtu: int | None = None,
        blocked: bool = False,
        resolved_address: str | None = None,
    ) -> tuple[bool, str | None]:
        if not self.is_device_authorized(
            device_path,
            paired_or_trusted=paired_or_trusted,
            blocked=blocked,
            resolved_address=resolved_address,
        ):
            return (False, "Unauthorized BLE device")

        if self.active_device_path is not None and device_path is not None:
            if self.active_device_path != device_path:
                return (False, "Another Android BLE session is already active")

        if self.active_device_path is None and device_path is not None:
            self.active_device_path = device_path
            self.active_device_address = (
                resolved_address.upper()
                if resolved_address
                else self.extract_address_from_device_path(device_path)
            )
            self.session_authorized = True

        if mtu is not None and mtu >= 23:
            self.negotiated_mtu = mtu

        return (True, None)

    def set_notify_subscribed(self, subscribed: bool) -> None:
        self.notify_subscribed = subscribed

    def read_device_info_bytes(self) -> bytes:
        return encode_pi_device_info(self.config.local_name)

    async def handle_telemetry_write(
        self,
        packet: bytes,
        device_path: str | None = None,
        paired_or_trusted: bool = False,
        mtu: int | None = None,
        blocked: bool = False,
        resolved_address: str | None = None,
    ) -> tuple[bool, str | None]:
        ok, err = self.validate_and_bind_device(
            device_path,
            paired_or_trusted=paired_or_trusted,
            mtu=mtu,
            blocked=blocked,
            resolved_address=resolved_address,
        )
        if not ok:
            return (False, err)

        res = self._telemetry_reassembler.on_packet_received(packet)
        if res.status == "pending":
            return (True, None)
        if res.status == "rejected" or res.payload is None:
            return (False, res.reason or "Rejected telemetry fragment")

        try:
            env = decode_android_envelope(res.payload)
        except (UnicodeDecodeError, ValueError) as exc:
            return (False, f"Invalid telemetry JSON: {exc}")

        msg_type = env.get("t")
        payload = env.get("p") if isinstance(env.get("p"), dict) else {}

        if msg_type == "dev_info":
            max_mtu = payload.get("max_mtu")
            if isinstance(max_mtu, int) and max_mtu >= 23:
                self.advertised_target_mtu = max_mtu
            if self.session_authorized and self.notify_subscribed and not self._readiness_probe_sent:
                self._readiness_probe_sent = True
                asyncio.create_task(self._send_readiness_ping())

        patch: CockpitStatePatch | None = None
        if msg_type == "route_meta":
            next_route = self._route_receiver.handle_meta(payload, self.state_manager.snapshot.route)
            if next_route is not None:
                patch = CockpitStatePatch(route=next_route)
        elif msg_type == "route_chunk":
            self._route_receiver.handle_chunk(payload)
        elif msg_type == "route_end":
            next_route = self._route_receiver.handle_end(payload, self.state_manager.snapshot.route)
            if next_route is not None:
                patch = CockpitStatePatch(route=next_route)
        elif msg_type == "route_clear":
            patch = CockpitStatePatch(route=self._route_receiver.handle_clear(payload))
        elif msg_type == "artwork_meta":
            self._artwork_receiver.handle_meta(payload)
        elif msg_type == "artwork_chunk":
            self._artwork_receiver.handle_chunk(payload)
        elif msg_type == "artwork_end":
            art_id = self._artwork_receiver.handle_end(payload)
            if art_id is not None and self.state_manager.snapshot.media.artwork_id == art_id:
                updated_media = self.state_manager.snapshot.media.model_copy(
                    update={"artwork_url": f"/api/artwork/{art_id}"}
                )
                patch = CockpitStatePatch(media=updated_media)
        else:
            patch = map_android_envelope_to_patch(
                env,
                self.state_manager.snapshot,
                artwork_cache=self.state_manager.artwork_cache,
                transport_hint="ble",
            )

        if patch is not None:
            # Ensure BLE transport is marked active in live mode
            if patch.connection is not None:
                patch.connection = patch.connection.model_copy(
                    update={"transport": "ble", "android_connected": True}
                )
            else:
                patch.connection = self.state_manager.snapshot.connection.model_copy(
                    update={"transport": "ble", "android_connected": True}
                )
            if self._on_patch is not None:
                await self._on_patch(patch)

        return (True, None)

    async def handle_command_result_write(
        self,
        packet: bytes,
        device_path: str | None = None,
        paired_or_trusted: bool = False,
        mtu: int | None = None,
        blocked: bool = False,
        resolved_address: str | None = None,
    ) -> tuple[bool, str | None]:
        ok, err = self.validate_and_bind_device(
            device_path,
            paired_or_trusted=paired_or_trusted,
            mtu=mtu,
            blocked=blocked,
            resolved_address=resolved_address,
        )
        if not ok:
            return (False, err)

        res = self._cmd_res_reassembler.on_packet_received(packet)
        if res.status == "pending":
            return (True, None)
        if res.status == "rejected" or res.payload is None:
            return (False, res.reason or "Rejected command result fragment")

        try:
            env = decode_android_envelope(res.payload)
        except (UnicodeDecodeError, ValueError) as exc:
            return (False, f"Invalid command result JSON: {exc}")

        if env.get("t") != "cmd_res":
            return (False, f"Unexpected message type on cmd_res char: {env.get('t')}")

        p = env["p"]
        req_id_int = p.get("req_id")
        if not isinstance(req_id_int, int):
            return (False, "Missing integer req_id in cmd_res")

        pending = self._pending_cmds.pop(req_id_int, None)
        if pending is not None and not pending.future.done():
            rtt_ms = round((time.monotonic() - pending.sent_monotonic) * 1000.0, 1)
            ok_flag = bool(p.get("ok", False))
            code = p.get("code") if isinstance(p.get("code"), str) else None
            msg = p.get("msg") if isinstance(p.get("msg"), str) else None
            data = p.get("data") if isinstance(p.get("data"), dict) else {}
            data = {**data, "rtt_ms": rtt_ms}
            pending.future.set_result((ok_flag, code, msg, data))

        # Reconcile optional embedded states from BleCommandResultPayload (dev_info, nav, media)
        if self._on_patch is not None:
            for sub_key, msg_type in (("dev_info", "dev_info"), ("nav", "nav_state"), ("media", "media_state")):
                sub_payload = p.get(sub_key)
                if isinstance(sub_payload, dict):
                    sub_patch = map_android_envelope_to_patch(
                        {"v": 1, "t": msg_type, "p": sub_payload},
                        self.state_manager.snapshot,
                        artwork_cache=self.state_manager.artwork_cache,
                        transport_hint="ble",
                    )
                    if sub_patch is not None:
                        await self._on_patch(sub_patch)

        return (True, None)

    async def send_command(
        self,
        cmd: str,
        args: dict[str, Any] | None = None,
    ) -> tuple[bool, str | None, str | None, dict[str, Any] | None]:
        if not self.session_authorized or self.active_device_path is None:
            return (False, "ANDROID_DISCONNECTED", "Android BLE device is not connected", None)
        if not self.notify_subscribed or self._on_notify_packet is None:
            return (False, "NOTIFY_NOT_READY", "Android has not subscribed to command notifications", None)

        loop = asyncio.get_running_loop()
        async with self._send_lock:
            msg_id = self._allocate_msg_id()
            try:
                raw_json = encode_command_envelope(msg_id, cmd, args)
                att_payload = (
                    compute_att_payload_size(self.negotiated_mtu)
                    if self.negotiated_mtu is not None
                    else MIN_ATT_PAYLOAD_BYTES
                )
                packets = fragment_message(msg_id, raw_json, att_payload_size=att_payload)
            except ValueError as exc:
                return (False, "ENCODE_ERROR", str(exc), None)

            fut: asyncio.Future[tuple[bool, str | None, str | None, dict[str, Any] | None]] = (
                loop.create_future()
            )
            self._pending_cmds[msg_id] = _PendingBleCommand(
                req_id=str(msg_id),
                msg_id=msg_id,
                cmd=cmd,
                sent_monotonic=time.monotonic(),
                future=fut,
            )

            try:
                for idx, pkt in enumerate(packets):
                    await self._on_notify_packet(pkt)
                    if idx < len(packets) - 1 and self.config.notify_pace_s > 0:
                        await asyncio.sleep(self.config.notify_pace_s)
            except Exception as exc:
                self._pending_cmds.pop(msg_id, None)
                return (False, "NOTIFY_FAILED", f"Failed to send BLE notification: {exc}", None)

        try:
            return await asyncio.wait_for(fut, timeout=self.config.command_timeout_s)
        except asyncio.TimeoutError:
            self._pending_cmds.pop(msg_id, None)
            return (False, "TIMED_OUT", f"BLE command {cmd} timed out", None)

    async def _send_readiness_ping(self) -> None:
        """Send a single non-blocking PING probe after dev_info when notifications are subscribed."""
        try:
            await self.send_command("PING")
        except Exception:
            pass

    async def handle_disconnect(self) -> None:
        self.active_device_path = None
        self.active_device_address = None
        self.negotiated_mtu = None
        self.advertised_target_mtu = None
        self.session_authorized = False
        self.notify_subscribed = False
        self._readiness_probe_sent = False
        self._telemetry_reassembler.reset()
        self._cmd_res_reassembler.reset()
        self._route_receiver.reset()
        self._artwork_receiver.reset()

        for msg_id, pending in list(self._pending_cmds.items()):
            if not pending.future.done():
                pending.future.set_result(
                    (False, "ANDROID_DISCONNECTED", "BLE device disconnected", None)
                )
            self._pending_cmds.pop(msg_id, None)

        # Invalidate stale Android telemetry in CockpitStateManager
        snap = self.state_manager.snapshot
        conn = snap.connection.model_copy(
            update={
                "android_connected": False,
                "android_available": False,
                "transport": "none",
                "device_name": None,
            }
        )
        veh = snap.vehicle.model_copy(
            update={
                "speed_kmh": None,
                "accel_mps2": None,
                "speed_limit_kmh": None,
                "speed_limit_valid": False,
                "lat": None,
                "lon": None,
                "heading_deg": None,
                "gps_accuracy_m": None,
                "gps_valid": False,
                "moving": False,
                "android_tracking": False,
            }
        )
        nav = snap.navigation.model_copy(
            update={
                "active": False,
                "session_id": None,
                "route_id": None,
                "instruction": None,
                "lanes": [],
                "step_distance_m": None,
                "remaining_distance_m": None,
                "remaining_time_s": None,
                "eta_ms": None,
            }
        )
        route = RouteState(available=False, transfer_status="idle")
        media = snap.media.model_copy(
            update={
                "source_app": None,
                "title": None,
                "artist": None,
                "album": None,
                "playback_state": "none",
                "position_ms": None,
                "duration_ms": None,
                "playback_speed": None,
                "pos_monotonic_ms": None,
                "receipt_ts_ms": None,
                "supported_actions": [],
                "artwork_id": None,
                "artwork_url": None,
            }
        )
        notifs = snap.notifications.model_copy(
            update={
                "incoming_call": None,
                "active": [],
            }
        )
        patch = CockpitStatePatch(
            connection=conn,
            vehicle=veh,
            navigation=nav,
            route=route,
            media=media,
            notifications=notifs,
        )
        if self._on_patch is not None:
            await self._on_patch(patch)


class BluezBleTransport:
    """BlueZ D-Bus GATT Server + LEAdvertisement1 lifecycle manager for Raspberry Pi."""

    APP_PATH = "/com/visteon/cockpit"
    SERVICE_PATH = "/com/visteon/cockpit/service0"
    ADV_PATH = "/com/visteon/cockpit/adv0"

    def __init__(
        self,
        state_manager: CockpitStateManager,
        config: BleConfig,
        on_patch: Callable[[CockpitStatePatch], Awaitable[None]],
    ) -> None:
        self.config = config
        self.session = BleSessionController(
            state_manager=state_manager,
            config=config,
            on_patch=on_patch,
            on_notify_packet=self._emit_command_notify,
        )
        self._bus: Any = None
        self._adapter_path = f"/org/bluez/{config.adapter}"
        self._cmd_char_iface: Any = None
        self._started = False
        self.handle_layout: GattHandleLayout = allocate_gatt_handles(config.gatt_base_handle)
        self.assigned_handles: dict[str, int] = {}
        self.last_gatt_error: str | None = None
        self.authorizer = BluezDeviceAuthorizer(config=config, bus_getter=lambda: self._bus)

    @classmethod
    def build_managed_objects_spec(
        cls,
        layout: GattHandleLayout,
        notify_encrypted: bool = False,
    ) -> dict[str, dict[str, dict[str, tuple[str, Any]]]]:
        """Pure-Python specification of ObjectManager paths, interfaces, and typed properties."""
        service_path = cls.SERVICE_PATH
        return {
            service_path: {
                "org.bluez.GattService1": {
                    "UUID": ("s", SERVICE_UUID),
                    "Primary": ("b", True),
                    "Handle": ("q", layout.service_handle),
                }
            },
            f"{service_path}/char0": {
                "org.bluez.GattCharacteristic1": {
                    "UUID": ("s", CHAR_TELEMETRY_WRITE_UUID),
                    "Service": ("o", service_path),
                    "Flags": ("as", ["write", "write-without-response"]),
                    "Handle": ("q", layout.telemetry_handle),
                }
            },
            f"{service_path}/char1": {
                "org.bluez.GattCharacteristic1": {
                    "UUID": ("s", CHAR_COMMAND_NOTIFY_UUID),
                    "Service": ("o", service_path),
                    "Flags": ("as", ["encrypt-notify"] if notify_encrypted else ["notify"]),
                    "Notifying": ("b", False),
                    "Handle": ("q", layout.command_notify_handle),
                }
            },
            f"{service_path}/char2": {
                "org.bluez.GattCharacteristic1": {
                    "UUID": ("s", CHAR_COMMAND_RESULT_WRITE_UUID),
                    "Service": ("o", service_path),
                    "Flags": ("as", ["write", "write-without-response"]),
                    "Handle": ("q", layout.command_result_handle),
                }
            },
            f"{service_path}/char3": {
                "org.bluez.GattCharacteristic1": {
                    "UUID": ("s", CHAR_DEVICE_INFO_READ_UUID),
                    "Service": ("o", service_path),
                    "Flags": ("as", ["read"]),
                    "Handle": ("q", layout.device_info_handle),
                }
            },
        }

    async def register_application_and_advertisement(
        self, gatt_mgr: Any, adv_mgr: Any
    ) -> bool:
        """Register GATT application first; only advertise after GATT registration succeeds."""
        self.last_gatt_error = None
        for attempt in range(1, self.config.register_retries + 1):
            try:
                await gatt_mgr.call_register_application(self.APP_PATH, {})
                self.session.gatt_registered = True
            except Exception as exc:
                self.session.gatt_registered = False
                self.last_gatt_error = f"GattManager1.RegisterApplication failed: {exc}"
                logger.warning(
                    "BlueZ GATT registration attempt %d/%d failed (base_handle=0x%04x): %s",
                    attempt,
                    self.config.register_retries,
                    self.handle_layout.service_handle,
                    exc,
                )
                if attempt < self.config.register_retries:
                    await asyncio.sleep(self.config.register_retry_delay_s)
                continue

            try:
                await adv_mgr.call_register_advertisement(self.ADV_PATH, {})
                self.session.advertising_registered = True
                self._started = True
                logger.info(
                    "BlueZ BLE GATT server & advertisement registered on %s (name=%s, requested_handles=%s, assigned_handles=%s)",
                    self.config.adapter,
                    self.config.local_name,
                    {k: f"0x{v:04x}" for k, v in self.handle_layout.as_dict().items()},
                    {k: f"0x{v:04x}" for k, v in self.assigned_handles.items()},
                )
                return True
            except Exception as exc:
                self.session.advertising_registered = False
                self.last_gatt_error = f"LEAdvertisingManager1.RegisterAdvertisement failed: {exc}"
                logger.warning(
                    "BlueZ advertisement registration attempt %d/%d failed: %s",
                    attempt,
                    self.config.register_retries,
                    exc,
                )
                try:
                    await gatt_mgr.call_unregister_application(self.APP_PATH)
                except Exception:
                    pass
                self.session.gatt_registered = False
                if attempt < self.config.register_retries:
                    await asyncio.sleep(self.config.register_retry_delay_s)

        return False

    def read_device_info_slice(
        self,
        offset: int = 0,
        mtu: int | None = None,
    ) -> tuple[bytes, str | None]:
        """Slice bootstrap DeviceInfo JSON safely for ATT Read / Read Blob requests."""
        data = self.session.read_device_info_bytes()
        if offset < 0 or offset > len(data):
            return (b"", "Invalid offset")
        if offset == len(data):
            return (b"", None)
        effective_mtu = mtu if (isinstance(mtu, int) and mtu >= 23) else self.session.negotiated_mtu
        if isinstance(effective_mtu, int) and effective_mtu >= 23:
            max_chunk = max(1, effective_mtu - 1)
            return (data[offset : offset + max_chunk], None)
        return (data[offset:], None)

    async def authorize_and_handle_telemetry_write(
        self, packet: bytes, options: dict[str, Any]
    ) -> tuple[bool, str | None]:
        dev_path = _unwrap_dbus_variant(options.get("device"))
        mtu = _unwrap_dbus_variant(options.get("mtu"))
        auth_ok, paired_or_trusted, blocked, resolved_addr, err = (
            await self.authorizer.resolve_and_authorize(dev_path)
        )
        if not auth_ok:
            return (False, err or "Unauthorized BLE device")
        return await self.session.handle_telemetry_write(
            packet,
            device_path=dev_path,
            paired_or_trusted=paired_or_trusted,
            mtu=mtu,
            blocked=blocked,
            resolved_address=resolved_addr,
        )

    async def authorize_and_handle_command_result_write(
        self, packet: bytes, options: dict[str, Any]
    ) -> tuple[bool, str | None]:
        dev_path = _unwrap_dbus_variant(options.get("device"))
        mtu = _unwrap_dbus_variant(options.get("mtu"))
        auth_ok, paired_or_trusted, blocked, resolved_addr, err = (
            await self.authorizer.resolve_and_authorize(dev_path)
        )
        if not auth_ok:
            return (False, err or "Unauthorized BLE device")
        return await self.session.handle_command_result_write(
            packet,
            device_path=dev_path,
            paired_or_trusted=paired_or_trusted,
            mtu=mtu,
            blocked=blocked,
            resolved_address=resolved_addr,
        )

    async def _emit_command_notify(self, packet: bytes) -> None:
        if self._cmd_char_iface is None:
            raise RuntimeError("Command notify characteristic is not exported")
        self._cmd_char_iface.send_notify(packet)

    @classmethod
    def create_message_bus(cls, bus_type: Any = None) -> Any:
        """Create a dbus-next MessageBus that suppresses SendReply.__exit__ None-return leaks.

        In dbus-next 0.2.3, BaseMessageBus._send_reply.<locals>.SendReply.__exit__
        calls self._exit(...) without returning True, causing MessageBus._make_method_handler
        done() callbacks to re-raise DBusError into asyncio's loop exception handler even
        after sending the D-Bus error reply.
        """
        from dbus_next import BusType  # type: ignore[import-not-found]
        from dbus_next.aio import MessageBus  # type: ignore[import-not-found]

        class _SendReplyProxy:
            def __init__(self, inner: Any) -> None:
                self._inner = inner

            def __call__(self, msg: Any) -> Any:
                return self._inner(msg)

            def __enter__(self) -> Any:
                return self._inner.__enter__()

            def __exit__(self, exc_type: Any, exc_value: Any, tb: Any) -> bool:
                self._inner.__exit__(exc_type, exc_value, tb)
                return exc_type is not None

            def send_error(self, exc: Any) -> Any:
                return self._inner.send_error(exc)

        class _SafeMethodMessageBus(MessageBus):
            def _make_method_handler(self, interface: Any, method_obj: Any) -> Any:
                inner_handler = super()._make_method_handler(interface, method_obj)
                if not asyncio.iscoroutinefunction(method_obj.fn):
                    return inner_handler

                def safe_handler(msg: Any, send_reply: Any) -> Any:
                    return inner_handler(msg, _SendReplyProxy(send_reply))

                return safe_handler

        return _SafeMethodMessageBus(bus_type=bus_type or BusType.SYSTEM)

    def export_gatt_interfaces(self, bus: Any) -> dict[str, Any]:
        """Instantiate and export all BlueZ GATT + ObjectManager + Advertisement interfaces."""
        from dbus_next import DBusError, Variant  # type: ignore[import-not-found]
        from dbus_next.service import (  # type: ignore[import-not-found]
            ServiceInterface,
            dbus_property,
            method,
            PropertyAccess,
        )

        transport_self = self
        session = self.session
        service_path = self.SERVICE_PATH
        adv_path = self.ADV_PATH
        local_name = self.config.local_name

        layout = self.handle_layout
        self.assigned_handles = dict(layout.as_dict())

        class GattService(ServiceInterface):
            def __init__(self) -> None:
                super().__init__("org.bluez.GattService1")
                self._handle = layout.service_handle

            @dbus_property(access=PropertyAccess.READ)
            def UUID(self) -> "s":  # type: ignore[name-defined]
                return SERVICE_UUID

            @dbus_property(access=PropertyAccess.READ)
            def Primary(self) -> "b":  # type: ignore[name-defined]
                return True

            @dbus_property(access=PropertyAccess.READWRITE)
            def Handle(self) -> "q":  # type: ignore[name-defined]
                return self._handle

            @Handle.setter
            def Handle(self, value: "q") -> None:  # type: ignore[name-defined]
                self._handle = int(value)
                transport_self.assigned_handles["service"] = self._handle

        class TelemetryWriteChar(ServiceInterface):
            def __init__(self) -> None:
                super().__init__("org.bluez.GattCharacteristic1")
                self._handle = layout.telemetry_handle

            @dbus_property(access=PropertyAccess.READ)
            def UUID(self) -> "s":  # type: ignore[name-defined]
                return CHAR_TELEMETRY_WRITE_UUID

            @dbus_property(access=PropertyAccess.READ)
            def Service(self) -> "o":  # type: ignore[name-defined]
                return service_path

            @dbus_property(access=PropertyAccess.READ)
            def Flags(self) -> "as":  # type: ignore[name-defined]
                return ["write", "write-without-response"]

            @dbus_property(access=PropertyAccess.READWRITE)
            def Handle(self) -> "q":  # type: ignore[name-defined]
                return self._handle

            @Handle.setter
            def Handle(self, value: "q") -> None:  # type: ignore[name-defined]
                self._handle = int(value)
                transport_self.assigned_handles["telemetry"] = self._handle

            @method()
            async def WriteValue(self, value: "ay", options: "a{sv}"):  # type: ignore[name-defined]
                try:
                    offset = _unwrap_dbus_variant(options.get("offset"), 0)
                    if offset != 0:
                        raise DBusError("org.bluez.Error.InvalidOffset", "Offset not supported")
                    ok, err = await transport_self.authorize_and_handle_telemetry_write(
                        bytes(value), options
                    )
                    if not ok:
                        if err and "Unauthorized" in err:
                            raise DBusError("org.bluez.Error.NotAuthorized", err)
                        raise DBusError("org.bluez.Error.Failed", err or "Write failed")
                except DBusError:
                    raise
                except Exception as exc:
                    logger.warning("Unexpected telemetry WriteValue error: %s", type(exc).__name__)
                    raise DBusError("org.bluez.Error.Failed", "Telemetry write failed")

        notify_flags = ["encrypt-notify"] if self.config.auth_policy == "paired_or_allowlist" else ["notify"]

        class CommandNotifyChar(ServiceInterface):
            def __init__(self) -> None:
                super().__init__("org.bluez.GattCharacteristic1")
                self._value: bytes = b""
                self._notifying: bool = False
                self._handle = layout.command_notify_handle

            @dbus_property(access=PropertyAccess.READ)
            def UUID(self) -> "s":  # type: ignore[name-defined]
                return CHAR_COMMAND_NOTIFY_UUID

            @dbus_property(access=PropertyAccess.READ)
            def Service(self) -> "o":  # type: ignore[name-defined]
                return service_path

            @dbus_property(access=PropertyAccess.READ)
            def Flags(self) -> "as":  # type: ignore[name-defined]
                return notify_flags

            @dbus_property(access=PropertyAccess.READWRITE)
            def Handle(self) -> "q":  # type: ignore[name-defined]
                return self._handle

            @Handle.setter
            def Handle(self, value: "q") -> None:  # type: ignore[name-defined]
                self._handle = int(value)
                transport_self.assigned_handles["command_notify"] = self._handle

            @dbus_property(access=PropertyAccess.READ)
            def Notifying(self) -> "b":  # type: ignore[name-defined]
                return self._notifying

            @dbus_property(access=PropertyAccess.READ)
            def Value(self) -> "ay":  # type: ignore[name-defined]
                return self._value

            @method()
            def StartNotify(self):
                # Note: BlueZ GattCharacteristic1.StartNotify() passes no device argument.
                # Command dispatch in BleSessionController.send_command() remains gated on
                # session.session_authorized (set only after an authorized WriteValue).
                self._notifying = True
                session.set_notify_subscribed(True)
                self.emit_properties_changed({"Notifying": True})

            @method()
            def StopNotify(self):
                self._notifying = False
                session.set_notify_subscribed(False)
                self.emit_properties_changed({"Notifying": False})

            def send_notify(self, payload: bytes) -> None:
                self._value = payload
                self.emit_properties_changed({"Value": payload})

        class CommandResultWriteChar(ServiceInterface):
            def __init__(self) -> None:
                super().__init__("org.bluez.GattCharacteristic1")
                self._handle = layout.command_result_handle

            @dbus_property(access=PropertyAccess.READ)
            def UUID(self) -> "s":  # type: ignore[name-defined]
                return CHAR_COMMAND_RESULT_WRITE_UUID

            @dbus_property(access=PropertyAccess.READ)
            def Service(self) -> "o":  # type: ignore[name-defined]
                return service_path

            @dbus_property(access=PropertyAccess.READ)
            def Flags(self) -> "as":  # type: ignore[name-defined]
                return ["write", "write-without-response"]

            @dbus_property(access=PropertyAccess.READWRITE)
            def Handle(self) -> "q":  # type: ignore[name-defined]
                return self._handle

            @Handle.setter
            def Handle(self, value: "q") -> None:  # type: ignore[name-defined]
                self._handle = int(value)
                transport_self.assigned_handles["command_result"] = self._handle

            @method()
            async def WriteValue(self, value: "ay", options: "a{sv}"):  # type: ignore[name-defined]
                try:
                    offset = _unwrap_dbus_variant(options.get("offset"), 0)
                    if offset != 0:
                        raise DBusError("org.bluez.Error.InvalidOffset", "Offset not supported")
                    ok, err = await transport_self.authorize_and_handle_command_result_write(
                        bytes(value), options
                    )
                    if not ok:
                        if err and "Unauthorized" in err:
                            raise DBusError("org.bluez.Error.NotAuthorized", err)
                        raise DBusError("org.bluez.Error.Failed", err or "Write failed")
                except DBusError:
                    raise
                except Exception as exc:
                    logger.warning("Unexpected cmd_res WriteValue error: %s", type(exc).__name__)
                    raise DBusError("org.bluez.Error.Failed", "Command result write failed")

        class DeviceInfoReadChar(ServiceInterface):
            def __init__(self) -> None:
                super().__init__("org.bluez.GattCharacteristic1")
                self._handle = layout.device_info_handle

            @dbus_property(access=PropertyAccess.READ)
            def UUID(self) -> "s":  # type: ignore[name-defined]
                return CHAR_DEVICE_INFO_READ_UUID

            @dbus_property(access=PropertyAccess.READ)
            def Service(self) -> "o":  # type: ignore[name-defined]
                return service_path

            @dbus_property(access=PropertyAccess.READ)
            def Flags(self) -> "as":  # type: ignore[name-defined]
                return ["read"]

            @dbus_property(access=PropertyAccess.READWRITE)
            def Handle(self) -> "q":  # type: ignore[name-defined]
                return self._handle

            @Handle.setter
            def Handle(self, value: "q") -> None:  # type: ignore[name-defined]
                self._handle = int(value)
                transport_self.assigned_handles["device_info"] = self._handle

            @method()
            def ReadValue(self, options: "a{sv}") -> "ay":  # type: ignore[name-defined]
                offset = _unwrap_dbus_variant(options.get("offset"), 0)
                mtu_opt = _unwrap_dbus_variant(options.get("mtu"))
                chunk, err = transport_self.read_device_info_slice(
                    offset=int(offset) if isinstance(offset, int) else -1,
                    mtu=int(mtu_opt) if isinstance(mtu_opt, int) else None,
                )
                if err is not None:
                    raise DBusError("org.bluez.Error.InvalidOffset", err)
                return chunk

        class ObjectManager(ServiceInterface):
            def __init__(self, managed: dict[str, dict[str, dict[str, Any]]]) -> None:
                super().__init__("org.freedesktop.DBus.ObjectManager")
                self._managed = managed

            @method()
            def GetManagedObjects(self) -> "a{oa{sa{sv}}}":  # type: ignore[name-defined]
                return self._managed

        class Advertisement(ServiceInterface):
            def __init__(self) -> None:
                super().__init__("org.bluez.LEAdvertisement1")

            @dbus_property(access=PropertyAccess.READ)
            def Type(self) -> "s":  # type: ignore[name-defined]
                return "peripheral"

            @dbus_property(access=PropertyAccess.READ)
            def ServiceUUIDs(self) -> "as":  # type: ignore[name-defined]
                return [SERVICE_UUID]

            @dbus_property(access=PropertyAccess.READ)
            def LocalName(self) -> "s":  # type: ignore[name-defined]
                return local_name

            @method()
            def Release(self):
                session.advertising_registered = False
                logger.info("BlueZ released LEAdvertisement1 %s", adv_path)

        svc = GattService()
        c0 = TelemetryWriteChar()
        c1 = CommandNotifyChar()
        c2 = CommandResultWriteChar()
        c3 = DeviceInfoReadChar()
        self._cmd_char_iface = c1

        spec = self.build_managed_objects_spec(
            layout,
            notify_encrypted=(self.config.auth_policy == "paired_or_allowlist"),
        )
        managed = {
            obj_path: {
                iface_name: {
                    prop_name: Variant(sig, val)
                    for prop_name, (sig, val) in props.items()
                }
                for iface_name, props in ifaces.items()
            }
            for obj_path, ifaces in spec.items()
        }

        om = ObjectManager(managed)
        adv = Advertisement()

        bus.export(self.APP_PATH, om)
        bus.export(service_path, svc)
        bus.export(f"{service_path}/char0", c0)
        bus.export(f"{service_path}/char1", c1)
        bus.export(f"{service_path}/char2", c2)
        bus.export(f"{service_path}/char3", c3)
        bus.export(adv_path, adv)
        return {
            "service": svc,
            "telemetry": c0,
            "command_notify": c1,
            "command_result": c2,
            "device_info": c3,
            "object_manager": om,
            "advertisement": adv,
        }

    async def start(self) -> bool:
        session = self.session
        if not self.config.enabled:
            logger.info("BLE GATT transport disabled by configuration")
            return False

        try:
            from dbus_next import BusType  # type: ignore[import-not-found]
        except Exception as exc:
            logger.warning("dbus-next unavailable; BLE GATT server disabled: %s", exc)
            return False

        try:
            self._bus = await self.create_message_bus(BusType.SYSTEM).connect()
        except Exception as exc:
            logger.warning("Could not connect to system D-Bus for BlueZ: %s", exc)
            return False

        service_path = self.SERVICE_PATH
        adv_path = self.ADV_PATH
        self.export_gatt_interfaces(self._bus)

        # Verify GattManager1 & LEAdvertisingManager1 on adapter and register with bounded retries
        try:
            intro = await self._bus.introspect("org.bluez", self._adapter_path)
            proxy = self._bus.get_proxy_object("org.bluez", self._adapter_path, intro)
            gatt_mgr = proxy.get_interface("org.bluez.GattManager1")
            adv_mgr = proxy.get_interface("org.bluez.LEAdvertisingManager1")
            session.adapter_available = True
        except Exception as exc:
            logger.warning("BlueZ adapter %s unavailable: %s", self.config.adapter, exc)
            await self.stop()
            return False

        try:
            await self._watch_bluez_device_signals(self._bus)
        except Exception as exc:
            logger.warning("Could not subscribe to BlueZ device changes: %s", exc)
            await self.stop()
            return False

        if await self.register_application_and_advertisement(gatt_mgr, adv_mgr):
            return True

        await self.stop()
        return False

    async def _watch_bluez_device_signals(self, bus: Any) -> None:
        from dbus_next import MessageType

        daemon_name = "org.freedesktop.DBus"
        daemon_path = "/org/freedesktop/DBus"
        intro = await bus.introspect(daemon_name, daemon_path)
        daemon = bus.get_proxy_object(daemon_name, daemon_path, intro).get_interface(daemon_name)
        bluez_owner = await daemon.call_get_name_owner("org.bluez")
        session = self.session
        device_prefix = f"{self._adapter_path}/dev_"

        def _on_dbus_message(msg: Any) -> bool:
            if msg.message_type != MessageType.SIGNAL or msg.sender != bluez_owner:
                return False
            try:
                member = getattr(msg, "member", None)
                iface = getattr(msg, "interface", None)
                path = getattr(msg, "path", None)
                body = getattr(msg, "body", None)

                if (
                    member == "PropertiesChanged"
                    and iface == "org.freedesktop.DBus.Properties"
                    and isinstance(body, (list, tuple))
                    and len(body) >= 2
                    and body[0] == "org.bluez.Device1"
                    and isinstance(path, str)
                    and path.startswith(device_prefix)
                ):
                    self.authorizer.invalidate(path)
                    changed = body[1]
                    if isinstance(changed, dict) and path == session.active_device_path and session.session_authorized:
                        conn_val = _unwrap_dbus_variant(changed.get("Connected"))
                        blocked_val = _unwrap_dbus_variant(changed.get("Blocked"))
                        if conn_val is False or blocked_val is True:
                            asyncio.create_task(session.handle_disconnect())
                        elif (
                            self.config.auth_policy == "paired_or_allowlist"
                            and ("Paired" in changed or "Bonded" in changed or "Trusted" in changed)
                        ):
                            async def _recheck_auth() -> None:
                                ok, *_ = await self.authorizer.resolve_and_authorize(path)
                                if not ok and session.active_device_path == path:
                                    await session.handle_disconnect()

                            asyncio.create_task(_recheck_auth())

                elif (
                    member == "InterfacesRemoved"
                    and iface == "org.freedesktop.DBus.ObjectManager"
                    and isinstance(body, (list, tuple))
                    and len(body) >= 2
                    and isinstance(body[0], str)
                ):
                    removed_path = body[0]
                    if removed_path.startswith(device_prefix) and "org.bluez.Device1" in (body[1] or ()):
                        self.authorizer.invalidate(removed_path)
                        if removed_path == session.active_device_path and session.session_authorized:
                            asyncio.create_task(session.handle_disconnect())
            except Exception:
                pass
            return False

        bus.add_message_handler(_on_dbus_message)
        # Adding a local handler does not subscribe this connection to broadcast signals.
        for criteria in (
            "interface='org.freedesktop.DBus.Properties',member='PropertiesChanged',"
            f"path_namespace='{self._adapter_path}',arg0='org.bluez.Device1'",
            "interface='org.freedesktop.DBus.ObjectManager',member='InterfacesRemoved'",
        ):
            await daemon.call_add_match(f"type='signal',sender='{bluez_owner}',{criteria}")

    async def stop(self) -> None:
        if self._bus is not None:
            try:
                intro = await self._bus.introspect("org.bluez", self._adapter_path)
                proxy = self._bus.get_proxy_object("org.bluez", self._adapter_path, intro)
                if self.session.advertising_registered:
                    adv_mgr = proxy.get_interface("org.bluez.LEAdvertisingManager1")
                    await adv_mgr.call_unregister_advertisement(self.ADV_PATH)
                if self.session.gatt_registered:
                    gatt_mgr = proxy.get_interface("org.bluez.GattManager1")
                    await gatt_mgr.call_unregister_application(self.APP_PATH)
            except Exception:
                pass
            try:
                self._bus.disconnect()
            except Exception:
                pass
            self._bus = None

        self.session.gatt_registered = False
        self.session.advertising_registered = False
        self._started = False
        self.authorizer.invalidate()
        await self.session.handle_disconnect()
