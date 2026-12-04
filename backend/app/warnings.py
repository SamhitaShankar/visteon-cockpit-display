"""Reference driving, sensor, GPS, and connection warning engine."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .models import CockpitSnapshot, WarningItem


@dataclass
class WarningThresholds:
    overspeed_margin_kmh: float = 5.0
    overspeed_hysteresis_kmh: float = 2.0
    harsh_brake_mps2: float = -4.0
    harsh_accel_mps2: float = 3.5
    driving_event_cooldown_ms: int = 15_000
    fuel_low_pct: float = 20.0
    fuel_critical_pct: float = 10.0
    battery_low_pct: float = 20.0
    battery_critical_pct: float = 10.0
    pct_hysteresis: float = 3.0
    engine_high_c: float = 105.0
    engine_overheat_c: float = 115.0
    temp_hysteresis_c: float = 4.0
    gps_stale_ms: int = 15_000


class WarningEngine:
    """Evaluates normalized cockpit snapshot into active & resolved WarningItem list."""

    def __init__(self, thresholds: WarningThresholds | None = None) -> None:
        self.thresholds = thresholds or WarningThresholds()
        self._active: dict[str, WarningItem] = {}
        self._history: list[WarningItem] = []
        self._last_trigger_ms: dict[str, int] = {}

    def _activate(
        self,
        warn_id: str,
        category: str,
        severity: str,
        message: str,
        now_ms: int,
    ) -> None:
        existing = self._active.get(warn_id)
        if existing and existing.severity == severity and existing.message == message:
            return
        item = WarningItem(
            id=warn_id,
            category=category,  # type: ignore[arg-type]
            severity=severity,  # type: ignore[arg-type]
            message=message,
            ts_ms=now_ms,
            active=True,
        )
        self._active[warn_id] = item
        self._last_trigger_ms[warn_id] = now_ms

    def _resolve(self, warn_id: str, now_ms: int) -> None:
        existing = self._active.pop(warn_id, None)
        if existing is not None:
            resolved = existing.model_copy(update={"active": False, "ts_ms": now_ms})
            self._history.insert(0, resolved)
            del self._history[25:]

    def evaluate(self, snapshot: CockpitSnapshot, now_ms: int | None = None) -> list[WarningItem]:
        ts = now_ms if now_ms is not None else int(time.time() * 1000)
        t = self.thresholds

        # 1. Connection warning
        if snapshot.connection.source_mode != "demo" and not snapshot.connection.android_connected:
            self._activate(
                "warn-bt-disconnected",
                "connection",
                "warning",
                "Phone Bluetooth disconnected",
                ts,
            )
        else:
            self._resolve("warn-bt-disconnected", ts)

        # 2. GPS availability & staleness
        v = snapshot.vehicle
        if snapshot.connection.android_connected:
            if not v.gps_valid:
                self._activate(
                    "warn-gps-unavailable",
                    "gps",
                    "warning",
                    "GPS signal unavailable",
                    ts,
                )
                self._resolve("warn-gps-stale", ts)
            else:
                self._resolve("warn-gps-unavailable", ts)
                if (
                    snapshot.connection.source_mode != "demo"
                    and v.gps_ts_ms is not None
                    and ts - v.gps_ts_ms > t.gps_stale_ms
                ):
                    self._activate(
                        "warn-gps-stale",
                        "gps",
                        "warning",
                        "GPS telemetry is stale",
                        ts,
                    )
                else:
                    self._resolve("warn-gps-stale", ts)
        else:
            self._resolve("warn-gps-unavailable", ts)
            self._resolve("warn-gps-stale", ts)

        # 3. Overspeed (with hysteresis)
        if (
            v.speed_kmh is not None
            and v.speed_limit_valid
            and v.speed_limit_kmh is not None
        ):
            over = v.speed_kmh - v.speed_limit_kmh
            if over > t.overspeed_margin_kmh:
                self._activate(
                    "warn-overspeed",
                    "driving",
                    "warning",
                    f"Overspeed: {round(v.speed_kmh)} km/h (limit {round(v.speed_limit_kmh)} km/h)",
                    ts,
                )
            elif over <= t.overspeed_hysteresis_kmh:
                self._resolve("warn-overspeed", ts)
        else:
            self._resolve("warn-overspeed", ts)

        # 4. Harsh braking & acceleration (with cooldown)
        if v.accel_mps2 is not None:
            if v.accel_mps2 <= t.harsh_brake_mps2:
                last = self._last_trigger_ms.get("warn-harsh-brake", 0)
                if ts - last >= t.driving_event_cooldown_ms:
                    self._activate(
                        "warn-harsh-brake",
                        "driving",
                        "warning",
                        f"Harsh braking detected ({v.accel_mps2:.1f} m/s²)",
                        ts,
                    )
            else:
                self._resolve("warn-harsh-brake", ts)

            if v.accel_mps2 >= t.harsh_accel_mps2:
                last = self._last_trigger_ms.get("warn-harsh-accel", 0)
                if ts - last >= t.driving_event_cooldown_ms:
                    self._activate(
                        "warn-harsh-accel",
                        "driving",
                        "warning",
                        f"Harsh acceleration detected (+{v.accel_mps2:.1f} m/s²)",
                        ts,
                    )
            else:
                self._resolve("warn-harsh-accel", ts)

        # 5. Fuel sensor (with hysteresis)
        fuel = snapshot.sensors.fuel
        if not fuel.available or not fuel.valid or fuel.value is None:
            self._resolve("warn-fuel-level", ts)
            if snapshot.connection.source_mode != "demo":
                self._activate(
                    "warn-fuel-unavail",
                    "sensor",
                    "info",
                    "Fuel sensor unavailable",
                    ts,
                )
        else:
            self._resolve("warn-fuel-unavail", ts)
            if fuel.value <= t.fuel_critical_pct:
                self._activate(
                    "warn-fuel-level",
                    "sensor",
                    "critical",
                    f"Critical fuel level ({round(fuel.value)}%)",
                    ts,
                )
            elif fuel.value <= t.fuel_low_pct:
                self._activate(
                    "warn-fuel-level",
                    "sensor",
                    "warning",
                    f"Low fuel level ({round(fuel.value)}%)",
                    ts,
                )
            elif fuel.value >= t.fuel_low_pct + t.pct_hysteresis:
                self._resolve("warn-fuel-level", ts)

        # 6. Battery sensor (with hysteresis)
        batt = snapshot.sensors.battery
        if not batt.available or not batt.valid or batt.value is None:
            self._resolve("warn-battery-level", ts)
            if snapshot.connection.source_mode != "demo":
                self._activate(
                    "warn-battery-unavail",
                    "sensor",
                    "info",
                    "Battery sensor unavailable",
                    ts,
                )
        else:
            self._resolve("warn-battery-unavail", ts)
            if batt.value <= t.battery_critical_pct:
                self._activate(
                    "warn-battery-level",
                    "sensor",
                    "critical",
                    f"Critical battery level ({round(batt.value)}%)",
                    ts,
                )
            elif batt.value <= t.battery_low_pct:
                self._activate(
                    "warn-battery-level",
                    "sensor",
                    "warning",
                    f"Low battery level ({round(batt.value)}%)",
                    ts,
                )
            elif batt.value >= t.battery_low_pct + t.pct_hysteresis:
                self._resolve("warn-battery-level", ts)

        # 7. Engine temperature sensor (with hysteresis)
        temp = snapshot.sensors.engine_temp
        if not temp.available or not temp.valid or temp.value is None:
            self._resolve("warn-engine-temp", ts)
            self._activate(
                "warn-engine-unavail",
                "sensor",
                "info",
                "Engine temperature sensor not configured",
                ts,
            )
        else:
            self._resolve("warn-engine-unavail", ts)
            if temp.value >= t.engine_overheat_c:
                self._activate(
                    "warn-engine-temp",
                    "sensor",
                    "critical",
                    f"Engine overheating ({round(temp.value)}°C)",
                    ts,
                )
            elif temp.value >= t.engine_high_c:
                self._activate(
                    "warn-engine-temp",
                    "sensor",
                    "warning",
                    f"High engine temperature ({round(temp.value)}°C)",
                    ts,
                )
            elif temp.value <= t.engine_high_c - t.temp_hysteresis_c:
                self._resolve("warn-engine-temp", ts)

        return list(self._active.values()) + self._history
