"""Automated regression tests for Day 7A.3 route, media, artwork, notifications, auth, and BLE sync."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from app.ble_gatt_server import BleConfig, BleSessionController
from app.ble_protocol import fragment_message
from app.main import create_app
from app.models import CockpitStatePatch
from app.security import is_control_authorized
from app.state_manager import CockpitStateManager


def _send_ble_env(session: BleSessionController, msg_id: int, msg_type: str, payload: dict) -> tuple[bool, str | None]:
    raw = json.dumps(
        {
            "v": 1,
            "id": msg_id,
            "t": msg_type,
            "p": payload,
        },
        separators=(",", ":"),
    ).encode("utf-8")

    async def _go() -> tuple[bool, str | None]:
        for pkt in fragment_message(msg_id, raw, att_payload_size=244):
            ok, err = await session.handle_telemetry_write(
                pkt,
                device_path="/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF",
                mtu=247,
            )
            if not ok:
                return (False, err)
        return (True, None)

    return asyncio.run(_go())


def test_route_reassembly_integrity_superseded_and_clear() -> None:
    mgr = CockpitStateManager(source_mode="live")

    async def on_patch(patch: CockpitStatePatch) -> None:
        mgr.apply_patch(patch)

    session = BleSessionController(mgr, BleConfig(auth_policy="open_lab"), on_patch=on_patch)

    # Known 2-point polyline6 string (approx Berlin)
    poly_bytes = b"u{~vFvyys@fS]"
    sha = hashlib.sha256(poly_bytes).hexdigest()
    b64_c0 = base64.b64encode(poly_bytes[:7]).decode("ascii")
    b64_c1 = base64.b64encode(poly_bytes[7:]).decode("ascii")

    # 1. Start rev 1
    assert _send_ble_env(
        session,
        1,
        "route_meta",
        {
            "sid": "s1",
            "rid": "r1",
            "rev": 1,
            "enc": "polyline6",
            "prec": 6,
            "bytes": len(poly_bytes),
            "chunks": 2,
            "chunk_bytes": 7,
            "sha256": sha,
            "dist_m": 1200.0,
            "dur_s": 180.0,
            "dst": "Alexanderplatz",
            "ts_ms": 1000,
        },
    ) == (True, None)
    assert mgr.snapshot.route.transfer_status == "transferring"
    assert mgr.snapshot.route.available is False  # incomplete route never rendered

    # 2. Send chunks & complete
    assert _send_ble_env(
        session, 2, "route_chunk",
        {"sid": "s1", "rid": "r1", "rev": 1, "seq": 0, "tot": 2, "d": b64_c0},
    ) == (True, None)
    assert _send_ble_env(
        session, 3, "route_chunk",
        {"sid": "s1", "rid": "r1", "rev": 1, "seq": 1, "tot": 2, "d": b64_c1},
    ) == (True, None)
    assert _send_ble_env(
        session, 4, "route_end",
        {"sid": "s1", "rid": "r1", "rev": 1, "status": "COMPLETE", "chunks_sent": 2, "ts_ms": 1010},
    ) == (True, None)
    assert mgr.snapshot.route.available is True
    assert mgr.snapshot.route.transfer_status == "complete"
    assert mgr.snapshot.route.destination == "Alexanderplatz"
    assert mgr.snapshot.route.geojson is not None
    assert len(mgr.snapshot.route.geojson.coordinates) >= 2

    # 3. Corrupted SHA-256 rev 2 must fail and NOT publish corrupted geojson
    assert _send_ble_env(
        session,
        5,
        "route_meta",
        {
            "sid": "s1",
            "rid": "r2",
            "rev": 2,
            "enc": "polyline6",
            "prec": 6,
            "bytes": len(poly_bytes),
            "chunks": 1,
            "chunk_bytes": 64,
            "sha256": "0" * 64,
            "dist_m": 900.0,
            "dur_s": 120.0,
            "ts_ms": 1020,
        },
    ) == (True, None)
    assert _send_ble_env(
        session, 6, "route_chunk",
        {"sid": "s1", "rid": "r2", "rev": 2, "seq": 0, "tot": 1, "d": base64.b64encode(poly_bytes).decode("ascii")},
    ) == (True, None)
    assert _send_ble_env(
        session, 7, "route_end",
        {"sid": "s1", "rid": "r2", "rev": 2, "status": "COMPLETE", "chunks_sent": 1, "ts_ms": 1030},
    ) == (True, None)
    assert mgr.snapshot.route.transfer_status == "error"

    # 4. Route clear resets route state
    assert _send_ble_env(
        session, 8, "route_clear",
        {"sid": "s1", "reason": "stopped", "ts_ms": 1040},
    ) == (True, None)
    assert mgr.snapshot.route.available is False
    assert mgr.snapshot.route.geojson is None


@pytest.mark.parametrize(
    "permission_granted,is_active,raw_state",
    [(False, True, "PLAYING"), (True, False, "STOPPED"), (True, True, "UNKNOWN")],
)
def test_ble_media_without_supported_playback_state(
    permission_granted: bool, is_active: bool, raw_state: str
) -> None:
    manager = CockpitStateManager(source_mode="live")

    async def on_patch(patch: CockpitStatePatch) -> None:
        manager.apply_patch(patch)

    session = BleSessionController(manager, BleConfig(auth_policy="open_lab"), on_patch=on_patch)
    payload = {"perm": permission_granted, "act": is_active, "state": raw_state}

    assert _send_ble_env(session, 1, "media_state", payload) == (True, None)
    assert manager.snapshot.media.playback_state == "none"
    assert manager.snapshot.media.permission_granted is permission_granted


def test_media_mapping_and_artwork_reassembly() -> None:
    mgr = CockpitStateManager(source_mode="live")

    async def on_patch(patch: CockpitStatePatch) -> None:
        mgr.apply_patch(patch)

    session = BleSessionController(mgr, BleConfig(auth_policy="open_lab"), on_patch=on_patch)

    # Media state with active track & artwork pending
    assert _send_ble_env(
        session,
        10,
        "media_state",
        {
            "perm": True,
            "act": True,
            "pkg": "com.spotify.music",
            "app": "Spotify",
            "title": "Nightline Autobahn",
            "artist": "Klangwerk Sud",
            "album": "Telemetry",
            "state": "PLAYING",
            "pos_ms": 12000,
            "dur_ms": 180000,
            "spd": 1.0,
            "pos_ts": 50000,
            "acts": {"play": True, "pause": True, "next": True, "prev": True, "seek": True},
            "vol": 10,
            "max_vol": 15,
            "art": True,
            "art_id": "art-1",
            "ts_ms": 50000,
        },
    ) == (True, None)
    assert mgr.snapshot.media.title == "Nightline Autobahn"
    assert mgr.snapshot.media.playback_state == "playing"
    assert mgr.snapshot.media.artwork_url is None  # not cached yet

    # Artwork transfer
    fake_jpg = b"\xff\xd8\xff\xe0FAKE_JPEG_DATA"
    art_sha = hashlib.sha256(fake_jpg).hexdigest()
    assert _send_ble_env(
        session,
        11,
        "artwork_meta",
        {
            "art_id": "art-1",
            "mime": "image/jpeg",
            "bytes": len(fake_jpg),
            "w": 128,
            "h": 128,
            "chunks": 1,
            "chunk_bytes": 128,
            "sha256": art_sha,
        },
    ) == (True, None)
    assert _send_ble_env(
        session,
        12,
        "artwork_chunk",
        {
            "art_id": "art-1",
            "seq": 0,
            "tot": 1,
            "d": base64.b64encode(fake_jpg).decode("ascii"),
        },
    ) == (True, None)
    assert _send_ble_env(
        session,
        13,
        "artwork_end",
        {"art_id": "art-1", "status": "COMPLETE", "chunks_sent": 1},
    ) == (True, None)

    assert "art-1" in mgr.artwork_cache
    assert mgr.snapshot.media.artwork_url == "/api/artwork/art-1"


def test_notifications_lifecycle_privacy_and_disconnect_invalidation() -> None:
    mgr = CockpitStateManager(source_mode="live")

    async def on_patch(patch: CockpitStatePatch) -> None:
        mgr.apply_patch(patch)

    session = BleSessionController(mgr, BleConfig(auth_policy="open_lab"), on_patch=on_patch)

    # Private WhatsApp message must strip preview
    assert _send_ble_env(
        session,
        20,
        "notif_event",
        {
            "eid": "wa-1",
            "op": "POSTED",
            "type": "MESSAGE",
            "prio": "NORMAL",
            "cat": "WHATSAPP",
            "pkg": "com.whatsapp",
            "app": "WhatsApp",
            "sender": "Alex",
            "preview": "Secret text",
            "snd": "NORMAL",
            "priv": "PRIVATE",
            "ts_ms": int(time.time() * 1000),
            "ttl_ms": 60000,
        },
    ) == (True, None)
    assert len(mgr.snapshot.notifications.active) == 1
    assert mgr.snapshot.notifications.active[0].private is True
    assert mgr.snapshot.notifications.active[0].preview is None

    # Incoming call -> active call, then disconnect clears stale session state
    assert _send_ble_env(
        session,
        21,
        "notif_event",
        {
            "eid": "call-1",
            "op": "POSTED",
            "type": "CALL",
            "prio": "URGENT",
            "cat": "CALL",
            "pkg": "com.android.dialer",
            "app": "Phone",
            "sender": "John",
            "call_state": "RINGING",
            "snd": "NORMAL",
            "priv": "FULL",
            "ts_ms": int(time.time() * 1000),
        },
    ) == (True, None)
    assert mgr.snapshot.notifications.incoming_call is not None

    asyncio.run(session.handle_disconnect())
    assert mgr.snapshot.connection.android_connected is False
    assert mgr.snapshot.connection.transport == "none"
    assert mgr.snapshot.notifications.incoming_call is None
    assert mgr.snapshot.notifications.active == []


def test_remote_control_authorization_and_session_cookie() -> None:
    # Localhost remains authorized even when VISTEON_ACCESS_TOKEN is configured
    assert is_control_authorized("127.0.0.1", {}, access_token="secret123") is True
    # Untrusted LAN without token is rejected
    assert is_control_authorized("10.0.5.99", {}, access_token="secret123") is False
    # Trusted host allowlist works when no token is set
    assert is_control_authorized(
        "10.0.5.102", {}, access_token="", allow_lan_control=False, trusted_hosts="10.0.5.102"
    ) is True
    assert is_control_authorized(
        "10.0.5.99", {}, access_token="", allow_lan_control=False, trusted_hosts="10.0.5.102"
    ) is False

    # HttpOnly cookie session auth flow on FastAPI
    prev_tok = os.environ.get("VISTEON_ACCESS_TOKEN")
    os.environ["VISTEON_ACCESS_TOKEN"] = "lab-secret"
    try:
        app = create_app(source_mode="demo")
        with TestClient(app) as client:
            bad = client.post("/api/auth/session", headers={"X-Visteon-Token": "wrong"})
            assert bad.status_code == 401

            ok = client.post("/api/auth/session", headers={"X-Visteon-Token": "lab-secret"})
            assert ok.status_code == 200
            assert "visteon_session" in ok.cookies
            assert is_control_authorized(
                "10.0.5.102",
                {"cookie": f"visteon_session={ok.cookies['visteon_session']}"},
                access_token="lab-secret",
            ) is True
    finally:
        if prev_tok is None:
            os.environ.pop("VISTEON_ACCESS_TOKEN", None)
        else:
            os.environ["VISTEON_ACCESS_TOKEN"] = prev_tok


def test_android_privacy_modes_fail_closed_and_call_alert_enum() -> None:
    mgr = CockpitStateManager(source_mode="live")

    async def on_patch(patch: CockpitStatePatch) -> None:
        mgr.apply_patch(patch)

    session = BleSessionController(mgr, BleConfig(auth_policy="open_lab"), on_patch=on_patch)
    now_ms = int(time.time() * 1000)

    # 1. SENDER_AND_PREVIEW keeps sender and preview
    assert _send_ble_env(
        session,
        30,
        "notif_event",
        {
            "eid": "m-full",
            "op": "POSTED",
            "type": "MESSAGE",
            "prio": "NORMAL_MESSAGE",
            "cat": "WHATSAPP",
            "pkg": "com.whatsapp",
            "app": "WhatsApp",
            "sender": "Alice",
            "preview": "Arriving in 5 min",
            "snd": "ORIGINAL_APP_SOUND",
            "priv": "SENDER_AND_PREVIEW",
            "ts_ms": now_ms,
        },
    ) == (True, None)
    item_full = next(x for x in mgr.snapshot.notifications.active if x.id == "m-full")
    assert item_full.private is False
    assert item_full.sender == "Alice"
    assert item_full.preview == "Arriving in 5 min"

    # 2. SENDER_ONLY keeps sender, strips preview
    assert _send_ble_env(
        session,
        31,
        "notif_event",
        {
            "eid": "m-sender",
            "op": "POSTED",
            "type": "MESSAGE",
            "prio": "NORMAL_MESSAGE",
            "cat": "SMS",
            "pkg": "com.google.android.apps.messaging",
            "app": "Messages",
            "sender": "Bob",
            "preview": "Sensitive OTP 1234",
            "snd": "ORIGINAL_APP_SOUND",
            "priv": "SENDER_ONLY",
            "ts_ms": now_ms,
        },
    ) == (True, None)
    item_sender = next(x for x in mgr.snapshot.notifications.active if x.id == "m-sender")
    assert item_sender.private is True
    assert item_sender.sender == "Bob"
    assert item_sender.preview is None

    # 3. APP_ONLY strips both sender and preview
    assert _send_ble_env(
        session,
        32,
        "notif_event",
        {
            "eid": "m-app",
            "op": "POSTED",
            "type": "MESSAGE",
            "prio": "NORMAL_MESSAGE",
            "cat": "INSTAGRAM",
            "pkg": "com.instagram.android",
            "app": "Instagram",
            "sender": "Carol",
            "preview": "Private DM",
            "snd": "ORIGINAL_APP_SOUND",
            "priv": "APP_ONLY",
            "ts_ms": now_ms,
        },
    ) == (True, None)
    item_app = next(x for x in mgr.snapshot.notifications.active if x.id == "m-app")
    assert item_app.private is True
    assert item_app.sender is None
    assert item_app.title is None
    assert item_app.preview is None

    # 4. Unknown privacy mode fails closed
    assert _send_ble_env(
        session,
        33,
        "notif_event",
        {
            "eid": "m-unk",
            "op": "POSTED",
            "type": "MESSAGE",
            "prio": "NORMAL_MESSAGE",
            "cat": "SMS",
            "pkg": "com.sms",
            "app": "SMS",
            "sender": "Dave",
            "preview": "Should not leak",
            "snd": "ORIGINAL_APP_SOUND",
            "priv": "UNKNOWN_FUTURE_MODE",
            "ts_ms": now_ms,
        },
    ) == (True, None)
    item_unk = next(x for x in mgr.snapshot.notifications.active if x.id == "m-unk")
    assert item_unk.private is True
    assert item_unk.sender is None
    assert item_unk.preview is None

    # 5. Actual Android CALL_ALERT + PHONE_CALL + HIGH_CALL, cleared on CALL_UPDATE ENDED
    assert _send_ble_env(
        session,
        34,
        "notif_event",
        {
            "eid": "c-real",
            "op": "POSTED",
            "type": "CALL_ALERT",
            "prio": "HIGH_CALL",
            "cat": "PHONE_CALL",
            "pkg": "com.android.dialer",
            "app": "Phone",
            "sender": "Mom",
            "call_state": "RINGING",
            "snd": "ORIGINAL_APP_SOUND",
            "priv": "SENDER_AND_PREVIEW",
            "ts_ms": now_ms,
        },
    ) == (True, None)
    assert mgr.snapshot.notifications.incoming_call is not None
    assert mgr.snapshot.notifications.incoming_call.category == "call"
    assert mgr.snapshot.notifications.incoming_call.priority == "urgent"

    assert _send_ble_env(
        session,
        35,
        "notif_event",
        {
            "eid": "c-real",
            "op": "UPDATED",
            "type": "CALL_UPDATE",
            "prio": "HIGH_CALL",
            "cat": "PHONE_CALL",
            "pkg": "com.android.dialer",
            "app": "Phone",
            "sender": "Mom",
            "call_state": "ENDED",
            "snd": "ORIGINAL_APP_SOUND",
            "priv": "SENDER_AND_PREVIEW",
            "ts_ms": now_ms + 1000,
        },
    ) == (True, None)
    assert mgr.snapshot.notifications.incoming_call is None


def test_stop_notify_does_not_disconnect_and_trip_preserved_on_disconnect() -> None:
    mgr = CockpitStateManager(source_mode="live")

    async def on_patch(patch: CockpitStatePatch) -> None:
        mgr.apply_patch(patch)

    session = BleSessionController(mgr, BleConfig(auth_policy="open_lab"), on_patch=on_patch)

    assert _send_ble_env(
        session, 40, "dev_info", {"model": "Pixel 8 Pro", "proto_v": 1}
    ) == (True, None)
    session.set_notify_subscribed(True)
    # Unsubscribing CCCD keeps physical BLE session authorized
    session.set_notify_subscribed(False)
    assert session.session_authorized is True
    assert mgr.snapshot.connection.android_connected is True

    # Two moving GPS fixes accumulate trip distance, preserved across disconnect
    now = int(time.time() * 1000)
    assert _send_ble_env(
        session,
        41,
        "veh_state",
        {"lat": 52.5200, "lon": 13.4050, "spd_kmh": 50.0, "vld": True, "frsh": True, "fix_ms": now},
    ) == (True, None)
    assert _send_ble_env(
        session,
        42,
        "veh_state",
        {"lat": 52.5205, "lon": 13.4050, "spd_kmh": 50.0, "vld": True, "frsh": True, "fix_ms": now + 3000},
    ) == (True, None)
    trip_before = mgr.snapshot.vehicle.trip_distance_m
    assert trip_before > 30.0

    asyncio.run(session.handle_disconnect())
    assert mgr.snapshot.connection.android_connected is False
    assert mgr.snapshot.vehicle.trip_distance_m == trip_before


def test_sensor_independent_live_startup_no_false_critical_warnings() -> None:
    mgr = CockpitStateManager(source_mode="live")
    assert mgr.snapshot.sensors.fuel.available is False
    assert mgr.snapshot.sensors.battery.available is False
    assert mgr.snapshot.sensors.engine_temp.available is False
    critical = [w for w in mgr.snapshot.notifications.warnings if w.active and w.severity == "critical"]
    assert critical == []
