"""FastAPI reference backend for Visteon Connected Cockpit."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .ble_gatt_server import BleConfig, BluezBleTransport
from .models import (
    BrowserMessage,
    CockpitStatePatch,
    CommandResultPayload,
    MAX_WS_MESSAGE_BYTES,
    PROTOCOL_VERSION,
    ServerEnvelope,
)
from .security import (
    extract_token,
    is_control_authorized,
    is_localhost_client,
    is_origin_allowed,
    is_read_authorized,
)
from .state_manager import CockpitStateManager

ROOT_DIR = Path(__file__).resolve().parents[2]
DIST_DIR = ROOT_DIR / "dist"


def _load_root_env() -> None:
    """Load key=value pairs from repo-root .env without overriding explicit env vars."""
    env_path = ROOT_DIR / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_root_env()
SOURCE_MODE = os.getenv("VISTEON_SOURCE_MODE", "live")


VERSATILES_ECLIPSE_STYLE = (
    "https://tiles.versatiles.org/assets/styles/eclipse/style.json"
)


def get_map_config() -> dict[str, object]:
    provider = os.getenv("VISTEON_MAP_PROVIDER", "versatiles").strip().lower()
    style_override = os.getenv("VISTEON_MAP_STYLE_URL", "").strip()
    api_key = os.getenv("VISTEON_MAP_API_KEY", "").strip()

    if style_override:
        return {
            "provider": provider,
            "requires_key": False,
            "configured": True,
            "style_url": style_override,
            "attribution": (
                "© VersaTiles / OpenStreetMap contributors"
                if provider == "versatiles"
                else "© MapTiler © OpenStreetMap contributors"
            ),
        }
    if provider == "versatiles":
        return {
            "provider": "versatiles",
            "requires_key": False,
            "configured": True,
            "style_url": VERSATILES_ECLIPSE_STYLE,
            "attribution": "© VersaTiles / OpenStreetMap contributors",
        }
    if not api_key:
        return {
            "provider": "maptiler",
            "requires_key": True,
            "configured": False,
            "style_url": None,
            "attribution": "© MapTiler © OpenStreetMap contributors",
        }
    return {
        "provider": "maptiler",
        "requires_key": True,
        "configured": True,
        "style_url": f"https://api.maptiler.com/maps/streets-v2-dark/style.json?key={api_key}",
        "attribution": "© MapTiler © OpenStreetMap contributors",
    }


def create_app(source_mode: str = SOURCE_MODE) -> FastAPI:
    manager = CockpitStateManager(source_mode=source_mode)
    clients: set[WebSocket] = set()
    ble_config = BleConfig.from_env()
    transport_mode = os.getenv("VISTEON_TRANSPORT", "ble").strip().lower()

    async def broadcast(envelope: ServerEnvelope) -> None:
        text = envelope.model_dump_json()
        stale: list[WebSocket] = []
        for ws in list(clients):
            try:
                await ws.send_text(text)
            except Exception:
                stale.append(ws)
        for ws in stale:
            clients.discard(ws)

    async def on_ble_patch(patch: CockpitStatePatch) -> None:
        await broadcast(manager.apply_patch(patch))

    ble_transport = BluezBleTransport(manager, ble_config, on_patch=on_ble_patch)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if (
            manager.source_mode == "live"
            and ble_config.enabled
            and transport_mode in ("ble", "auto")
        ):
            await ble_transport.start()
        try:
            yield
        finally:
            await ble_transport.stop()

    app = FastAPI(
        title="Visteon Cockpit Reference Backend",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.ble_transport = ble_transport
    app.state.state_manager = manager
    client_sessions: dict[WebSocket, dict[str, object]] = {}

    @app.get("/api/health")
    async def health() -> dict[str, object]:
        return {
            "ok": True,
            "protocol_version": PROTOCOL_VERSION,
            "session_id": manager.session_id,
            "rev": manager.rev,
            "source_mode": manager.source_mode,
            "ble": {
                "enabled": ble_config.enabled,
                "transport": transport_mode,
                "running": ble_transport._started,
                "advertising": ble_transport.session.advertising_registered,
                "android_connected": ble_transport.session.session_authorized,
                "notify_subscribed": ble_transport.session.notify_subscribed,
                "negotiated_mtu": ble_transport.session.negotiated_mtu,
            },
        }

    @app.post("/api/diag/ble-command")
    async def diag_ble_command(
        request: Request,
        body: dict[str, object] = Body(default_factory=dict),
    ) -> dict[str, object]:
        client_host = request.client.host if request.client else None
        if not is_control_authorized(client_host, dict(request.headers)):
            raise HTTPException(status_code=401, detail="Unauthorized")
        cmd = str(body.get("cmd", "PING")).strip().upper() or "PING"
        args = body.get("args")
        if not isinstance(args, dict):
            args = {}
        ok, code, message, data = await ble_transport.session.send_command(cmd, args)
        return {
            "ok": ok,
            "cmd": cmd,
            "code": code,
            "message": message,
            "data": data,
        }

    @app.get("/api/auth/status")
    async def auth_status(request: Request) -> dict[str, object]:
        client_host = request.client.host if request.client else None
        headers = dict(request.headers)
        return {
            "authorized": is_control_authorized(client_host, headers),
            "localhost": is_localhost_client(client_host),
            "token_required": bool(os.getenv("VISTEON_ACCESS_TOKEN", "").strip()),
        }

    @app.post("/api/auth/session")
    async def create_auth_session(request: Request, response: Response) -> dict[str, object]:
        expected = os.getenv("VISTEON_ACCESS_TOKEN", "").strip()
        headers = dict(request.headers)
        client_host = request.client.host if request.client else None
        provided = extract_token(headers)
        if expected:
            if not provided or not secrets.compare_digest(provided, expected):
                raise HTTPException(status_code=401, detail="Invalid access token")
            response.set_cookie(
                key="visteon_session",
                value=provided,
                httponly=True,
                samesite="lax",
                path="/",
            )
            for meta in client_sessions.values():
                if meta.get("host") == client_host:
                    meta["headers"] = {**dict(meta.get("headers") or {}), "cookie": f"visteon_session={provided}"}
        return {"ok": True, "authorized": True}

    @app.delete("/api/auth/session")
    async def clear_auth_session(request: Request, response: Response) -> dict[str, object]:
        client_host = request.client.host if request.client else None
        response.delete_cookie(key="visteon_session", path="/")
        for meta in client_sessions.values():
            if meta.get("host") == client_host and not is_localhost_client(client_host):
                meta["headers"] = {
                    k: v
                    for k, v in dict(meta.get("headers") or {}).items()
                    if k.lower() not in ("cookie", "authorization", "x-visteon-token")
                }
        return {"ok": True, "authorized": is_localhost_client(client_host)}

    @app.get("/api/map-config")
    async def map_config() -> dict[str, object]:
        return get_map_config()

    @app.get("/api/capabilities")
    async def capabilities(request: Request) -> dict[str, object]:
        if not is_read_authorized(dict(request.headers)):
            raise HTTPException(status_code=401, detail="Unauthorized")
        return manager.snapshot.capabilities.model_dump(mode="json")

    @app.get("/api/artwork/{artwork_id}")
    async def get_artwork(artwork_id: str, request: Request) -> Response:
        if not is_read_authorized(dict(request.headers)):
            raise HTTPException(status_code=401, detail="Unauthorized")
        item = manager.artwork_cache.get(artwork_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Artwork not found")
        data, content_type = item
        return Response(content=data, media_type=content_type)

    @app.websocket("/ws/cockpit")
    async def cockpit_ws(websocket: WebSocket) -> None:
        headers = dict(websocket.headers)
        if not is_origin_allowed(headers.get("origin")) or not is_read_authorized(headers):
            await websocket.close(code=1008)
            return
        client_host = websocket.client.host if websocket.client else None
        await websocket.accept()
        clients.add(websocket)
        client_sessions[websocket] = {"host": client_host, "headers": headers}
        try:
            await websocket.send_text(manager.make_snapshot_envelope().model_dump_json())

            async def heartbeat_loop() -> None:
                while True:
                    await asyncio.sleep(5.0)
                    await websocket.send_text(
                        manager.make_heartbeat_envelope().model_dump_json()
                    )

            hb_task = asyncio.create_task(heartbeat_loop())
            try:
                while True:
                    raw = await websocket.receive_text()
                    if len(raw.encode("utf-8")) > MAX_WS_MESSAGE_BYTES:
                        err = ServerEnvelope(
                            v=PROTOCOL_VERSION,
                            type="protocol_error",
                            session_id=manager.session_id,
                            rev=manager.rev,
                            ts_ms=int(time.time() * 1000),
                            payload={
                                "code": "MESSAGE_TOO_LARGE",
                                "message": "Message exceeds 256 KiB limit",
                                "fatal": False,
                            },
                        )
                        await websocket.send_text(err.model_dump_json())
                        continue

                    try:
                        parsed_json = json.loads(raw)
                        msg = BrowserMessage.model_validate(parsed_json)
                    except (json.JSONDecodeError, ValidationError) as exc:
                        err = ServerEnvelope(
                            v=PROTOCOL_VERSION,
                            type="protocol_error",
                            session_id=manager.session_id,
                            rev=manager.rev,
                            ts_ms=int(time.time() * 1000),
                            payload={
                                "code": "INVALID_MESSAGE",
                                "message": str(exc),
                                "fatal": False,
                            },
                        )
                        await websocket.send_text(err.model_dump_json())
                        continue

                    if msg.type == "ping":
                        await websocket.send_text(
                            manager.make_heartbeat_envelope().model_dump_json()
                        )
                    elif msg.type == "request_sync":
                        await websocket.send_text(
                            manager.make_snapshot_envelope().model_dump_json()
                        )
                    elif msg.type == "cmd":
                        cmd_name = str(msg.payload.get("cmd", ""))
                        cmd_args = msg.payload.get("args", {})
                        if not isinstance(cmd_args, dict):
                            cmd_args = {}
                        is_read_cmd = cmd_name in (
                            "GET_SYNC",
                            "GET_CAPABILITIES",
                            "GET_NAV",
                            "GET_ROUTE",
                            "GET_VEHICLE",
                            "MEDIA_GET_STATE",
                        )
                        session_meta = client_sessions.get(websocket, {})
                        can_control_now = is_control_authorized(
                            client_host,
                            dict(session_meta.get("headers") or headers),
                        )
                        if not is_read_cmd and not can_control_now:
                            res_payload = {
                                "req_id": msg.req_id,
                                "cmd": cmd_name,
                                "status": "rejected",
                                "ok": False,
                                "code": "UNAUTHORIZED_CONTROL",
                                "message": "Control commands require authorized session",
                                "data": None,
                            }
                            patch = None
                        else:
                            ble_forwarded_cmds = (
                                "PING",
                                "GET_CAPABILITIES",
                                "GET_SYNC",
                                "GET_NAV",
                                "GET_ROUTE",
                                "GET_VEHICLE",
                                "MUTE_NAV",
                                "UNMUTE_NAV",
                                "STOP_NAV",
                                "MEDIA_GET_STATE",
                                "MEDIA_PLAY",
                                "MEDIA_PAUSE",
                                "MEDIA_NEXT",
                                "MEDIA_PREV",
                                "MEDIA_SEEK",
                                "MEDIA_SET_VOLUME",
                            )
                            if (
                                manager.source_mode == "live"
                                and cmd_name in ble_forwarded_cmds
                                and ble_transport.session.session_authorized
                            ):
                                ble_args = dict(cmd_args)
                                if cmd_name == "MEDIA_SEEK" and "position_ms" in ble_args and "pos_ms" not in ble_args:
                                    ble_args["pos_ms"] = ble_args["position_ms"]
                                if cmd_name == "MEDIA_SET_VOLUME" and "volume_pct" in ble_args and "vol" not in ble_args:
                                    pct = float(ble_args["volume_pct"])
                                    steps = manager.snapshot.media.max_volume_steps or 15
                                    ble_args["vol"] = max(0, min(steps, round((pct / 100.0) * steps)))

                                ok, code, message, data = await ble_transport.session.send_command(
                                    cmd_name, ble_args
                                )
                                res = CommandResultPayload(
                                    req_id=msg.req_id,
                                    cmd=cmd_name,
                                    status="confirmed" if ok else "failed",
                                    ok=ok,
                                    code=code,
                                    message=message,
                                    data=data,
                                )
                                res_payload = res.model_dump(mode="json")
                                patch = None
                                if ok and cmd_name in (
                                    "MUTE_NAV",
                                    "UNMUTE_NAV",
                                    "STOP_NAV",
                                    "MEDIA_PLAY",
                                    "MEDIA_PAUSE",
                                    "MEDIA_NEXT",
                                    "MEDIA_PREV",
                                    "MEDIA_SEEK",
                                    "MEDIA_SET_VOLUME",
                                ):
                                    _, patch = manager.handle_command(
                                        msg.req_id, cmd_name, cmd_args
                                    )
                            else:
                                res, patch = manager.handle_command(
                                    msg.req_id, cmd_name, cmd_args
                                )
                                res_payload = res.model_dump(mode="json")
                        cmd_res_env = ServerEnvelope(
                            v=PROTOCOL_VERSION,
                            type="cmd_res",
                            session_id=manager.session_id,
                            rev=manager.rev,
                            ts_ms=int(time.time() * 1000),
                            payload=res_payload,
                        )
                        await websocket.send_text(cmd_res_env.model_dump_json())
                        if patch is not None:
                            await broadcast(manager.apply_patch(patch))
            finally:
                hb_task.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            clients.discard(websocket)
            client_sessions.pop(websocket, None)

    if DIST_DIR.is_dir():
        assets_dir = DIST_DIR / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}")
        async def spa_fallback(full_path: str) -> FileResponse:
            candidate = (DIST_DIR / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(DIST_DIR):
                return FileResponse(candidate)
            return FileResponse(DIST_DIR / "index.html")

    return app


app = create_app()
