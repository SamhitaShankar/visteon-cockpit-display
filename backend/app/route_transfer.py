"""Android -> Pi route geometry transfer reassembler and SHA-256 validator."""

from __future__ import annotations

import base64
import math
import hashlib
from dataclasses import dataclass, field
from typing import Any

from .android_adapter import normalize_route_payload
from .models import RouteState

MAX_ROUTE_GEOMETRY_BYTES = 512 * 1024  # 512 KiB bounded safety cap


@dataclass
class _InFlightRoute:
    session_id: str
    route_id: str
    revision: int
    encoding: str
    precision: int
    total_bytes: int
    total_chunks: int
    max_chunk_bytes: int
    sha256_full: str
    total_distance_m: float
    total_duration_s: float
    destination_name: str | None
    chunks: list[bytes | None] = field(init=False)
    received_count: int = 0
    received_bytes: int = 0

    def __post_init__(self) -> None:
        self.chunks = [None] * self.total_chunks


class RouteTransferReceiver:
    """Bounded route reassembler matching Android's RouteTransferReassembler contract."""

    def __init__(self, max_completed_history: int = 32) -> None:
        self._max_completed_history = max_completed_history
        self._inflight: _InFlightRoute | None = None
        self._highest_rev_by_session: dict[str, int] = {}
        self._terminal_keys: list[str] = []
        self._committed_key: str | None = None

    def reset(self) -> None:
        self._inflight = None
        self._committed_key = None

    def _record_terminal(self, key: str) -> None:
        if key not in self._terminal_keys:
            self._terminal_keys.append(key)
            if len(self._terminal_keys) > self._max_completed_history:
                self._terminal_keys.pop(0)

    def handle_meta(self, p: dict[str, Any], current_route: RouteState) -> RouteState | None:
        sid = str(p.get("sid") or "").strip()
        rid = str(p.get("rid") or "").strip()
        rev = p.get("rev")
        enc = str(p.get("enc") or "").strip().lower()
        prec = p.get("prec")
        total_bytes = p.get("bytes")
        total_chunks = p.get("chunks")
        max_chunk_bytes = p.get("chunk_bytes")
        sha256_full = str(p.get("sha256") or "").strip().lower()

        if not sid or not rid or not isinstance(rev, int) or rev <= 0:
            return None
        if enc != "polyline6" or prec != 6:
            return None
        if not isinstance(total_bytes, int) or not (1 <= total_bytes <= MAX_ROUTE_GEOMETRY_BYTES):
            return None
        if not isinstance(total_chunks, int) or total_chunks <= 0:
            return None
        if not isinstance(max_chunk_bytes, int) or max_chunk_bytes <= 0:
            return None
        if len(sha256_full) != 64 or any(c not in "0123456789abcdef" for c in sha256_full):
            return None

        expected_min_chunks = math.ceil(total_bytes / max_chunk_bytes)
        if total_chunks < expected_min_chunks:
            return None

        highest_rev = self._highest_rev_by_session.get(sid, 0)
        if rev < highest_rev:
            return None

        key = f"{sid}|{rid}|{rev}"
        if key in self._terminal_keys:
            return None

        dist_m = p.get("dist_m")
        dur_s = p.get("dur_s")
        dst = p.get("dst")

        # Newer meta supersedes any incomplete previous transfer
        self._inflight = _InFlightRoute(
            session_id=sid,
            route_id=rid,
            revision=rev,
            encoding=enc,
            precision=prec,
            total_bytes=total_bytes,
            total_chunks=total_chunks,
            max_chunk_bytes=max_chunk_bytes,
            sha256_full=sha256_full,
            total_distance_m=float(dist_m) if isinstance(dist_m, (int, float)) and dist_m >= 0 else 0.0,
            total_duration_s=float(dur_s) if isinstance(dur_s, (int, float)) and dur_s >= 0 else 0.0,
            destination_name=dst.strip() if isinstance(dst, str) and dst.strip() else None,
        )

        return current_route.model_copy(
            update={
                "session_id": sid,
                "route_id": rid,
                "rev": rev,
                "transfer_status": "transferring",
                "destination": self._inflight.destination_name or current_route.destination,
                "distance_m": self._inflight.total_distance_m,
                "duration_s": self._inflight.total_duration_s,
            }
        )

    def handle_chunk(self, p: dict[str, Any]) -> bool:
        inflight = self._inflight
        if inflight is None:
            return False

        sid = str(p.get("sid") or "").strip()
        rid = str(p.get("rid") or "").strip()
        rev = p.get("rev")
        seq = p.get("seq")
        tot = p.get("tot")
        b64 = p.get("d")

        if sid != inflight.session_id or rid != inflight.route_id or rev != inflight.revision:
            return False
        if tot != inflight.total_chunks or not isinstance(seq, int) or not (0 <= seq < inflight.total_chunks):
            return False
        if inflight.chunks[seq] is not None or not isinstance(b64, str):
            return False

        try:
            decoded = base64.b64decode(b64, validate=True)
        except Exception:
            self._inflight = None
            return False

        if (
            not decoded
            or len(decoded) > inflight.max_chunk_bytes
            or inflight.received_bytes + len(decoded) > inflight.total_bytes
        ):
            self._inflight = None
            return False

        inflight.chunks[seq] = decoded
        inflight.received_count += 1
        inflight.received_bytes += len(decoded)
        return True

    def handle_end(self, p: dict[str, Any], current_route: RouteState) -> RouteState | None:
        sid = str(p.get("sid") or "").strip()
        rid = str(p.get("rid") or "").strip()
        rev = p.get("rev")
        status = str(p.get("status") or "").strip().upper()
        chunks_sent = p.get("chunks_sent")
        key = f"{sid}|{rid}|{rev}"

        inflight = self._inflight
        if status != "COMPLETE":
            if (
                inflight is not None
                and inflight.session_id == sid
                and inflight.route_id == rid
                and inflight.revision == rev
            ):
                self._inflight = None
            self._record_terminal(key)
            if status == "CLEARED":
                self._committed_key = None
                return RouteState(available=False, transfer_status="idle")
            return current_route.model_copy(
                update={"transfer_status": "error" if status == "ERROR" else "idle"}
            )

        if (
            inflight is None
            or inflight.session_id != sid
            or inflight.route_id != rid
            or inflight.revision != rev
        ):
            return None

        self._inflight = None
        if (
            inflight.received_count != inflight.total_chunks
            or inflight.received_bytes != inflight.total_bytes
            or (isinstance(chunks_sent, int) and chunks_sent != inflight.total_chunks)
            or any(c is None for c in inflight.chunks)
        ):
            return current_route.model_copy(update={"transfer_status": "error"})

        combined = b"".join(c for c in inflight.chunks if c is not None)
        actual_sha = hashlib.sha256(combined).hexdigest().lower()
        if actual_sha != inflight.sha256_full:
            return current_route.model_copy(update={"transfer_status": "error"})

        try:
            polyline6 = combined.decode("utf-8")
        except UnicodeDecodeError:
            return current_route.model_copy(update={"transfer_status": "error"})

        route_state = normalize_route_payload(
            session_id=inflight.session_id,
            route_id=inflight.route_id,
            rev=inflight.revision,
            polyline6=polyline6,
            destination=inflight.destination_name,
            distance_m=inflight.total_distance_m,
            duration_s=inflight.total_duration_s,
        )
        if not route_state.available or route_state.geojson is None:
            return current_route.model_copy(update={"transfer_status": "error"})

        self._committed_key = key
        self._highest_rev_by_session[inflight.session_id] = max(
            self._highest_rev_by_session.get(inflight.session_id, 0),
            inflight.revision,
        )
        self._record_terminal(key)
        return route_state

    def handle_clear(self, p: dict[str, Any]) -> RouteState:
        sid = p.get("sid")
        self._inflight = None
        self._committed_key = None
        return RouteState(
            session_id=sid if isinstance(sid, str) and sid.strip() else None,
            route_id=None,
            rev=None,
            available=False,
            transfer_status="idle",
            geojson=None,
        )
