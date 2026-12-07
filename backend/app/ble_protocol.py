"""Frozen Android BLE GATT binary fragmentation and JSON envelope codec."""

from __future__ import annotations

import json
import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

PROTOCOL_VERSION = 1

SERVICE_UUID = "7a540001-5649-5354-454f-4e424c450001"
CHAR_TELEMETRY_WRITE_UUID = "7a540002-5649-5354-454f-4e424c450001"
CHAR_COMMAND_NOTIFY_UUID = "7a540003-5649-5354-454f-4e424c450001"
CHAR_COMMAND_RESULT_WRITE_UUID = "7a540004-5649-5354-454f-4e424c450001"
CHAR_DEVICE_INFO_READ_UUID = "7a540005-5649-5354-454f-4e424c450001"
CCCD_UUID = "00002902-0000-1000-8000-00805f9b34fb"

DEFAULT_MTU = 23
TARGET_MTU = 247
ATT_OVERHEAD_BYTES = 3
MIN_ATT_PAYLOAD_BYTES = 20
MAX_ATT_PAYLOAD_BYTES = 512

FRAME_HEADER_BYTES = 6
FRAME_FLAG_START = 0x01
FRAME_FLAG_END = 0x02

MAX_MESSAGE_BYTES = 1024
MAX_CHUNKS = 128
MAX_INFLIGHT_ASSEMBLIES = 4
DUPLICATE_MSG_WINDOW = 64
REASSEMBLY_TIMEOUT_MS = 5000


def compute_att_payload_size(mtu: int | None) -> int:
    if mtu is None or mtu < DEFAULT_MTU:
        return MIN_ATT_PAYLOAD_BYTES
    return max(MIN_ATT_PAYLOAD_BYTES, min(MAX_ATT_PAYLOAD_BYTES, mtu - ATT_OVERHEAD_BYTES))


def fragment_message(
    message_id: int,
    payload: bytes,
    att_payload_size: int = MIN_ATT_PAYLOAD_BYTES,
) -> list[bytes]:
    """Fragment a logical UTF-8 JSON message using the 6-byte Android BLE header."""
    if not (1 <= message_id <= 0xFFFF):
        raise ValueError(f"message_id must be 1..65535, got {message_id}")
    if not payload or len(payload) > MAX_MESSAGE_BYTES:
        raise ValueError(f"payload size {len(payload)} out of bounds (1..{MAX_MESSAGE_BYTES})")

    effective_att = max(MIN_ATT_PAYLOAD_BYTES, min(MAX_ATT_PAYLOAD_BYTES, att_payload_size))
    max_chunk_data = effective_att - FRAME_HEADER_BYTES
    if max_chunk_data <= 0:
        raise ValueError("att_payload_size too small for 6-byte header")

    chunk_count = math.ceil(len(payload) / max_chunk_data)
    if not (1 <= chunk_count <= MAX_CHUNKS):
        raise ValueError(f"chunk_count {chunk_count} exceeds limit {MAX_CHUNKS}")

    packets: list[bytes] = []
    offset = 0
    for chunk_idx in range(chunk_count):
        end = min(offset + max_chunk_data, len(payload))
        flags = 0
        if chunk_idx == 0:
            flags |= FRAME_FLAG_START
        if chunk_idx == chunk_count - 1:
            flags |= FRAME_FLAG_END

        header = bytes(
            [
                PROTOCOL_VERSION & 0xFF,
                (message_id >> 8) & 0xFF,
                message_id & 0xFF,
                chunk_idx & 0xFF,
                chunk_count & 0xFF,
                flags & 0xFF,
            ]
        )
        packets.append(header + payload[offset:end])
        offset = end
    return packets


@dataclass
class _PendingAssembly:
    chunk_count: int
    created_at_ms: int
    chunks: list[bytes | None] = field(init=False)
    received_count: int = 0
    total_bytes: int = 0

    def __post_init__(self) -> None:
        self.chunks = [None] * self.chunk_count


@dataclass(frozen=True)
class ReassemblyResult:
    status: str  # "complete" | "pending" | "rejected"
    message_id: int | None = None
    payload: bytes | None = None
    reason: str | None = None


class BlePacketReassembler:
    """Bounded, monotonic-timeout-guarded BLE binary fragment reassembler."""

    def __init__(self, clock_ms: Callable[[], int] | None = None) -> None:
        self._clock_ms = clock_ms or (lambda: int(time.monotonic() * 1000))
        self._pending: dict[int, _PendingAssembly] = {}
        self._completed_ids: deque[int] = deque(maxlen=DUPLICATE_MSG_WINDOW)

    def reset(self) -> None:
        self._pending.clear()
        self._completed_ids.clear()

    def _prune_expired(self, now_ms: int) -> None:
        expired = [
            msg_id
            for msg_id, asm in self._pending.items()
            if now_ms - asm.created_at_ms > REASSEMBLY_TIMEOUT_MS
        ]
        for msg_id in expired:
            self._pending.pop(msg_id, None)

    def on_packet_received(self, packet: bytes) -> ReassemblyResult:
        now_ms = self._clock_ms()
        self._prune_expired(now_ms)

        if len(packet) <= FRAME_HEADER_BYTES:
            return ReassemblyResult("rejected", reason=f"Packet too short ({len(packet)} B)")

        version = packet[0]
        if version != PROTOCOL_VERSION:
            return ReassemblyResult("rejected", reason=f"Unsupported frame version {version}")

        message_id = (packet[1] << 8) | packet[2]
        if message_id == 0:
            return ReassemblyResult("rejected", reason="Invalid message_id=0")

        chunk_idx = packet[3]
        chunk_count = packet[4]
        flags = packet[5]

        if chunk_count == 0 or chunk_count > MAX_CHUNKS:
            return ReassemblyResult("rejected", reason=f"Invalid chunk_count={chunk_count}")
        if chunk_idx >= chunk_count:
            return ReassemblyResult("rejected", reason=f"chunk_idx {chunk_idx} >= chunk_count {chunk_count}")

        expect_start = chunk_idx == 0
        expect_end = chunk_idx == chunk_count - 1
        has_start = (flags & FRAME_FLAG_START) != 0
        has_end = (flags & FRAME_FLAG_END) != 0
        if expect_start != has_start or expect_end != has_end:
            return ReassemblyResult(
                "rejected",
                reason=f"Frame boundary flags mismatch at idx={chunk_idx}/{chunk_count}",
            )

        if message_id in self._completed_ids:
            return ReassemblyResult("rejected", reason=f"Duplicate/stale message_id={message_id}")

        slice_bytes = packet[FRAME_HEADER_BYTES:]
        if not slice_bytes or len(slice_bytes) > MAX_MESSAGE_BYTES:
            return ReassemblyResult("rejected", reason=f"Invalid fragment size {len(slice_bytes)}")

        if chunk_count == 1:
            self._completed_ids.append(message_id)
            return ReassemblyResult("complete", message_id=message_id, payload=bytes(slice_bytes))

        asm = self._pending.get(message_id)
        if asm is None:
            if len(self._pending) >= MAX_INFLIGHT_ASSEMBLIES:
                oldest_id = next(iter(self._pending))
                self._pending.pop(oldest_id, None)
            asm = _PendingAssembly(chunk_count=chunk_count, created_at_ms=now_ms)
            self._pending[message_id] = asm
        elif asm.chunk_count != chunk_count:
            return ReassemblyResult(
                "rejected",
                reason=f"Inconsistent chunk_count for message_id={message_id}",
            )

        if asm.chunks[chunk_idx] is not None:
            return ReassemblyResult(
                "rejected",
                reason=f"Duplicate chunk {chunk_idx} for message_id={message_id}",
            )

        if asm.total_bytes + len(slice_bytes) > MAX_MESSAGE_BYTES:
            self._pending.pop(message_id, None)
            return ReassemblyResult(
                "rejected",
                reason=f"Logical message exceeds {MAX_MESSAGE_BYTES} B limit",
            )

        asm.chunks[chunk_idx] = bytes(slice_bytes)
        asm.received_count += 1
        asm.total_bytes += len(slice_bytes)

        if asm.received_count == asm.chunk_count:
            self._pending.pop(message_id, None)
            self._completed_ids.append(message_id)
            full_payload = b"".join(c for c in asm.chunks if c is not None)
            return ReassemblyResult("complete", message_id=message_id, payload=full_payload)

        return ReassemblyResult("pending", message_id=message_id)


def encode_command_envelope(
    message_id: int,
    cmd: str,
    args: dict[str, Any] | None = None,
) -> bytes:
    str_args = {str(k): str(v) for k, v in (args or {}).items()}
    envelope = {
        "v": PROTOCOL_VERSION,
        "id": message_id,
        "t": "cmd",
        "p": {
            "cmd": cmd,
            "args": str_args,
        },
    }
    raw = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_MESSAGE_BYTES:
        raise ValueError(f"Command envelope ({len(raw)} B) exceeds {MAX_MESSAGE_BYTES} B")
    return raw


def encode_pi_device_info(device_name: str = "Visteon-Pi") -> bytes:
    payload = {
        "device_id": device_name,
        "model": "VisteonPiDashboard",
        "fw": "7A.2",
        "proto_v": PROTOCOL_VERSION,
        "tx": "ble",
        "max_mtu": TARGET_MTU,
        "max_msg": MAX_MESSAGE_BYTES,
        "caps": ["nav", "veh", "cmd"],
        "cmds": [
            "PING",
            "GET_CAPABILITIES",
            "GET_SYNC",
            "GET_NAV",
            "GET_VEHICLE",
            "MUTE_NAV",
            "UNMUTE_NAV",
            "STOP_NAV",
        ],
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def decode_android_envelope(raw_bytes: bytes) -> dict[str, Any]:
    text = raw_bytes.decode("utf-8")
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("Envelope must be a JSON object")
    if obj.get("v") != PROTOCOL_VERSION:
        raise ValueError(f"Unsupported envelope version: {obj.get('v')}")
    if not isinstance(obj.get("t"), str):
        raise ValueError("Missing envelope type 't'")
    if not isinstance(obj.get("p"), dict):
        raise ValueError("Missing envelope payload 'p'")
    return obj
