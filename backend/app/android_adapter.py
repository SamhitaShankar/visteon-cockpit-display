"""Android transport adapter interface and fixture normalization."""

from __future__ import annotations

import base64
from typing import Any, Protocol

from .models import GeoJsonLineString, RouteState


def decode_polyline6(encoded: str) -> list[tuple[float, float]]:
    """Decode a polyline6 string (lat, lon) into GeoJSON [lon, lat] coordinates."""
    coords: list[tuple[float, float]] = []
    index = 0
    lat = 0
    lon = 0
    length = len(encoded)

    while index < length:
        for is_lon in (False, True):
            shift = 0
            result = 0
            while index < length:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lon:
                lon += delta
            else:
                lat += delta
        coords.append((round(lon / 1e6, 6), round(lat / 1e6, 6)))
    return coords


def normalize_route_payload(
    session_id: str | None,
    route_id: str | None,
    rev: int | None,
    polyline6: str | None,
    origin: str | None = None,
    destination: str | None = None,
    distance_m: float | None = None,
    duration_s: float | None = None,
) -> RouteState:
    if not polyline6:
        return RouteState(
            session_id=session_id,
            route_id=route_id,
            rev=rev,
            available=False,
            transfer_status="idle",
            origin=origin,
            destination=destination,
            distance_m=distance_m,
            duration_s=duration_s,
            geojson=None,
        )
    coords = decode_polyline6(polyline6)
    geojson = (
        GeoJsonLineString(type="LineString", coordinates=coords)
        if len(coords) >= 2
        else None
    )
    return RouteState(
        session_id=session_id,
        route_id=route_id,
        rev=rev,
        available=geojson is not None,
        transfer_status="complete" if geojson is not None else "error",
        origin=origin,
        destination=destination,
        distance_m=distance_m,
        duration_s=duration_s,
        geojson=geojson,
    )


def decode_artwork_base64(b64_payload: str) -> bytes:
    return base64.b64decode(b64_payload.encode("ascii"), validate=True)


def volume_pct_to_android_step(volume_pct: float, max_steps: int) -> int:
    clamped = max(0.0, min(100.0, volume_pct))
    return round((clamped / 100.0) * max_steps)


class AndroidTransportAdapter(Protocol):
    """Interface for Day 7A BlueZ RFCOMM/BLE transport."""

    async def send_command(
        self, cmd: str, args: dict[str, Any]
    ) -> tuple[bool, str | None, str | None, dict[str, Any] | None]: ...
