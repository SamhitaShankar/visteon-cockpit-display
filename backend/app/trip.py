"""Raspberry Pi-owned session trip distance accumulator."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .models import ConnectionState, VehicleState

EARTH_RADIUS_M = 6_371_000.0
MAX_GAP_MS = 15_000
MIN_DRIFT_STEP_M = 2.0
MIN_MOVING_SPEED_KMH = 1.5
MAX_STEP_DISTANCE_M = 500.0
MAX_IMPLIED_SPEED_MPS = 85.0  # ~306 km/h


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1_r = math.radians(lat1)
    lat2_r = math.radians(lat2)
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(d_lon / 2) ** 2
    )
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


@dataclass
class TripAccumulator:
    """Session-based trip accumulator independent of navigation lifecycle."""

    total_distance_m: float = 0.0
    _last_lat: float | None = None
    _last_lon: float | None = None
    _last_ts_ms: int | None = None
    _last_simulated: bool | None = None

    def reset(self, initial_m: float = 0.0) -> None:
        self.total_distance_m = max(0.0, float(initial_m))
        self._last_lat = None
        self._last_lon = None
        self._last_ts_ms = None

    def clear_anchor(self) -> None:
        self._last_lat = None
        self._last_lon = None
        self._last_ts_ms = None

    def update(self, vehicle: VehicleState, connection: ConnectionState) -> float:
        # Handle real GPS <-> Android route simulation transitions cleanly
        if (
            self._last_simulated is not None
            and self._last_simulated != vehicle.simulated
        ):
            self.reset(0.0)
        self._last_simulated = vehicle.simulated

        if not connection.android_connected:
            self.clear_anchor()
            return round(self.total_distance_m, 1)

        if (
            not vehicle.gps_valid
            or vehicle.lat is None
            or vehicle.lon is None
            or vehicle.gps_ts_ms is None
        ):
            self.clear_anchor()
            return round(self.total_distance_m, 1)

        if (
            self._last_ts_ms is None
            or self._last_lat is None
            or self._last_lon is None
        ):
            self._last_lat = vehicle.lat
            self._last_lon = vehicle.lon
            self._last_ts_ms = vehicle.gps_ts_ms
            return round(self.total_distance_m, 1)

        dt_ms = vehicle.gps_ts_ms - self._last_ts_ms
        # Reject duplicate or out-of-order samples
        if dt_ms <= 0:
            return round(self.total_distance_m, 1)

        # Do not accumulate across stale data gaps
        if dt_ms > MAX_GAP_MS:
            self._last_lat = vehicle.lat
            self._last_lon = vehicle.lon
            self._last_ts_ms = vehicle.gps_ts_ms
            return round(self.total_distance_m, 1)

        step_m = haversine_meters(
            self._last_lat, self._last_lon, vehicle.lat, vehicle.lon
        )

        # Reject stationary GPS drift
        is_stationary = (
            not vehicle.moving
            and (vehicle.speed_kmh is None or vehicle.speed_kmh < MIN_MOVING_SPEED_KMH)
        )
        if is_stationary or step_m < MIN_DRIFT_STEP_M:
            self._last_ts_ms = vehicle.gps_ts_ms
            if not is_stationary:
                self._last_lat = vehicle.lat
                self._last_lon = vehicle.lon
            return round(self.total_distance_m, 1)

        # Reject unrealistic GPS jumps
        implied_mps = step_m / (dt_ms / 1000.0)
        if step_m > MAX_STEP_DISTANCE_M or implied_mps > MAX_IMPLIED_SPEED_MPS:
            self._last_lat = vehicle.lat
            self._last_lon = vehicle.lon
            self._last_ts_ms = vehicle.gps_ts_ms
            return round(self.total_distance_m, 1)

        self.total_distance_m += step_m
        self._last_lat = vehicle.lat
        self._last_lon = vehicle.lon
        self._last_ts_ms = vehicle.gps_ts_ms
        return round(self.total_distance_m, 1)
