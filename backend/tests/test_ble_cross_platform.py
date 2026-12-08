"""Layer A, B, and E cross-platform golden vector, concurrency, and full-sync BLE tests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from app.ble_gatt_server import BleConfig, BleSessionController
from app.ble_protocol import (
    CCCD_UUID,
    CHAR_COMMAND_NOTIFY_UUID,
    CHAR_COMMAND_RESULT_WRITE_UUID,
    CHAR_DEVICE_INFO_READ_UUID,
    CHAR_TELEMETRY_WRITE_UUID,
    MAX_INFLIGHT_ASSEMBLIES,
    SERVICE_UUID,
    BlePacketReassembler,
    compute_att_payload_size,
    decode_android_envelope,
    fragment_message,
)
from app.models import CockpitStatePatch
from app.state_manager import CockpitStateManager

GOLDEN_PATH = Path(__file__).resolve().parents[2] / "shared" / "protocol" / "ble_golden_vectors.json"


def test_cross_platform_golden_vectors_and_invalid_frames() -> None:
    spec = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    assert spec["uuids"]["service"] == SERVICE_UUID
    assert spec["uuids"]["telemetry_write"] == CHAR_TELEMETRY_WRITE_UUID
    assert spec["uuids"]["command_notify"] == CHAR_COMMAND_NOTIFY_UUID
    assert spec["uuids"]["command_result_write"] == CHAR_COMMAND_RESULT_WRITE_UUID
    assert spec["uuids"]["device_info_read"] == CHAR_DEVICE_INFO_READ_UUID
    assert spec["uuids"]["cccd"] == CCCD_UUID

    for case in spec["mtu_att_payload_cases"]:
        assert compute_att_payload_size(case["mtu"]) == case["expected_att_payload"]

    for frame in spec["golden_frames"]:
        raw = frame["json"].encode("utf-8")
        pkts = fragment_message(frame["message_id"], raw, att_payload_size=frame["att_payload_size"])
        if "expected_packets_hex" in frame:
            assert [p.hex() for p in pkts] == frame["expected_packets_hex"]
        if "expected_chunk_count" in frame:
            assert len(pkts) == frame["expected_chunk_count"]

        rx = BlePacketReassembler()
        out = None
        for p in reversed(pkts):  # Also verify reverse out-of-order reassembly
            res = rx.on_packet_received(p)
            if res.status == "complete":
                out = res.payload
        assert out == raw

        if "out_of_order_indices" in frame:
            rx_perm = BlePacketReassembler()
            perm_out = None
            for idx in frame["out_of_order_indices"]:
                res = rx_perm.on_packet_received(pkts[idx])
                if res.status == "complete":
                    perm_out = res.payload
            assert perm_out == raw

    rx_err = BlePacketReassembler()
    for bad in spec["invalid_packets_hex"]:
        res = rx_err.on_packet_received(bytes.fromhex(bad["hex"]))
        assert res.status == "rejected", f"Expected rejected for {bad['name']}"


def test_duplicate_conflicting_boundary_and_expiration_from_golden_fixture() -> None:
    import pytest
    from app.ble_protocol import MAX_MESSAGE_BYTES, REASSEMBLY_TIMEOUT_MS

    spec = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))

    # Duplicate inflight chunk
    dup_cases = spec["duplicate_and_conflicting_cases"]
    rx_dup = BlePacketReassembler()
    assert rx_dup.on_packet_received(bytes.fromhex(dup_cases["duplicate_inflight_chunk"]["packet0_hex"])).status == "pending"
    assert rx_dup.on_packet_received(bytes.fromhex(dup_cases["duplicate_inflight_chunk"]["packet0_duplicate_hex"])).status == "rejected"

    # Duplicate completed message
    comp_pkt = bytes.fromhex(dup_cases["duplicate_completed_message"]["packet_hex"])
    assert rx_dup.on_packet_received(comp_pkt).status == "complete"
    assert rx_dup.on_packet_received(comp_pkt).status == "rejected"

    # Conflicting chunkCount
    assert rx_dup.on_packet_received(bytes.fromhex(dup_cases["conflicting_chunk_count"]["packet0_hex"])).status == "pending"
    assert rx_dup.on_packet_received(bytes.fromhex(dup_cases["conflicting_chunk_count"]["packet1_conflict_hex"])).status == "rejected"

    # Interleaved & rollover messages from fixture
    inter = spec["interleaved_and_rollover_messages"]
    msgs = [(m["message_id"], m["json"].encode("utf-8")) for m in inter["messages"]]
    assert len(msgs) <= MAX_INFLIGHT_ASSEMBLIES
    rx_inter = BlePacketReassembler()
    chunked = [fragment_message(mid, body, att_payload_size=inter["att_payload_size"]) for mid, body in msgs]
    max_len = max(len(c) for c in chunked)
    completed: dict[int, bytes] = {}
    for idx in range(max_len):
        for (mid, _), chunks in zip(msgs, chunked):
            if idx < len(chunks):
                res = rx_inter.on_packet_received(chunks[idx])
                if res.status == "complete" and res.payload is not None:
                    completed[mid] = res.payload
    assert completed == {mid: body for mid, body in msgs}

    # Maximum message boundaries (1024 B accepted, 1025 B rejected)
    bnd = spec["max_message_boundary"]
    assert bnd["max_message_bytes"] == MAX_MESSAGE_BYTES
    max_payload = b"x" * bnd["max_message_bytes"]
    max_pkts = fragment_message(200, max_payload, att_payload_size=bnd["att_payload_size"])
    assert len(max_pkts) == bnd["expected_chunks_for_max_at_mtu23"]
    rx_max = BlePacketReassembler()
    max_out = None
    for p in max_pkts:
        res = rx_max.on_packet_received(p)
        if res.status == "complete":
            max_out = res.payload
    assert max_out == max_payload

    with pytest.raises(ValueError):
        fragment_message(201, b"x" * (bnd["max_message_bytes"] + 1), att_payload_size=bnd["att_payload_size"])

    # Reassembly expiration
    exp = spec["reassembly_expiration"]
    assert exp["timeout_ms"] == REASSEMBLY_TIMEOUT_MS
    now_ms = [exp["t0_ms"]]
    rx_exp = BlePacketReassembler(clock_ms=lambda: now_ms[0])
    assert rx_exp.on_packet_received(bytes.fromhex(exp["chunk0_hex"])).status == "pending"
    now_ms[0] = exp["t_expired_ms"]
    # Chunk 1 after expiration starts a pruned/incomplete assembly (never completes stale message)
    res_late = rx_exp.on_packet_received(bytes.fromhex(exp["chunk1_hex"]))
    assert res_late.status == "pending"
    # Fresh complete message with same message_id succeeds after expiration
    now_ms[0] = exp["t_expired_ms"] + exp["timeout_ms"] + 1
    res_fresh = rx_exp.on_packet_received(bytes.fromhex(exp["fresh_complete_hex"]))
    assert res_fresh.status == "complete"


def test_interleaved_messages_and_rollover_reassembly() -> None:
    rx = BlePacketReassembler()
    msgs = [
        (65534, b'{"v":1,"t":"veh_state","p":{"spd_kmh":30}}'),
        (65535, b'{"v":1,"t":"veh_state","p":{"spd_kmh":40}}'),
        (1, b'{"v":1,"t":"veh_state","p":{"spd_kmh":50}}'),
        (2, b'{"v":1,"t":"veh_state","p":{"spd_kmh":60}}'),
    ]
    assert len(msgs) <= MAX_INFLIGHT_ASSEMBLIES
    chunked = [fragment_message(mid, body, att_payload_size=20) for mid, body in msgs]
    max_len = max(len(c) for c in chunked)
    completed: dict[int, bytes] = {}
    for idx in range(max_len):
        for (mid, _), chunks in zip(msgs, chunked):
            if idx < len(chunks):
                res = rx.on_packet_received(chunks[idx])
                if res.status == "complete" and res.payload is not None:
                    completed[mid] = res.payload
    assert completed == {mid: body for mid, body in msgs}


def test_cmd_res_reconciles_embedded_nav_and_media_and_media_seek_args() -> None:
    async def _run() -> None:
        mgr = CockpitStateManager(source_mode="live")

        async def on_patch(p: CockpitStatePatch) -> None:
            mgr.apply_patch(p)

        notified: list[bytes] = []

        async def on_notify(pkt: bytes) -> None:
            notified.append(pkt)

        session = BleSessionController(
            mgr,
            BleConfig(auth_policy="open_lab", notify_pace_s=0.0),
            on_patch=on_patch,
            on_notify_packet=on_notify,
        )
        dev = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
        dev_pkt = fragment_message(1, b'{"v":1,"t":"dev_info","p":{"model":"Realme","proto_v":1}}', 244)[0]
        await session.handle_telemetry_write(dev_pkt, device_path=dev, mtu=247)
        session.set_notify_subscribed(True)

        async def responder() -> None:
            while not notified:
                await asyncio.sleep(0.005)
            cmd_env = decode_android_envelope(notified[0][6:])
            res_raw = json.dumps(
                {
                    "v": 1,
                    "t": "cmd_res",
                    "p": {
                        "req_id": cmd_env["id"],
                        "cmd": "GET_SYNC",
                        "ok": True,
                        "msg": "synced",
                        "nav": {
                            "act": True,
                            "dst": "Central Station",
                            "rd": "Main St",
                            "ins": "Turn right onto Main St",
                            "sdist_m": 250,
                        },
                        "media": {
                            "perm": True,
                            "act": True,
                            "title": "Autobahn",
                            "artist": "Klangwerk",
                            "state": "PLAYING",
                            "pos_ms": 15000,
                            "dur_ms": 180000,
                        },
                    },
                }
            ).encode("utf-8")
            for pkt in fragment_message(2, res_raw, 244):
                await session.handle_command_result_write(pkt, device_path=dev)

        t = asyncio.create_task(responder())
        ok, _, _, _ = await session.send_command("GET_SYNC")
        await t
        assert ok is True
        assert mgr.snapshot.navigation.active is True
        assert mgr.snapshot.navigation.instruction == "Turn right onto Main St"
        assert mgr.snapshot.media.title == "Autobahn"
        assert mgr.snapshot.media.playback_state == "playing"

        # Verify MEDIA_SEEK supports position_ms in CockpitStateManager
        res_seek, patch_seek = mgr.handle_command("r1", "MEDIA_SEEK", {"position_ms": 45000})
        assert res_seek.ok is True
        assert patch_seek is not None and patch_seek.media is not None
        assert patch_seek.media.position_ms == 45000

    asyncio.run(_run())
