"""Deterministic daily water-need engine.

Pipeline:  ET0 -> ETc = Kc*ET0 -> net volume over the planted area -> add salt-flushing water (LR)
           and divide by efficiency -> compare with what the meter says was pumped -> pump run time.
No language model is involved. Every number here comes from a formula or the YAML files.
"""

from __future__ import annotations

from pydantic import BaseModel

from saqi.config import Crop, Defaults, Stage, load_defaults
from saqi.salinity import (
    LeachingResult,
    ece_from_ecw,
    expected_yield_percent,
    leaching_requirement,
)
from saqi.units import depth_area_to_litres, litres_to_m3, m3_to_litres


def crop_et(kc: float, et0_mm: float) -> float:
    """Crop evapotranspiration ETc = Kc * ET0 (mm/day), FAO-56 eq. 56."""
    if et0_mm < 0:
        raise ValueError("ET0 cannot be negative")
    return kc * et0_mm


def planted_area_m2(
    area_m2: float | None = None, palms: int | None = None, spacing_m: float | None = None
) -> float:
    """Planted area, either given directly or as palms * spacing^2."""
    if area_m2 is not None:
        if area_m2 <= 0:
            raise ValueError("area must be positive")
        return area_m2
    if palms is None or spacing_m is None:
        raise ValueError("give either area_m2, or palms and spacing_m")
    if palms <= 0 or spacing_m <= 0:
        raise ValueError("palms and spacing must be positive")
    return palms * spacing_m**2


def gross_water_need_litres(etc_mm: float, area_m2: float, lr: float, efficiency: float) -> float:
    """W_needed = ETc*A / ((1 - LR) * efficiency), in litres (FAO-29 eq. 7 plus efficiency)."""
    if not 0 <= lr < 1:
        raise ValueError("LR must be in [0, 1)")
    if not 0 < efficiency <= 1:
        raise ValueError("efficiency must be in (0, 1]")
    return depth_area_to_litres(etc_mm, area_m2) / ((1 - lr) * efficiency)


def over_irrigation_fraction(pumped_m3: float, needed_m3: float) -> float:
    """(W_pumped - W_needed) / W_needed. Positive = over-irrigation, negative = under."""
    if needed_m3 <= 0:
        raise ValueError("needed volume must be positive")
    return (pumped_m3 - needed_m3) / needed_m3


def pump_run_time_hours(volume_m3: float, pump_flow_m3_per_h: float) -> float:
    if pump_flow_m3_per_h <= 0:
        raise ValueError("pump flow must be positive")
    return volume_m3 / pump_flow_m3_per_h


class WaterNeedInput(BaseModel):
    crop: Crop
    et0_mm: float
    et0_source: str
    irrigation: str
    ecw_ds_m: float | None = None
    area_m2: float | None = None
    palms: int | None = None
    spacing_m: float | None = None
    stage: Stage = "mid"
    pumped_m3: float | None = None
    pump_flow_m3_per_h: float | None = None


class WaterNeedReport(BaseModel):
    crop_key: str
    crop_name: str
    stage: Stage
    et0_mm: float
    et0_source: str
    kc: float
    kc_note: str | None
    kc_verified: bool
    etc_mm: float
    area_m2: float
    area_formula: str
    net_litres: float
    irrigation: str
    efficiency: float
    leaching: LeachingResult | None
    lr_applied: float
    gross_litres: float | None
    gross_m3: float | None
    expected_yield_percent: float | None
    ece_estimated: float | None
    pumped_m3: float | None
    over_irrigation: float | None
    pump_flow_m3_per_h: float | None
    run_time_hours: float | None
    pumped_run_time_hours: float | None
    warnings: list[str]


def compute_water_need(inp: WaterNeedInput, defaults: Defaults | None = None) -> WaterNeedReport:
    d = defaults or load_defaults()
    warnings: list[str] = []
    if inp.irrigation not in d.irrigation_methods:
        raise ValueError(
            f"Unknown irrigation '{inp.irrigation}'. Known: {', '.join(d.irrigation_methods)}"
        )
    method = d.irrigation_methods[inp.irrigation]

    kc, kc_note = inp.crop.kc.for_stage(inp.stage)
    if not inp.crop.kc.verified:
        warnings.append(f"Kc for {inp.crop.name} is NOT verified: {inp.crop.kc.source.strip()}")
    etc = crop_et(kc, inp.et0_mm)

    area = planted_area_m2(inp.area_m2, inp.palms, inp.spacing_m)
    area_formula = (
        f"given: {area:,.0f} m2"
        if inp.area_m2 is not None
        else f"{inp.palms} palms x ({inp.spacing_m} m)^2 = {area:,.0f} m2"
    )
    net_litres = depth_area_to_litres(etc, area)

    leaching: LeachingResult | None = None
    lr_applied = 0.0
    yield_pct: float | None = None
    ece_est: float | None = None
    tol = inp.crop.salt_tolerance
    if inp.ecw_ds_m is None:
        warnings.append("No well-water EC given: no salt-flushing water added.")
    else:
        leaching = leaching_requirement(inp.ecw_ds_m, tol, method.leaching_method)
        if leaching.status == "ok" and leaching.lr is not None:
            lr_applied = leaching.lr
        elif leaching.status == "unknown_tolerance":
            warnings.append(leaching.message)
        ece_est = ece_from_ecw(inp.ecw_ds_m, d.ece_from_ecw_factor)
        yield_pct = expected_yield_percent(ece_est, tol)

    gross_litres: float | None = None
    gross_m3: float | None = None
    if leaching is None or leaching.status != "too_saline":
        gross_litres = gross_water_need_litres(etc, area, lr_applied, method.efficiency)
        gross_m3 = litres_to_m3(gross_litres)

    over: float | None = None
    if inp.pumped_m3 is not None and gross_m3 is not None:
        over = over_irrigation_fraction(inp.pumped_m3, gross_m3)

    run_h: float | None = None
    pumped_run_h: float | None = None
    if inp.pump_flow_m3_per_h is not None:
        if gross_m3 is not None:
            run_h = pump_run_time_hours(gross_m3, inp.pump_flow_m3_per_h)
        if inp.pumped_m3 is not None:
            pumped_run_h = pump_run_time_hours(inp.pumped_m3, inp.pump_flow_m3_per_h)

    return WaterNeedReport(
        crop_key=inp.crop.key,
        crop_name=inp.crop.name,
        stage=inp.stage,
        et0_mm=inp.et0_mm,
        et0_source=inp.et0_source,
        kc=kc,
        kc_note=kc_note,
        kc_verified=inp.crop.kc.verified,
        etc_mm=etc,
        area_m2=area,
        area_formula=area_formula,
        net_litres=net_litres,
        irrigation=inp.irrigation,
        efficiency=method.efficiency,
        leaching=leaching,
        lr_applied=lr_applied,
        gross_litres=gross_litres,
        gross_m3=gross_m3,
        expected_yield_percent=yield_pct,
        ece_estimated=ece_est,
        pumped_m3=inp.pumped_m3,
        over_irrigation=over,
        pump_flow_m3_per_h=inp.pump_flow_m3_per_h,
        run_time_hours=run_h,
        pumped_run_time_hours=pumped_run_h,
        warnings=warnings,
    )


__all__ = [
    "WaterNeedInput",
    "WaterNeedReport",
    "compute_water_need",
    "crop_et",
    "gross_water_need_litres",
    "m3_to_litres",
    "over_irrigation_fraction",
    "planted_area_m2",
    "pump_run_time_hours",
]
