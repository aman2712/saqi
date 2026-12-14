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


# Water meter units. The engine and the validation rules work in m3 only.
M3_PER_UNIT = {"m3": 1.0, "l": 0.001, "us_gal": 0.003785411784}

_METER_UNITS = {
    "m3": ("m3", "m³", "m^3", "м3", "м³", "cbm", "cubicmeter", "cubicmeters", "cubicmetre",
           "cubicmetres", "م3", "م³", "مترمكعب", "घनमीटर"),
    "l": ("l", "ltr", "ltrs", "litre", "litres", "liter", "liters", "л", "литр", "литры",
          "литров"),
    "us_gal": ("gal", "gals", "gallon", "gallons", "usg", "usgal", "usgals", "usgallon",
               "usgallons"),
}


def normalize_meter_unit(label: str | None) -> str | None:
    """'Gallons' -> 'us_gal'. None if the label is missing or not one of the three units, so
    the caller asks instead of assuming m3."""
    key = (label or "").lower().replace(" ", "").replace(".", "")
    return next((unit for unit, names in _METER_UNITS.items() if key in names), None)


def meter_value_to_m3(value: float, unit: str) -> float:
    return value * M3_PER_UNIT[unit]
