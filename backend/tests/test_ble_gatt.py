"""Unit and integration tests for Day 7A.2 BLE GATT protocol, session controller, mapper, and FastAPI wiring."""

from __future__ import annotations

import asyncio
import json
import struct
import time

from fastapi.testclient import TestClient

from app.android_protocol_mapper import map_android_envelope_to_patch
from app.ble_gatt_server import BleConfig, BleSessionController
from app.ble_protocol import (
    CHAR_COMMAND_NOTIFY_UUID,
    CHAR_COMMAND_RESULT_WRITE_UUID,
    CHAR_DEVICE_INFO_READ_UUID,
    CHAR_TELEMETRY_WRITE_UUID,
    DEFAULT_MTU,
    FRAME_FLAG_END,
    FRAME_FLAG_START,
    FRAME_HEADER_BYTES,
    MAX_MESSAGE_BYTES,
    MIN_ATT_PAYLOAD_BYTES,
    PROTOCOL_VERSION,
    SERVICE_UUID,
    BlePacketReassembler,
    compute_att_payload_size,
    decode_android_envelope,
    encode_command_envelope,
    encode_pi_device_info,
    fragment_message,
)
from app.main import create_app
from app.models import CockpitStatePatch
from app.state_manager import CockpitStateManager


def _make_frame(
    msg_id: int,
    chunk_idx: int,
    chunk_count: int,
    flags: int,
    payload: bytes,
    version: int = PROTOCOL_VERSION,
) -> bytes:
    header = struct.pack(">BHBBB", version, msg_id, chunk_idx, chunk_count, flags)
    return header + payload


def test_ble_constants_match_android_frozen_contract() -> None:
    assert SERVICE_UUID == "7a540001-5649-5354-454f-4e424c450001"
    assert CHAR_TELEMETRY_WRITE_UUID == "7a540002-5649-5354-454f-4e424c450001"
    assert CHAR_COMMAND_NOTIFY_UUID == "7a540003-5649-5354-454f-4e424c450001"
    assert CHAR_COMMAND_RESULT_WRITE_UUID == "7a540004-5649-5354-454f-4e424c450001"
    assert CHAR_DEVICE_INFO_READ_UUID == "7a540005-5649-5354-454f-4e424c450001"
    assert DEFAULT_MTU == 23
    assert compute_att_payload_size(23) == MIN_ATT_PAYLOAD_BYTES == 20
    assert compute_att_payload_size(247) == 244


def test_fragment_and_reassemble_mtu23_and_mtu247() -> None:
    raw = encode_command_envelope(42, "GET_SYNC", {"full": True})
    assert len(raw) <= MAX_MESSAGE_BYTES

    # MTU 23 -> 20B ATT payload -> 14B data per chunk
    pkts_23 = fragment_message(42, raw, att_payload_size=20)
    assert len(pkts_23) > 1
    assert all(len(p) <= 20 for p in pkts_23)

    reassembler = BlePacketReassembler()
    for idx, pkt in enumerate(pkts_23):
        res = reassembler.on_packet_received(pkt)
        if idx < len(pkts_23) - 1:
            assert res.status == "pending"
        else:
            assert res.status == "complete"
            assert res.payload == raw

    # MTU 247 -> 244B ATT payload -> single chunk
    pkts_247 = fragment_message(43, raw, att_payload_size=244)
    assert len(pkts_247) == 1
    ver, mid, cidx, ccnt, flags = struct.unpack(">BHBBB", pkts_247[0][:FRAME_HEADER_BYTES])
    assert (ver, mid, cidx, ccnt, flags) == (
        PROTOCOL_VERSION,
        43,
        0,
        1,
        FRAME_FLAG_START | FRAME_FLAG_END,
    )
    res2 = reassembler.on_packet_received(pkts_247[0])
    assert res2.status == "complete"
    assert res2.payload == raw


def test_reassembler_rejects_invalid_duplicate_and_timeout() -> None:
    now = [1_000_000]
    reassembler = BlePacketReassembler(clock_ms=lambda: now[0])

    # Too short
    assert reassembler.on_packet_received(b"\x01\x00").status == "rejected"
    # Unsupported version
    bad_ver = _make_frame(1, 0, 1, FRAME_FLAG_START | FRAME_FLAG_END, b"{}", version=99)
    assert reassembler.on_packet_received(bad_ver).status == "rejected"

    # Valid single-chunk message + duplicate msg_id rejection
    ok_pkt = _make_frame(10, 0, 1, FRAME_FLAG_START | FRAME_FLAG_END, b'{"v":1,"t":"ping","p":{}}')
    assert reassembler.on_packet_received(ok_pkt).status == "complete"
    dup = reassembler.on_packet_received(ok_pkt)
    assert dup.status == "rejected"
    assert "duplicate" in (dup.reason or "").lower()

    # Timeout expiry on incomplete multi-chunk message: chunk 0 is pruned after >5000ms
    reassembler.reset()
    assert reassembler.on_packet_received(_make_frame(12, 0, 2, FRAME_FLAG_START, b"abc")).status == "pending"
    now[0] += 6000  # > 5000 ms timeout
    expired_c1 = _make_frame(12, 1, 2, FRAME_FLAG_END, b"def")
    res_exp = reassembler.on_packet_received(expired_c1)
    assert res_exp.status == "pending"  # old chunk 0 was pruned, so chunk 1 alone cannot complete msg 12

    # Invalid UTF-8 / JSON decode
    try:
        decode_android_envelope(b"\xff\xfe")
        assert False, "Expected ValueError"
    except ValueError:
        pass
    try:
        decode_android_envelope(b"{not-json")
        assert False, "Expected ValueError"
    except ValueError:
        pass


def test_max_message_bytes_enforced() -> None:
    oversized = b"x" * (MAX_MESSAGE_BYTES + 1)
    try:
        fragment_message(1, oversized, att_payload_size=244)
        assert False, "Expected ValueError for > 1024 bytes"
    except ValueError:
        pass


def test_pi_device_info_payload() -> None:
    raw = encode_pi_device_info("Visteon-Pi")
    info = json.loads(raw.decode("utf-8"))
    assert info["proto_v"] == 1
    assert info["device_id"] == "Visteon-Pi"
    assert info["tx"] == "ble"
    assert "veh" in info["caps"]
    assert "nav" in info["caps"]


def test_android_protocol_mapper_dev_veh_nav() -> None:
    mgr = CockpitStateManager(source_mode="live")

    # 1. dev_info
    patch_dev = map_android_envelope_to_patch(
        {
            "v": 1,
            "t": "dev_info",
            "ts": 1700000000000,
            "p": {
                "device_id": "android-1",
                "model": "Pixel 8 Pro",
                "fw": "0.10",
                "proto_v": 1,
                "tx": "ble",
                "max_mtu": 247,
                "cmds": ["PING", "GET_SYNC", "MUTE_NAV", "UNMUTE_NAV", "STOP_NAV"],
                "avail": {"perm_loc": True, "perm_notif": True, "gps_avail": True},
            },
        },
        mgr.snapshot,
    )
    assert patch_dev is not None
    assert patch_dev.connection is not None
    assert patch_dev.connection.android_connected is True
    assert patch_dev.connection.device_name == "Pixel 8 Pro"
    mgr.apply_patch(patch_dev)

    # 2. veh_state including out-of-range coordinate handling & simulated flag
    patch_veh = map_android_envelope_to_patch(
        {
            "v": 1,
            "t": "veh_state",
            "ts": 1700000001000,
            "p": {
                "spd_kmh": 64.5,
                "slim_kmh": 70.0,
                "slim_vld": True,
                "acc_mps2": 0.4,
                "lat": 91.0,
                "lon": 200.0,
                "brg": 90.0,
                "vld": True,
                "frsh": True,
                "gps": True,
                "trk": "SIMULATED",
                "src": "simulated",
            },
        },
        mgr.snapshot,
    )
    assert patch_veh is not None
    assert patch_veh.vehicle is not None
    assert patch_veh.vehicle.speed_kmh == 64.5
    assert patch_veh.vehicle.speed_limit_kmh == 70.0
    assert patch_veh.vehicle.accel_mps2 == 0.4
    assert patch_veh.vehicle.lat is None
    assert patch_veh.vehicle.lon is None
    assert patch_veh.vehicle.gps_valid is False
    assert patch_veh.vehicle.simulated is True
    mgr.apply_patch(patch_veh)

    # 3. nav_state with lanes & muted
    patch_nav = map_android_envelope_to_patch(
        {
            "v": 1,
            "t": "nav_state",
            "ts": 1700000002000,
            "p": {
                "act": True,
                "rrt": False,
                "mute": True,
                "mt": "turn",
                "mm": "left",
                "rd": "Friedrichstrasse",
                "sdist_m": 150,
                "rdist_m": 1100,
                "rdur_s": 240,
                "dst": "Alexanderplatz",
                "lanes": [
                    {"ind": ["straight"], "valid": True, "act": False},
                    {"ind": ["left"], "valid": True, "act": True, "v_ind": "left"},
                ],
            },
        },
        mgr.snapshot,
    )
    assert patch_nav is not None
    assert patch_nav.navigation is not None
    assert patch_nav.navigation.active is True
    assert patch_nav.navigation.muted is True
    assert patch_nav.navigation.current_road == "Friedrichstrasse"
    assert patch_nav.navigation.destination == "Alexanderplatz"
    assert len(patch_nav.navigation.lanes) == 2
    assert patch_nav.navigation.lanes[1].active is True
    assert patch_nav.navigation.lanes[1].directions == ["left"]


def test_session_controller_auth_multi_chunk_ping_and_disconnect() -> None:
    async def _run() -> None:
        mgr = CockpitStateManager(source_mode="live")
        patches: list[CockpitStatePatch] = []
        notified_packets: list[bytes] = []

        async def on_patch(p: CockpitStatePatch) -> None:
            patches.append(p)
            mgr.apply_patch(p)

        async def on_notify(pkt: bytes) -> None:
            notified_packets.append(pkt)

        cfg = BleConfig(
            enabled=True,
            adapter="hci0",
            local_name="Visteon-Pi",
            auth_policy="allowlist",
            allowed_devices={"AA:BB:CC:DD:EE:FF"},
            command_timeout_s=2.0,
            notify_pace_s=0.0,
        )
        session = BleSessionController(mgr, cfg, on_patch=on_patch, on_notify_packet=on_notify)

        # Unauthorized device rejected
        ok_unauth, err_unauth = await session.handle_telemetry_write(
            b"\x01\x00\x01\x00\x01\x03{}",
            device_path="/org/bluez/hci0/dev_11_22_33_44_55_66",
            paired_or_trusted=False,
        )
        assert not ok_unauth
        assert err_unauth == "Unauthorized BLE device"

        # Authorized device writes multi-chunk dev_info at MTU 23
        dev_info_bytes = json.dumps(
            {
                "v": 1,
                "t": "dev_info",
                "ts": int(time.time() * 1000),
                "p": {"model": "Pixel 8 Pro", "fw": "0.10", "proto_v": 1},
            }
        ).encode("utf-8")
        chunks = fragment_message(1, dev_info_bytes, att_payload_size=20)
        assert len(chunks) > 1
        dev_path = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
        for c in chunks:
            ok, err = await session.handle_telemetry_write(c, device_path=dev_path, mtu=23)
            assert ok and err is None

        assert mgr.snapshot.connection.android_connected is True
        assert mgr.snapshot.connection.device_name == "Pixel 8 Pro"

        # Same device with new message_id succeeds
        veh_pkt = fragment_message(
            2,
            json.dumps(
                {
                    "v": 1,
                    "t": "veh_state",
                    "ts": int(time.time() * 1000),
                    "p": {"spd_kmh": 42.0},
                }
            ).encode("utf-8"),
            att_payload_size=20,
        )
        for p in veh_pkt:
            ok_second, err_second = await session.handle_telemetry_write(p, device_path=dev_path)
            assert ok_second and err_second is None
        # Switching auth policy to open_lab temporarily wouldn't allow a second active path either
        cfg2 = BleConfig(auth_policy="open_lab")
        session.config = cfg2
        ok_other, err_other = await session.handle_telemetry_write(
            chunks[0],
            device_path="/org/bluez/hci0/dev_99_88_77_66_55_44",
        )
        assert not ok_other
        assert "already active" in (err_other or "")

        # PING fails before CCCD subscription
        ok_ping0, code0, _, _ = await session.send_command("PING")
        assert not ok_ping0
        assert code0 == "NOTIFY_NOT_READY"

        # Subscribe CCCD and test PING -> cmd_res round trip
        session.set_notify_subscribed(True)

        async def simulate_android_cmd_res() -> None:
            rx = BlePacketReassembler()
            cmd_raw = None
            seen_idx = 0
            while cmd_raw is None:
                while seen_idx < len(notified_packets):
                    res = rx.on_packet_received(notified_packets[seen_idx])
                    seen_idx += 1
                    if res.status == "complete":
                        cmd_raw = res.payload
                        break
                if cmd_raw is None:
                    await asyncio.sleep(0.005)
            assert cmd_raw is not None
            cmd_env = decode_android_envelope(cmd_raw)
            assert cmd_env["t"] == "cmd"
            assert cmd_env["p"]["cmd"] == "PING"
            req_id = cmd_env["id"]
            res_json = json.dumps(
                {
                    "v": 1,
                    "t": "cmd_res",
                    "ts": int(time.time() * 1000),
                    "p": {
                        "req_id": req_id,
                        "cmd": "PING",
                        "ok": True,
                        "code": None,
                        "msg": "pong",
                        "data": {"android_ts": 12345},
                    },
                }
            ).encode("utf-8")
            for p in fragment_message(55, res_json, att_payload_size=20):
                await session.handle_command_result_write(p, device_path=dev_path)

        responder = asyncio.create_task(simulate_android_cmd_res())
        ok_ping, code_ping, msg_ping, data_ping = await session.send_command("PING")
        await responder
        assert ok_ping is True
        assert code_ping is None
        assert msg_ping == "pong"
        assert data_ping is not None and "rtt_ms" in data_ping

        # Disconnect clears Android connection & stale telemetry
        await session.handle_disconnect()
        assert session.session_authorized is False
        assert mgr.snapshot.connection.android_connected is False
        assert mgr.snapshot.vehicle.speed_kmh is None

    asyncio.run(_run())


def test_fastapi_health_and_diag_ble_endpoint() -> None:
    app = create_app(source_mode="demo")
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert "ble" in body
        assert body["ble"]["running"] is False

        # Diagnostic endpoint returns ANDROID_DISCONNECTED when no BLE device is connected
        d = client.post("/api/diag/ble-command", json={"cmd": "PING"})
        assert d.status_code == 200
        d_body = d.json()
        assert d_body["ok"] is False
        assert d_body["code"] == "ANDROID_DISCONNECTED"
