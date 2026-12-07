"""Android -> Pi album artwork chunk reassembler, SHA-256 validator, and bounded cache."""

from __future__ import annotations

import base64
import hashlib
import math
from dataclasses import dataclass, field
from typing import Any

MAX_ARTWORK_BYTES = 24 * 1024  # 24 KiB hard upper bound matching Android
MAX_ARTWORK_CACHE_ENTRIES = 16
ALLOWED_ARTWORK_MIME = {"image/jpeg", "image/jpg", "image/png", "image/webp"}


@dataclass
class _InFlightArtwork:
    artwork_id: str
    mime_type: str
    total_bytes: int
    total_chunks: int
    max_chunk_bytes: int
    sha256_full: str
    chunks: list[bytes | None] = field(init=False)
    received_count: int = 0
    received_bytes: int = 0

    def __post_init__(self) -> None:
        self.chunks = [None] * self.total_chunks


class ArtworkTransferReceiver:
    """Bounded album artwork receiver with SHA-256 verification."""

    def __init__(self, cache: dict[str, tuple[bytes, str]]) -> None:
        self._cache = cache
        self._inflight: _InFlightArtwork | None = None

    def reset(self) -> None:
        self._inflight = None

    def handle_meta(self, p: dict[str, Any]) -> bool:
        art_id = str(p.get("art_id") or "").strip()
        mime = str(p.get("mime") or "image/jpeg").strip().lower()
        if mime == "image/jpg":
            mime = "image/jpeg"
        total_bytes = p.get("bytes")
        total_chunks = p.get("chunks")
        max_chunk_bytes = p.get("chunk_bytes")
        sha256_full = str(p.get("sha256") or "").strip().lower()

        if not art_id or mime not in ALLOWED_ARTWORK_MIME:
            return False
        if not isinstance(total_bytes, int) or not (1 <= total_bytes <= MAX_ARTWORK_BYTES):
            return False
        if not isinstance(total_chunks, int) or total_chunks <= 0:
            return False
        if not isinstance(max_chunk_bytes, int) or max_chunk_bytes <= 0:
            return False
        if len(sha256_full) != 64 or any(c not in "0123456789abcdef" for c in sha256_full):
            return False
        if total_chunks < math.ceil(total_bytes / max_chunk_bytes):
            return False

        self._inflight = _InFlightArtwork(
            artwork_id=art_id,
            mime_type=mime,
            total_bytes=total_bytes,
            total_chunks=total_chunks,
            max_chunk_bytes=max_chunk_bytes,
            sha256_full=sha256_full,
        )
        return True

    def handle_chunk(self, p: dict[str, Any]) -> bool:
        inflight = self._inflight
        if inflight is None:
            return False

        art_id = str(p.get("art_id") or "").strip()
        seq = p.get("seq")
        tot = p.get("tot")
        b64 = p.get("d")

        if art_id != inflight.artwork_id:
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

    def handle_end(self, p: dict[str, Any]) -> str | None:
        """Finalize artwork; returns artwork_id if validated and cached, else None."""
        art_id = str(p.get("art_id") or "").strip()
        status = str(p.get("status") or "").strip().upper()
        chunks_sent = p.get("chunks_sent")
        inflight = self._inflight

        if status != "COMPLETE":
            if inflight is not None and inflight.artwork_id == art_id:
                self._inflight = None
            return None

        if inflight is None or inflight.artwork_id != art_id:
            return None

        self._inflight = None
        if (
            inflight.received_count != inflight.total_chunks
            or inflight.received_bytes != inflight.total_bytes
            or (isinstance(chunks_sent, int) and chunks_sent != inflight.total_chunks)
            or any(c is None for c in inflight.chunks)
        ):
            return None

        combined = b"".join(c for c in inflight.chunks if c is not None)
        actual_sha = hashlib.sha256(combined).hexdigest().lower()
        if actual_sha != inflight.sha256_full:
            return None

        if art_id in self._cache:
            del self._cache[art_id]
        self._cache[art_id] = (combined, inflight.mime_type)
        while len(self._cache) > MAX_ARTWORK_CACHE_ENTRIES:
            oldest_key = next(iter(self._cache))
            del self._cache[oldest_key]
        return art_id
