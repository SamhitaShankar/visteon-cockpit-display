"""Backend unit and WebSocket integration tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.android_adapter import decode_polyline6, volume_pct_to_android_step
from app.main import create_app
from app.models import BrowserMessage, CockpitSnapshot, ServerEnvelope
from app.sensors import Ads1115SensorAdapter

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "shared" / "protocol" / "fixtures"


def test_shared_protocol_fixtures_validate() -> None:
    snap_data = json.loads((FIXTURES_DIR / "snapshot_v1.json").read_text(encoding="utf-8"))
    env = ServerEnvelope.model_validate(snap_data)
    CockpitSnapshot.model_validate(env.payload)

    patch_data = json.loads((FIXTURES_DIR / "state_patch_v1.json").read_text(encoding="utf-8"))
    ServerEnvelope.model_validate(patch_data)

    cmd_data = json.loads((FIXTURES_DIR / "cmd_and_res_v1.json").read_text(encoding="utf-8"))
    BrowserMessage.model_validate(cmd_data["cmd"])
    ServerEnvelope.model_validate(cmd_data["cmd_res"])


def test_polyline6_and_volume_normalization() -> None:
    # _p~iF~ps|U_ulLnnqC_mqNvxq`@ in polyline5; test simple known polyline6
    coords = decode_polyline6("_izlhA_izlhA")
    assert len(coords) == 1
    assert volume_pct_to_android_step(50, 15) == 8
    assert volume_pct_to_android_step(0, 15) == 0
    assert volume_pct_to_android_step(100, 15) == 15


@pytest.mark.asyncio
async def test_ads1115_graceful_unavailable_on_non_pi() -> None:
    adapter = Ads1115SensorAdapter()
    readings = await adapter.read_all()
    assert readings.fuel.available is False
    assert readings.fuel.value is None
    assert readings.battery.available is False
    assert readings.battery.value is None
    assert readings.engine_temp.available is False
    assert readings.engine_temp.value is None


def test_fastapi_health_capabilities_and_ws() -> None:
    app = create_app(source_mode="demo")
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True

    caps = client.get("/api/capabilities")
    assert caps.status_code == 200
    assert "MEDIA_PLAY" in caps.json()["supported_commands"]

    with client.websocket_connect("/ws/cockpit") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "snapshot"
        assert snap["v"] == 1

        # Send valid command
        ws.send_json(
            {
                "v": 1,
                "type": "cmd",
                "req_id": "test-req-1",
                "ts_ms": 1733236000000,
                "payload": {"cmd": "MEDIA_PAUSE", "args": {}},
            }
        )
        cmd_res = ws.receive_json()
        assert cmd_res["type"] == "cmd_res"
        assert cmd_res["payload"]["req_id"] == "test-req-1"
        assert cmd_res["payload"]["ok"] is True

        patch = ws.receive_json()
        assert patch["type"] == "state_patch"
        assert patch["payload"]["media"]["playback_state"] == "paused"

        # Send malformed JSON
        ws.send_text("{not-json")
        err = ws.receive_json()
        assert err["type"] == "protocol_error"
        assert err["payload"]["code"] == "INVALID_MESSAGE"


def test_warning_engine_thresholds_hysteresis_and_recovery() -> None:
    from app.models import CockpitStatePatch
    from app.state_manager import CockpitStateManager

    mgr = CockpitStateManager(source_mode="live")
    v = mgr.snapshot.vehicle.model_copy(
        update={
            "speed_kmh": 80.0,
            "speed_limit_kmh": 70.0,
            "speed_limit_valid": True,
            "gps_valid": True,
        }
    )
    mgr.apply_patch(CockpitStatePatch(vehicle=v))
    active_ids = {w.id for w in mgr.snapshot.notifications.warnings if w.active}
    assert "warn-overspeed" in active_ids

    # Within hysteresis (73 km/h vs 70 + 2 = 72) stays active
    v2 = v.model_copy(update={"speed_kmh": 73.0})
    mgr.apply_patch(CockpitStatePatch(vehicle=v2))
    active_ids = {w.id for w in mgr.snapshot.notifications.warnings if w.active}
    assert "warn-overspeed" in active_ids

    # Below hysteresis (71 km/h) resolves
    v3 = v.model_copy(update={"speed_kmh": 71.0})
    mgr.apply_patch(CockpitStatePatch(vehicle=v3))
    active_ids = {w.id for w in mgr.snapshot.notifications.warnings if w.active}
    assert "warn-overspeed" not in active_ids
    resolved = [w for w in mgr.snapshot.notifications.warnings if w.id == "warn-overspeed"]
    assert resolved and resolved[0].active is False


def test_trip_accumulator_validity_drift_jumps_and_sim_transition() -> None:
    from app.models import ConnectionState, VehicleState
    from app.trip import TripAccumulator

    conn = ConnectionState(
        pi_connected=True,
        android_connected=True,
        transport="rfcomm",
        device_name="Phone",
        protocol_compatible=True,
        last_comm_ms=1000,
        android_available=True,
        sensors_available=True,
        source_mode="live",
    )
    base_v = VehicleState(
        speed_kmh=50.0,
        accel_mps2=0.0,
        speed_limit_kmh=50.0,
        speed_limit_valid=True,
        speed_limit_source="maplibre",
        trip_distance_m=0.0,
        lat=52.5170,
        lon=13.3880,
        heading_deg=90.0,
        gps_accuracy_m=4.0,
        gps_valid=True,
        gps_ts_ms=10_000,
        moving=True,
        android_tracking=True,
        simulated=False,
    )

    acc = TripAccumulator()
    assert acc.update(base_v, conn) == 0.0

    # Valid ~68m step over 5s
    v2 = base_v.model_copy(update={"lon": 13.3890, "gps_ts_ms": 15_000})
    d1 = acc.update(v2, conn)
    assert 60.0 < d1 < 75.0

    # Duplicate/out-of-order timestamp rejected
    v_dup = v2.model_copy(update={"lon": 13.3900, "gps_ts_ms": 15_000})
    assert acc.update(v_dup, conn) == d1

    # Stationary drift rejected
    v_stat = v2.model_copy(
        update={"lon": 13.3892, "gps_ts_ms": 18_000, "moving": False, "speed_kmh": 0.5}
    )
    assert acc.update(v_stat, conn) == d1

    # Unrealistic GPS jump (> 500m in 1s) rejected
    v_jump = v2.model_copy(update={"lon": 13.4100, "gps_ts_ms": 19_000})
    assert acc.update(v_jump, conn) == d1

    # Transition from real GPS to Android route simulation resets trip
    v_sim = v_jump.model_copy(update={"simulated": True, "gps_ts_ms": 20_000})
    assert acc.update(v_sim, conn) == 0.0


def test_map_config_endpoint_and_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VISTEON_MAP_PROVIDER", "versatiles")
    monkeypatch.delenv("VISTEON_MAP_STYLE_URL", raising=False)
    app = create_app(source_mode="live")
    client = TestClient(app)

    res = client.get("/api/map-config")
    assert res.status_code == 200
    assert res.json()["provider"] == "versatiles"
    assert res.json()["requires_key"] is False
    assert res.json()["configured"] is True
    assert (
        res.json()["style_url"]
        == "https://tiles.versatiles.org/assets/styles/eclipse/style.json"
    )

    monkeypatch.setenv("VISTEON_MAP_PROVIDER", "maptiler")
    monkeypatch.setenv("VISTEON_MAP_STYLE_URL", "")
    monkeypatch.delenv("VISTEON_MAP_API_KEY", raising=False)
    res2 = client.get("/api/map-config")
    assert res2.json()["configured"] is False

    monkeypatch.setenv("VISTEON_MAP_API_KEY", "test-key")
    res3 = client.get("/api/map-config")
    assert res3.json()["configured"] is True
    assert (
        res3.json()["style_url"]
        == "https://api.maptiler.com/maps/streets-v2-dark/style.json?key=test-key"
    )


def test_access_control_origin_and_multi_client_sync(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.security import is_control_authorized, is_origin_allowed

    assert is_origin_allowed("http://localhost:5173") is True
    assert is_origin_allowed("http://raspberrypi.local:8000") is True
    assert is_origin_allowed("http://192.168.1.50:8000") is True
    assert is_origin_allowed("https://evil.example.com") is False

    assert is_control_authorized("127.0.0.1", {}) is True
    assert is_control_authorized("192.168.1.42", {}) is False

    monkeypatch.setenv("VISTEON_ACCESS_TOKEN", "secret-token")
    app = create_app(source_mode="demo")
    client = TestClient(app)

    # Health stays accessible
    assert client.get("/api/health").status_code == 200
    # Capabilities requires token when configured
    assert client.get("/api/capabilities").status_code == 401
    assert (
        client.get(
            "/api/capabilities", headers={"Authorization": "Bearer secret-token"}
        ).status_code
        == 200
    )

    # Multi-client WS broadcast with valid token
    with (
        client.websocket_connect(
            "/ws/cockpit", headers={"Authorization": "Bearer secret-token"}
        ) as ws1,
        client.websocket_connect(
            "/ws/cockpit", headers={"Authorization": "Bearer secret-token"}
        ) as ws2,
    ):
        s1 = ws1.receive_json()
        s2 = ws2.receive_json()
        assert s1["type"] == "snapshot"
        assert s2["type"] == "snapshot"

        ws1.send_json(
            {
                "v": 1,
                "type": "cmd",
                "req_id": "multi-1",
                "ts_ms": 1733236000000,
                "payload": {"cmd": "MEDIA_PAUSE", "args": {}},
            }
        )
        res1 = ws1.receive_json()
        assert res1["type"] == "cmd_res"
        p1 = ws1.receive_json()
        p2 = ws2.receive_json()
        assert p1["type"] == "state_patch"
        assert p2["type"] == "state_patch"
        assert p2["rev"] == p1["rev"]
