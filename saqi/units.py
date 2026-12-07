"""Unit conversions. 1 mm of water over 1 m^2 is exactly 1 litre."""

from __future__ import annotations

LITRES_PER_M3 = 1000.0


def depth_area_to_litres(depth_mm: float, area_m2: float) -> float:
    """Volume in litres of a water depth (mm) spread over an area (m^2)."""
    return depth_mm * area_m2


def litres_to_m3(litres: float) -> float:
    return litres / LITRES_PER_M3


def m3_to_litres(m3: float) -> float:
    return m3 * LITRES_PER_M3
