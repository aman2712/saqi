"""Load crop constants and engine defaults from the YAML files in saqi/data/."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

DATA_DIR = Path(__file__).parent / "data"

Stage = Literal["ini", "mid", "end"]
LeachingMethod = Literal["surface", "high_frequency"]


class CropCoefficients(BaseModel):
    ini: float
    mid: float
    end: float | tuple[float, float]
    source: str
    verified: bool
    notes: str | None = None

    def for_stage(self, stage: Stage) -> tuple[float, str | None]:
        """Return (Kc, note). For a range, returns the upper bound and a note saying so."""
        value = getattr(self, stage)
        if isinstance(value, tuple):
            low, high = value
            return high, f"FAO-56 gives a range {low}-{high}; the upper bound {high} is used."
        return float(value), None


class SaltTolerance(BaseModel):
    threshold_ece: float | None
    ece_max: float | None
    slope: float | None
    source: str
    verified: bool
    notes: str | None = None

    @property
    def known(self) -> bool:
        return self.threshold_ece is not None and self.slope is not None


class Crop(BaseModel):
    key: str
    name: str
    kc: CropCoefficients
    salt_tolerance: SaltTolerance


class IrrigationMethod(BaseModel):
    efficiency: float
    leaching_method: LeachingMethod
    assumption: bool
    source: str


class Location(BaseModel):
    name: str
    latitude: float
    longitude: float
    timezone: str


class Defaults(BaseModel):
    location: Location
    palm_spacing_m: float
    irrigation_methods: dict[str, IrrigationMethod]
    ece_from_ecw_factor: float
    min_confidence: float
    open_meteo_base_url: str
    open_meteo_timeout_s: float


def _read_yaml(name: str) -> dict:
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def load_crops() -> dict[str, Crop]:
    raw = _read_yaml("crops.yaml")["crops"]
    return {key: Crop(key=key, **value) for key, value in raw.items()}


def get_crop(key: str) -> Crop:
    crops = load_crops()
    if key not in crops:
        raise KeyError(f"Unknown crop '{key}'. Known crops: {', '.join(sorted(crops))}")
    return crops[key]


@lru_cache(maxsize=1)
def load_defaults() -> Defaults:
    raw = _read_yaml("defaults.yaml")
    return Defaults(
        location=Location(**raw["location"]),
        palm_spacing_m=raw["palm_spacing_m"]["value"],
        irrigation_methods={k: IrrigationMethod(**v) for k, v in raw["irrigation_methods"].items()},
        ece_from_ecw_factor=raw["ece_from_ecw_factor"]["value"],
        min_confidence=raw["meter_validation"]["min_confidence"],
        open_meteo_base_url=raw["open_meteo"]["base_url"],
        open_meteo_timeout_s=raw["open_meteo"]["timeout_s"],
    )
