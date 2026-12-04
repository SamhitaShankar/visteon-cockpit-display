"""FastAPI reference backend for Visteon Connected Cockpit."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .models import (
    BrowserMessage,
    MAX_WS_MESSAGE_BYTES,
    PROTOCOL_VERSION,
    ServerEnvelope,
)
from .security import is_control_authorized, is_origin_allowed, is_read_authorized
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
    app = FastAPI(title="Visteon Cockpit Reference Backend", version="1.0.0")
    manager = CockpitStateManager(source_mode=source_mode)
    clients: set[WebSocket] = set()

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

    @app.get("/api/health")
    async def health() -> dict[str, object]:
        return {
            "ok": True,
            "protocol_version": PROTOCOL_VERSION,
            "session_id": manager.session_id,
            "rev": manager.rev,
            "source_mode": manager.source_mode,
        }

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
        can_control = is_control_authorized(client_host, headers)
        await websocket.accept()
        clients.add(websocket)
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
                        if not is_read_cmd and not can_control:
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
