"""Day 7A.4 regression tests for BlueZ Device1 D-Bus authorization integration."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any

from app.ble_gatt_server import BleConfig, BluezBleTransport
from app.ble_protocol import decode_android_envelope, fragment_message
from app.models import CockpitStatePatch
from app.state_manager import CockpitStateManager


@dataclass
class _MockVariant:
    value: Any


class _MockPropsIface:
    def __init__(self, props: dict[str, Any], should_fail: bool = False) -> None:
        self._props = props
        self._should_fail = should_fail

    async def call_get_all(self, interface_name: str) -> dict[str, Any]:
        assert interface_name == "org.bluez.Device1"
        if self._should_fail:
            raise RuntimeError("D-Bus GetAll failed")
        return {k: _MockVariant(v) for k, v in self._props.items()}


class _MockProxyObject:
    def __init__(self, props: dict[str, Any], should_fail: bool = False) -> None:
        self._iface = _MockPropsIface(props, should_fail=should_fail)

    def get_interface(self, name: str) -> _MockPropsIface:
        assert name == "org.freedesktop.DBus.Properties"
        return self._iface


class _MockDbusBus:
    def __init__(self) -> None:
        self.devices: dict[str, dict[str, Any]] = {}
        self.failing_paths: set[str] = set()
        self.introspect_calls: dict[str, int] = {}

    async def introspect(self, bus_name: str, path: str) -> dict[str, Any]:
        assert bus_name == "org.bluez"
        self.introspect_calls[path] = self.introspect_calls.get(path, 0) + 1
        if path in self.failing_paths:
            raise RuntimeError("No such object")
        return {"path": path}

    def get_proxy_object(self, bus_name: str, path: str, _intro: Any) -> _MockProxyObject:
        assert bus_name == "org.bluez"
        if path not in self.devices:
            return _MockProxyObject({}, should_fail=True)
        return _MockProxyObject(self.devices[path], should_fail=path in self.failing_paths)


def _make_transport(
    policy: str = "paired_or_allowlist",
    allowed: set[str] | None = None,
) -> tuple[BluezBleTransport, CockpitStateManager, _MockDbusBus, list[bytes]]:
    mgr = CockpitStateManager(source_mode="live")
    notified: list[bytes] = []

    async def on_patch(p: CockpitStatePatch) -> None:
        mgr.apply_patch(p)

    cfg = BleConfig(
        enabled=True,
        adapter="hci0",
        local_name="Visteon-Pi",
        auth_policy=policy,
        allowed_devices=allowed or set(),
        notify_pace_s=0.0,
    )
    transport = BluezBleTransport(mgr, cfg, on_patch=on_patch)
    bus = _MockDbusBus()
    transport._bus = bus

    async def fake_notify(pkt: bytes) -> None:
        notified.append(pkt)

    transport.session._on_notify_packet = fake_notify
    return transport, mgr, bus, notified


def test_paired_rpa_device_accepted_and_cached_under_paired_or_allowlist() -> None:
    async def _run() -> None:
        transport, mgr, bus, _ = _make_transport("paired_or_allowlist")
        # Path has resolvable random address; Device1.Address holds bonded identity
        rpa_path = "/org/bluez/hci0/dev_5E_12_34_56_78_9A"
        bus.devices[rpa_path] = {
            "Address": "AA:BB:CC:DD:EE:FF",
            "AddressType": "public",
            "Paired": True,
            "Bonded": True,
            "Trusted": False,
            "Blocked": False,
        }

        dev_info = json.dumps(
            {"v": 1, "t": "dev_info", "ts": 1000, "p": {"model": "Realme GT", "proto_v": 1}}
        ).encode("utf-8")
        pkts = fragment_message(1, dev_info, att_payload_size=20)
        assert len(pkts) > 1

        for pkt in pkts:
            ok, err = await transport.authorize_and_handle_telemetry_write(
                pkt, {"device": _MockVariant(rpa_path), "mtu": _MockVariant(23)}
            )
            assert ok and err is None

        assert mgr.snapshot.connection.android_connected is True
        assert mgr.snapshot.connection.device_name == "Realme GT"
        assert transport.session.active_device_address == "AA:BB:CC:DD:EE:FF"
        # Cached after first fragment: only 1 D-Bus introspect for all chunks
        assert bus.introspect_calls[rpa_path] == 1

    asyncio.run(_run())


def test_unpaired_blocked_and_missing_device_rejected() -> None:
    async def _run() -> None:
        transport, mgr, bus, _ = _make_transport("paired_or_allowlist")
        unpaired_path = "/org/bluez/hci0/dev_11_22_33_44_55_66"
        blocked_path = "/org/bluez/hci0/dev_77_88_99_AA_BB_CC"

        bus.devices[unpaired_path] = {
            "Address": "11:22:33:44:55:66",
            "Paired": False,
            "Bonded": False,
            "Trusted": False,
            "Blocked": False,
        }
        bus.devices[blocked_path] = {
            "Address": "77:88:99:AA:BB:CC",
            "Paired": True,
            "Bonded": True,
            "Trusted": True,
            "Blocked": True,
        }

        pkt = fragment_message(1, b'{"v":1,"t":"veh_state","p":{"spd_kmh":10}}', att_payload_size=244)[0]

        # 1. Unpaired & non-allowlisted rejected
        ok1, err1 = await transport.authorize_and_handle_telemetry_write(
            pkt, {"device": _MockVariant(unpaired_path)}
        )
        assert not ok1 and "Unauthorized" in (err1 or "")

        # 2. Blocked device rejected even if Paired=True and Trusted=True
        ok2, err2 = await transport.authorize_and_handle_telemetry_write(
            pkt, {"device": _MockVariant(blocked_path)}
        )
        assert not ok2 and "Unauthorized" in (err2 or "")

        # 3. Missing or invalid device path rejected (fail closed)
        ok3, err3 = await transport.authorize_and_handle_telemetry_write(pkt, {})
        assert not ok3 and "Unauthorized" in (err3 or "")
        ok4, err4 = await transport.authorize_and_handle_telemetry_write(
            pkt, {"device": _MockVariant("/invalid/path")}
        )
        assert not ok4 and "Unauthorized" in (err4 or "")

        # 4. Command-result write also enforces authorization
        ok5, err5 = await transport.authorize_and_handle_command_result_write(
            pkt, {"device": _MockVariant(unpaired_path)}
        )
        assert not ok5 and "Unauthorized" in (err5 or "")

        assert mgr.snapshot.connection.android_connected is False

    asyncio.run(_run())


def test_allowlist_and_bonded_identity_and_cmd_res_write() -> None:
    async def _run() -> None:
        # Allowlist specifies bonded identity MAC, while path has RPA
        transport, mgr, bus, notified = _make_transport("allowlist", allowed={"AA:BB:CC:DD:EE:FF"})
        rpa_path = "/org/bluez/hci0/dev_4A_11_22_33_44_55"
        bus.devices[rpa_path] = {
            "Address": "AA:BB:CC:DD:EE:FF",
            "AddressType": "public",
            "Paired": False,
            "Bonded": False,
            "Trusted": False,
            "Blocked": False,
        }

        dev_pkt = fragment_message(
            1, b'{"v":1,"t":"dev_info","p":{"model":"Realme","proto_v":1}}', att_payload_size=244
        )[0]
        ok, err = await transport.authorize_and_handle_telemetry_write(
            dev_pkt, {"device": _MockVariant(rpa_path), "mtu": _MockVariant(247)}
        )
        assert ok and err is None

        # Subscribe & round-trip PING through authorize_and_handle_command_result_write
        transport.session.set_notify_subscribed(True)

        async def respond() -> None:
            while not notified:
                await asyncio.sleep(0.005)
            cmd_env = decode_android_envelope(notified[0][6:])
            req_id = cmd_env["id"]
            res_raw = json.dumps(
                {"v": 1, "t": "cmd_res", "p": {"req_id": req_id, "cmd": "PING", "ok": True, "msg": "pong"}}
            ).encode("utf-8")
            res_pkt = fragment_message(9, res_raw, att_payload_size=244)[0]
            ok_r, err_r = await transport.authorize_and_handle_command_result_write(
                res_pkt, {"device": _MockVariant(rpa_path)}
            )
            assert ok_r and err_r is None

        task = asyncio.create_task(respond())
        ok_p, _, msg_p, _ = await transport.session.send_command("PING")
        await task
        assert ok_p is True and msg_p == "pong"

    asyncio.run(_run())


def test_unauthorized_notify_gating_invalidation_and_rate_limited_logging(caplog: Any) -> None:
    async def _run() -> None:
        transport, mgr, bus, _ = _make_transport("paired_or_allowlist")
        dev_path = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
        bus.devices[dev_path] = {
            "Address": "AA:BB:CC:DD:EE:FF",
            "Paired": False,
            "Bonded": False,
            "Trusted": False,
            "Blocked": False,
        }

        # Unauthorized subscriber calling StartNotify cannot receive commands
        transport.session.set_notify_subscribed(True)
        ok_cmd, code_cmd, _, _ = await transport.session.send_command("PING")
        assert not ok_cmd and code_cmd == "ANDROID_DISCONNECTED"

        # Repeated rejected writes emit rate-limited warning (1 log, not 10)
        pkt = fragment_message(1, b'{"v":1,"t":"veh_state","p":{"spd_kmh":20}}', att_payload_size=244)[0]
        with caplog.at_level(logging.WARNING, logger="visteon.ble"):
            for _ in range(10):
                ok_w, _ = await transport.authorize_and_handle_telemetry_write(
                    pkt, {"device": _MockVariant(dev_path)}
                )
                assert not ok_w
        warn_records = [r for r in caplog.records if "BLE device rejected" in r.message]
        assert len(warn_records) == 1

        # Pair device + invalidate cache -> now accepted
        bus.devices[dev_path]["Paired"] = True
        bus.devices[dev_path]["Bonded"] = True
        transport.authorizer.invalidate(dev_path)
        ok_paired, err_paired = await transport.authorize_and_handle_telemetry_write(
            pkt, {"device": _MockVariant(dev_path)}
        )
        assert ok_paired and err_paired is None

        # Unpairing + disconnect invalidates auth and clears session
        bus.devices[dev_path]["Paired"] = False
        bus.devices[dev_path]["Bonded"] = False
        await transport.session.handle_disconnect()
        transport.authorizer.invalidate()
        ok_after, _ = await transport.authorize_and_handle_telemetry_write(
            pkt, {"device": _MockVariant(dev_path)}
        )
        assert not ok_after

    asyncio.run(_run())


def test_deterministic_gatt_handle_allocation_and_collision_guards() -> None:
    from app.ble_gatt_server import DEFAULT_GATT_BASE_HANDLE, allocate_gatt_handles

    layout = allocate_gatt_handles(DEFAULT_GATT_BASE_HANDLE)
    # BlueZ GattCharacteristic1.Handle is the VALUE handle; decl is value - 1, CCCD is value + 1.
    assert layout.service_handle == 0x0040
    assert layout.telemetry_handle == 0x0042       # 0x0041 decl, 0x0042 value
    assert layout.command_notify_handle == 0x0044  # 0x0043 decl, 0x0044 value, 0x0045 CCCD
    assert layout.command_result_handle == 0x0047  # 0x0046 decl, 0x0047 value
    assert layout.device_info_handle == 0x0049     # 0x0048 decl, 0x0049 value

    occupied_att_slots = [
        layout.service_handle,
        layout.telemetry_handle - 1,
        layout.telemetry_handle,
        layout.command_notify_handle - 1,
        layout.command_notify_handle,
        layout.command_notify_handle + 1,  # BlueZ-managed CCCD
        layout.command_result_handle - 1,
        layout.command_result_handle,
        layout.device_info_handle - 1,
        layout.device_info_handle,
    ]
    assert occupied_att_slots == list(range(0x0040, 0x004A))
    assert len(set(occupied_att_slots)) == 10

    # Out-of-bounds base handles must raise ValueError
    for bad_base in (0x0000, 0xFFF8, 0x10000):
        try:
            allocate_gatt_handles(bad_base)
            assert False, f"Expected ValueError for base=0x{bad_base:x}"
        except ValueError:
            pass


def test_device_info_payload_size_and_read_slicing() -> None:
    from app.ble_protocol import encode_pi_device_info

    raw = encode_pi_device_info("Visteon-Pi")
    # Must fit inside a single ATT Read Response at Android's Client RX MTU 247 (max 246 B)
    assert len(raw) <= 246
    parsed = json.loads(raw.decode("utf-8"))
    for req_key in ("device_id", "model", "fw", "proto_v", "tx", "max_mtu", "max_msg", "caps"):
        assert req_key in parsed

    transport, _, _, _ = _make_transport("paired_or_allowlist")
    # Single read at MTU 247 returns complete JSON
    chunk_247, err_247 = transport.read_device_info_slice(offset=0, mtu=247)
    assert err_247 is None
    assert chunk_247 == raw

    # Long-read chunking at MTU 23 (22 B ATT Read/Read Blob payload)
    reassembled = bytearray()
    offset = 0
    while offset < len(raw):
        chunk_23, err_23 = transport.read_device_info_slice(offset=offset, mtu=23)
        assert err_23 is None
        assert 1 <= len(chunk_23) <= 22
        reassembled.extend(chunk_23)
        offset += len(chunk_23)
    assert bytes(reassembled) == raw
    eof_chunk, eof_err = transport.read_device_info_slice(offset=len(raw), mtu=23)
    assert eof_err is None and eof_chunk == b""

    # Invalid offset rejected cleanly
    _, bad_err = transport.read_device_info_slice(offset=len(raw) + 1, mtu=247)
    assert bad_err is not None


def test_object_manager_spec_consistent_with_handles_and_uuids() -> None:
    from app.ble_gatt_server import allocate_gatt_handles
    from app.ble_protocol import (
        CHAR_COMMAND_NOTIFY_UUID,
        CHAR_COMMAND_RESULT_WRITE_UUID,
        CHAR_DEVICE_INFO_READ_UUID,
        CHAR_TELEMETRY_WRITE_UUID,
        SERVICE_UUID,
    )

    layout = allocate_gatt_handles(0x0050)
    spec = BluezBleTransport.build_managed_objects_spec(layout)

    svc_props = spec[BluezBleTransport.SERVICE_PATH]["org.bluez.GattService1"]
    assert svc_props["UUID"] == ("s", SERVICE_UUID)
    assert svc_props["Handle"] == ("q", 0x0050)

    c0 = spec[f"{BluezBleTransport.SERVICE_PATH}/char0"]["org.bluez.GattCharacteristic1"]
    assert c0["UUID"] == ("s", CHAR_TELEMETRY_WRITE_UUID)
    assert c0["Handle"] == ("q", 0x0052)

    c1 = spec[f"{BluezBleTransport.SERVICE_PATH}/char1"]["org.bluez.GattCharacteristic1"]
    assert c1["UUID"] == ("s", CHAR_COMMAND_NOTIFY_UUID)
    assert c1["Notifying"] == ("b", False)
    assert c1["Handle"] == ("q", 0x0054)

    c2 = spec[f"{BluezBleTransport.SERVICE_PATH}/char2"]["org.bluez.GattCharacteristic1"]
    assert c2["UUID"] == ("s", CHAR_COMMAND_RESULT_WRITE_UUID)
    assert c2["Handle"] == ("q", 0x0057)

    c3 = spec[f"{BluezBleTransport.SERVICE_PATH}/char3"]["org.bluez.GattCharacteristic1"]
    assert c3["UUID"] == ("s", CHAR_DEVICE_INFO_READ_UUID)
    assert c3["Handle"] == ("q", 0x0059)


def test_gatt_registration_failure_prevents_advertising_and_cleans_up() -> None:
    class _FailingGattMgr:
        async def call_register_application(self, _app_path: str, _opts: dict) -> None:
            raise RuntimeError("InvalidArguments: Handle conflict")

        async def call_unregister_application(self, _app_path: str) -> None:
            pass

    class _SpyAdvMgr:
        def __init__(self, should_fail: bool = False) -> None:
            self.register_calls = 0
            self.should_fail = should_fail

        async def call_register_advertisement(self, _adv_path: str, _opts: dict) -> None:
            self.register_calls += 1
            if self.should_fail:
                raise RuntimeError("Failed to register adv")

    class _OkGattMgr:
        def __init__(self) -> None:
            self.unregistered = False

        async def call_register_application(self, _app_path: str, _opts: dict) -> None:
            pass

        async def call_unregister_application(self, _app_path: str) -> None:
            self.unregistered = True

    async def _run() -> None:
        mgr = CockpitStateManager(source_mode="live")

        async def on_patch(p: CockpitStatePatch) -> None:
            mgr.apply_patch(p)

        cfg = BleConfig(enabled=True, register_retries=2, register_retry_delay_s=0.0)
        transport = BluezBleTransport(mgr, cfg, on_patch=on_patch)

        # 1. GATT registration fails -> advertising MUST NOT be called
        adv_spy = _SpyAdvMgr()
        ok = await transport.register_application_and_advertisement(_FailingGattMgr(), adv_spy)
        assert ok is False
        assert adv_spy.register_calls == 0
        assert transport.session.gatt_registered is False
        assert transport.session.advertising_registered is False
        assert transport.last_gatt_error is not None and "RegisterApplication" in transport.last_gatt_error

        # 2. GATT succeeds, advertising fails -> GATT application is unregistered cleanly
        ok_gatt = _OkGattMgr()
        failing_adv = _SpyAdvMgr(should_fail=True)
        ok2 = await transport.register_application_and_advertisement(ok_gatt, failing_adv)
        assert ok2 is False
        assert ok_gatt.unregistered is True
        assert transport.session.gatt_registered is False
        assert transport.session.advertising_registered is False

    asyncio.run(_run())


def test_repeated_stop_and_reregister_resets_flags_and_preserves_handle_layout() -> None:
    class _CycleGattMgr:
        async def call_register_application(self, _app_path: str, _opts: dict) -> None:
            pass

        async def call_unregister_application(self, _app_path: str) -> None:
            pass

    class _CycleAdvMgr:
        async def call_register_advertisement(self, _adv_path: str, _opts: dict) -> None:
            pass

        async def call_unregister_advertisement(self, _adv_path: str) -> None:
            pass

    async def _run() -> None:
        mgr = CockpitStateManager(source_mode="live")

        async def on_patch(p: CockpitStatePatch) -> None:
            mgr.apply_patch(p)

        cfg = BleConfig(enabled=True, register_retries=1, register_retry_delay_s=0.0)
        transport = BluezBleTransport(mgr, cfg, on_patch=on_patch)

        assert await transport.register_application_and_advertisement(_CycleGattMgr(), _CycleAdvMgr()) is True
        assert transport.session.gatt_registered is True
        assert transport.session.advertising_registered is True
        assert transport._started is True

        await transport.stop()
        assert transport.session.gatt_registered is False
        assert transport.session.advertising_registered is False
        assert transport._started is False

        # Re-registering preserves exact deterministic value handle layout
        assert await transport.register_application_and_advertisement(_CycleGattMgr(), _CycleAdvMgr()) is True
        assert transport.handle_layout.service_handle == 0x0040
        assert transport.handle_layout.command_notify_handle == 0x0044

    asyncio.run(_run())
