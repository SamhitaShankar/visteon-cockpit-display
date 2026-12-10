"""Actual D-Bus integration tests using real dbus-next MessageBus IPC.

Run in WSL2/Linux under an isolated D-Bus session:
    dbus-run-session -- /home/samhita010304/.venvs/visteon-wsl/bin/python -m pytest tests/test_dbus_integration.py -v
"""

from __future__ import annotations

import asyncio
import json
import os
import xml.etree.ElementTree as ET

import pytest

from app.ble_gatt_server import BleConfig, BluezBleTransport
from app.ble_protocol import fragment_message
from app.state_manager import CockpitStateManager


def _dbus_session_available() -> bool:
    if os.name == "nt" or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    try:
        import dbus_next  # noqa: F401
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _dbus_session_available(),
    reason="Requires Linux/WSL2, dbus-next, and DBUS_SESSION_BUS_ADDRESS (run via dbus-run-session)",
)


class _StubAuthorizer:
    def __init__(self, *, allow: bool = True, paired: bool = True, blocked: bool = False) -> None:
        self.allow = allow
        self.paired = paired
        self.blocked = blocked

    async def resolve_and_authorize(
        self, device_path: str | None
    ) -> tuple[bool, bool, bool, str | None, str | None]:
        if not self.allow:
            return (False, self.paired, self.blocked, "AA:BB:CC:DD:EE:FF", "Unauthorized BLE device")
        return (True, self.paired, self.blocked, "AA:BB:CC:DD:EE:FF", None)

    def invalidate(self, device_path: str | None = None) -> None:
        return None


def test_bluez_device_signals_clear_the_active_session() -> None:
    from dbus_next import BusType, Message, Variant
    from dbus_next.aio import MessageBus

    async def _run() -> None:
        disconnected = asyncio.Event()

        async def on_patch(patch) -> None:
            assert patch.connection.android_connected is False
            assert patch.media.playback_state == "none"
            disconnected.set()

        transport = BluezBleTransport(
            CockpitStateManager(source_mode="live"),
            BleConfig(enabled=True, auth_policy="paired_or_allowlist"),
            on_patch=on_patch,
        )
        listener = await MessageBus(bus_type=BusType.SESSION).connect()
        bluez = await MessageBus(bus_type=BusType.SESSION).connect()
        path = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
        try:
            await bluez.request_name("org.bluez")
            await transport._watch_bluez_device_signals(listener)
            for message in (
                Message.new_signal(
                    path, "org.freedesktop.DBus.Properties", "PropertiesChanged", "sa{sv}as",
                    ["org.bluez.Device1", {"Connected": Variant("b", False)}, []],
                ),
                Message.new_signal(
                    "/", "org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", "oas",
                    [path, ["org.bluez.Device1"]],
                ),
            ):
                disconnected.clear()
                session = transport.session
                assert session.validate_and_bind_device(path, paired_or_trusted=True) == (True, None)
                session.set_notify_subscribed(True)
                await bluez.send(message)
                await asyncio.wait_for(disconnected.wait(), timeout=2)
                assert session.active_device_path is None
                assert session.session_authorized is False
                assert session.notify_subscribed is False
        finally:
            bluez.disconnect()
            listener.disconnect()

    asyncio.run(_run())


def test_dbus_exported_signatures_properties_and_object_manager_consistency() -> None:
    from dbus_next import BusType, Variant
    from dbus_next.aio import MessageBus

    async def _run() -> None:
        mgr = CockpitStateManager(source_mode="live")
        async def _noop_patch(_p: object) -> None:
            return None

        transport = BluezBleTransport(
            mgr,
            BleConfig(enabled=True, auth_policy="paired_or_allowlist"),
            on_patch=_noop_patch,
        )
        transport.authorizer = _StubAuthorizer(allow=True)  # type: ignore[assignment]

        server_bus = await BluezBleTransport.create_message_bus(BusType.SESSION).connect()
        client_bus = await MessageBus(bus_type=BusType.SESSION).connect()
        try:
            service_name = f"com.visteon.test.ble_{os.getpid()}"
            await server_bus.request_name(service_name)
            transport.export_gatt_interfaces(server_bus)

            # 1. Verify ObjectManager.GetManagedObjects()
            om_intro = await client_bus.introspect(service_name, transport.APP_PATH)
            om_proxy = client_bus.get_proxy_object(service_name, transport.APP_PATH, om_intro)
            om_iface = om_proxy.get_interface("org.freedesktop.DBus.ObjectManager")
            managed = await om_iface.call_get_managed_objects()

            expected_gatt_paths = {
                transport.SERVICE_PATH,
                f"{transport.SERVICE_PATH}/char0",
                f"{transport.SERVICE_PATH}/char1",
                f"{transport.SERVICE_PATH}/char2",
                f"{transport.SERVICE_PATH}/char3",
            }
            assert expected_gatt_paths.issubset(set(managed.keys()))

            # 2. Verify Introspection method signatures & Properties.GetAll() match ObjectManager
            for obj_path, om_ifaces in managed.items():
                intro = await client_bus.introspect(service_name, obj_path)
                proxy = client_bus.get_proxy_object(service_name, obj_path, intro)
                props_iface = proxy.get_interface("org.freedesktop.DBus.Properties")
                for iface_name, om_props in om_ifaces.items():
                    exported_props = await props_iface.call_get_all(iface_name)
                    for prop_name, om_var in om_props.items():
                        assert prop_name in exported_props
                        assert exported_props[prop_name].signature == om_var.signature
                        assert exported_props[prop_name].value == om_var.value

            # Verify CommandNotifyChar exposes encrypt-notify in both Flags and ObjectManager
            assert managed[f"{transport.SERVICE_PATH}/char1"]["org.bluez.GattCharacteristic1"]["Flags"].value == [
                "encrypt-notify"
            ]

            # Verify method signatures via XML introspection
            tel_xml = (await client_bus.introspect(service_name, f"{transport.SERVICE_PATH}/char0")).tostring()
            root = ET.fromstring(tel_xml)
            write_args = [
                (a.attrib.get("name"), a.attrib.get("type"), a.attrib.get("direction"))
                for m in root.findall(".//interface[@name='org.bluez.GattCharacteristic1']/method[@name='WriteValue']")
                for a in m.findall("arg")
            ]
            assert write_args == [("value", "ay", "in"), ("options", "a{sv}", "in")]

            dev_xml = (await client_bus.introspect(service_name, f"{transport.SERVICE_PATH}/char3")).tostring()
            dev_root = ET.fromstring(dev_xml)
            read_args = [
                (a.attrib.get("name"), a.attrib.get("type"), a.attrib.get("direction"))
                for m in dev_root.findall(".//interface[@name='org.bluez.GattCharacteristic1']/method[@name='ReadValue']")
                for a in m.findall("arg")
            ]
            assert read_args == [("options", "a{sv}", "in"), (None, "ay", "out")]

            # 3. Successful ReadValue & WriteValue over real D-Bus
            dev_proxy = client_bus.get_proxy_object(
                service_name,
                f"{transport.SERVICE_PATH}/char3",
                await client_bus.introspect(service_name, f"{transport.SERVICE_PATH}/char3"),
            )
            dev_char = dev_proxy.get_interface("org.bluez.GattCharacteristic1")
            info_bytes = bytes(await dev_char.call_read_value({"offset": Variant("q", 0), "mtu": Variant("q", 247)}))
            info_json = json.loads(info_bytes.decode("utf-8"))
            assert info_json["device_id"] == "Visteon-Pi"

            tel_proxy = client_bus.get_proxy_object(
                service_name,
                f"{transport.SERVICE_PATH}/char0",
                await client_bus.introspect(service_name, f"{transport.SERVICE_PATH}/char0"),
            )
            tel_char = tel_proxy.get_interface("org.bluez.GattCharacteristic1")
            pkt = fragment_message(1, b'{"v":1,"t":"dev_info","p":{"model":"Realme","proto_v":1}}', 244)[0]
            await tel_char.call_write_value(
                pkt,
                {"offset": Variant("q", 0), "device": Variant("o", "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF")},
            )
            assert transport.session.session_authorized is True
        finally:
            client_bus.disconnect()
            server_bus.disconnect()

    asyncio.run(_run())


def test_dbus_error_replies_and_async_method_handler_loop_exception_behavior() -> None:
    from dbus_next import BusType, DBusError, Variant
    from dbus_next.aio import MessageBus

    async def _run() -> None:
        loop = asyncio.get_running_loop()
        loop_exceptions: list[dict] = []
        prev_handler = loop.get_exception_handler()
        loop.set_exception_handler(lambda _loop, ctx: loop_exceptions.append(ctx))

        mgr = CockpitStateManager(source_mode="live")
        async def _noop_patch(_p: object) -> None:
            return None

        transport = BluezBleTransport(
            mgr,
            BleConfig(enabled=True, auth_policy="paired_or_allowlist"),
            on_patch=_noop_patch,
        )
        transport.authorizer = _StubAuthorizer(allow=False)  # type: ignore[assignment]

        # Part A: Prove stock dbus-next MessageBus leaks DBusError into loop handler from _make_method_handler.done()
        stock_server = await MessageBus(bus_type=BusType.SESSION).connect()
        client_bus = await MessageBus(bus_type=BusType.SESSION).connect()
        try:
            stock_name = f"com.visteon.test.stock_{os.getpid()}"
            await stock_server.request_name(stock_name)
            transport.export_gatt_interfaces(stock_server)
            tel_proxy = client_bus.get_proxy_object(
                stock_name,
                f"{transport.SERVICE_PATH}/char0",
                await client_bus.introspect(stock_name, f"{transport.SERVICE_PATH}/char0"),
            )
            tel_char = tel_proxy.get_interface("org.bluez.GattCharacteristic1")
            with pytest.raises(DBusError) as exc_info:
                await tel_char.call_write_value(b"\x01\x00\x01\x00\x01\x03{}", {"offset": Variant("q", 4)})
            assert exc_info.value.type == "org.bluez.Error.InvalidOffset"
            await asyncio.sleep(0.02)
            assert len(loop_exceptions) >= 1, "Expected stock dbus-next 0.2.3 SendReply.__exit__ to leak DBusError"
        finally:
            stock_server.disconnect()
            loop_exceptions.clear()

        # Part B: Verify production create_message_bus() sends exact DBusError replies with ZERO loop exceptions
        safe_server = await BluezBleTransport.create_message_bus(BusType.SESSION).connect()
        try:
            safe_name = f"com.visteon.test.safe_{os.getpid()}"
            await safe_server.request_name(safe_name)
            transport.export_gatt_interfaces(safe_server)

            tel_proxy = client_bus.get_proxy_object(
                safe_name,
                f"{transport.SERVICE_PATH}/char0",
                await client_bus.introspect(safe_name, f"{transport.SERVICE_PATH}/char0"),
            )
            tel_char = tel_proxy.get_interface("org.bluez.GattCharacteristic1")

            # 1. InvalidOffset
            with pytest.raises(DBusError) as e_off:
                await tel_char.call_write_value(b"\x01\x00\x01\x00\x01\x03{}", {"offset": Variant("q", 2)})
            assert e_off.value.type == "org.bluez.Error.InvalidOffset"

            # 2. NotAuthorized
            with pytest.raises(DBusError) as e_auth:
                await tel_char.call_write_value(
                    b"\x01\x00\x01\x00\x01\x03{}",
                    {"device": Variant("o", "/org/bluez/hci0/dev_11_22_33_44_55_66")},
                )
            assert e_auth.value.type == "org.bluez.Error.NotAuthorized"

            # 3. Failed (malformed packet on authorized device)
            transport.authorizer = _StubAuthorizer(allow=True)  # type: ignore[assignment]
            with pytest.raises(DBusError) as e_fail:
                await tel_char.call_write_value(
                    b"\x02\x00\x01\x00\x01\x03{}",
                    {"device": Variant("o", "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF")},
                )
            assert e_fail.value.type == "org.bluez.Error.Failed"

            await asyncio.sleep(0.02)
            assert loop_exceptions == [], f"Unexpected event-loop exceptions: {loop_exceptions}"
        finally:
            loop.set_exception_handler(prev_handler)
            client_bus.disconnect()
            safe_server.disconnect()

    asyncio.run(_run())
