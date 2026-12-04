"""Hardware sensor provider interfaces and ADS1115 I2C adapter."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Protocol

from .models import SensorReading, SensorsState


class SensorProvider(Protocol):
    async def read_all(self) -> SensorsState: ...


@dataclass
class Ads1115Config:
    i2c_address: int = 0x48
    gain: int = 1
    fuel_channel: int = 0
    battery_channel: int = 1
    fuel_min_v: float = 0.0
    fuel_max_v: float = 3.3
    battery_min_v: float = 0.0
    battery_max_v: float = 3.3


def _normalize_pct(voltage: float, v_min: float, v_max: float) -> float:
    if v_max <= v_min:
        return 0.0
    pct = ((voltage - v_min) / (v_max - v_min)) * 100.0
    return round(max(0.0, min(100.0, pct)), 1)


def _unavailable_reading(unit: str, source: str) -> SensorReading:
    return SensorReading(
        value=None,
        unit=unit,  # type: ignore[arg-type]
        available=False,
        valid=False,
        source=source,
        sample_ts_ms=None,
        fresh=False,
    )


class Ads1115SensorAdapter:
    """ADS1115 I2C ADC adapter with lazy Raspberry Pi imports.

    Reads hardware once per sampling cycle off the asyncio event loop.
    Marks missing hardware unavailable (never substitutes 0 for unavailable).
    """

    def __init__(self, config: Ads1115Config | None = None) -> None:
        self.config = config or Ads1115Config()
        self._ads = None
        self._hw_checked = False
        self._hw_available = False

    def _init_hardware_sync(self) -> bool:
        if self._hw_checked:
            return self._hw_available
        self._hw_checked = True
        try:
            import board  # type: ignore[import-not-found]
            import busio  # type: ignore[import-not-found]
            import adafruit_ads1x15.ads1115 as ADS  # type: ignore[import-not-found]

            i2c = busio.I2C(board.SCL, board.SDA)
            self._ads = ADS.ADS1115(
                i2c, address=self.config.i2c_address, gain=self.config.gain
            )
            self._hw_available = True
        except Exception:
            self._ads = None
            self._hw_available = False
        return self._hw_available

    def _read_channel_sync(self, channel: int) -> float | None:
        if not self._hw_available or self._ads is None:
            return None
        try:
            from adafruit_ads1x15.analog_in import AnalogIn  # type: ignore[import-not-found]

            chan_attr = getattr(self._ads, f"P{channel}", channel)
            return float(AnalogIn(self._ads, chan_attr).voltage)
        except Exception:
            return None

    async def read_all(self) -> SensorsState:
        now_ms = int(time.time() * 1000)
        ok = await asyncio.to_thread(self._init_hardware_sync)
        if not ok:
            return SensorsState(
                fuel=_unavailable_reading("%", "ads1115_a0_unavailable"),
                battery=_unavailable_reading("%", "ads1115_a1_unavailable"),
                engine_temp=_unavailable_reading("°C", "unconfigured"),
            )

        fuel_v, batt_v = await asyncio.gather(
            asyncio.to_thread(self._read_channel_sync, self.config.fuel_channel),
            asyncio.to_thread(self._read_channel_sync, self.config.battery_channel),
        )

        fuel = (
            SensorReading(
                value=_normalize_pct(
                    fuel_v, self.config.fuel_min_v, self.config.fuel_max_v
                ),
                unit="%",
                available=True,
                valid=True,
                source=f"ads1115_a{self.config.fuel_channel}",
                sample_ts_ms=now_ms,
                fresh=True,
            )
            if fuel_v is not None
            else _unavailable_reading("%", f"ads1115_a{self.config.fuel_channel}")
        )

        battery = (
            SensorReading(
                value=_normalize_pct(
                    batt_v, self.config.battery_min_v, self.config.battery_max_v
                ),
                unit="%",
                available=True,
                valid=True,
                source=f"ads1115_a{self.config.battery_channel}",
                sample_ts_ms=now_ms,
                fresh=True,
            )
            if batt_v is not None
            else _unavailable_reading("%", f"ads1115_a{self.config.battery_channel}")
        )

        return SensorsState(
            fuel=fuel,
            battery=battery,
            engine_temp=_unavailable_reading("°C", "unconfigured"),
        )


class DemoSensorProvider:
    """Deterministic demo sensor provider (ADS1115 pot positions, no engine temp)."""

    async def read_all(self) -> SensorsState:
        now_ms = int(time.time() * 1000)
        return SensorsState(
            fuel=SensorReading(
                value=78.0,
                unit="%",
                available=True,
                valid=True,
                source="demo_ads1115_a0",
                sample_ts_ms=now_ms,
                fresh=True,
            ),
            battery=SensorReading(
                value=82.0,
                unit="%",
                available=True,
                valid=True,
                source="demo_ads1115_a1",
                sample_ts_ms=now_ms,
                fresh=True,
            ),
            engine_temp=_unavailable_reading("°C", "unconfigured"),
        )
