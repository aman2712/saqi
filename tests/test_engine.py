"""Water-need engine tests. Expected values are worked out by hand in the comments."""

from __future__ import annotations

import pytest

from saqi.config import SaltTolerance, get_crop, load_crops, load_defaults
from saqi.salinity import ece_from_ecw, expected_yield_percent, leaching_requirement
from saqi.units import depth_area_to_litres, litres_to_m3, m3_to_litres
from saqi.water_need import (
    WaterNeedInput,
    compute_water_need,
    crop_et,
    gross_water_need_litres,
    over_irrigation_fraction,
    planted_area_m2,
    pump_run_time_hours,
)

PALM = get_crop("date_palm").salt_tolerance  # a = 4.0, b = 3.57


# --- units ---


def test_one_mm_over_one_m2_is_one_litre() -> None:
    assert depth_area_to_litres(1.0, 1.0) == 1.0


def test_units_round_trip() -> None:
    # 3.25 mm over 12,800 m2 = 41,600 L = 41.6 m3
    litres = depth_area_to_litres(3.25, 12_800)
    assert litres == pytest.approx(41_600)
    assert litres_to_m3(litres) == pytest.approx(41.6)
    assert m3_to_litres(41.6) == pytest.approx(41_600)


# --- area / ETc ---


def test_area_from_palms_and_spacing() -> None:
    assert planted_area_m2(palms=200, spacing_m=8) == 12_800  # 200 * 64


def test_area_given_directly_wins() -> None:
    assert planted_area_m2(area_m2=5_000, palms=200, spacing_m=8) == 5_000


def test_area_requires_inputs() -> None:
    with pytest.raises(ValueError):
        planted_area_m2()


def test_crop_et() -> None:
    assert crop_et(0.95, 4.0) == pytest.approx(3.8)


# --- leaching requirement ---


def test_lr_surface_hand_worked() -> None:
    # FAO-29 eq. 9: LR = 6 / (5*4.0 - 6) = 6/14 = 0.428571
    r = leaching_requirement(6.0, PALM, "surface")
    assert r.status == "ok"
    assert r.lr == pytest.approx(6 / 14)


def test_lr_high_frequency_hand_worked() -> None:
    # ECe_max = 4.0 + 100/3.57 = 32.0112; LR = 6 / (2 * 32.0112) = 0.093717
    r = leaching_requirement(6.0, PALM, "high_frequency")
    assert r.status == "ok"
    assert r.lr == pytest.approx(6 / (2 * (4.0 + 100 / 3.57)))
    assert r.lr == pytest.approx(0.093717, abs=1e-6)


def test_lr_tomato_surface_hand_worked() -> None:
    # a = 2.5: LR = 2 / (12.5 - 2) = 0.190476
    tol = get_crop("tomato").salt_tolerance
    assert leaching_requirement(2.0, tol, "surface").lr == pytest.approx(2 / 10.5)


def test_lr_zero_salinity_is_zero() -> None:
    assert leaching_requirement(0.0, PALM, "surface").lr == 0.0


@pytest.mark.parametrize("ecw", [10.0, 12.0, 25.0])
def test_too_saline_surface(ecw: float) -> None:
    # 5*4.0 - ECw <= ECw when ECw >= 10, so LR >= 1: no number, just a status.
    r = leaching_requirement(ecw, PALM, "surface")
    assert r.status == "too_saline"
    assert r.lr is None


def test_too_saline_high_frequency() -> None:
    # LR >= 1 when ECw >= 2*ECe_max = 64.02
    assert leaching_requirement(70.0, PALM, "high_frequency").status == "too_saline"
    assert leaching_requirement(60.0, PALM, "high_frequency").status == "ok"


def test_unknown_tolerance() -> None:
    tol = SaltTolerance(threshold_ece=None, ece_max=None, slope=None, source="x", verified=False)
    r = leaching_requirement(5.0, tol, "surface")
    assert r.status == "unknown_tolerance" and r.lr is None


def test_too_saline_engine_returns_no_volume() -> None:
    report = compute_water_need(
        WaterNeedInput(
            crop=get_crop("tomato"),
            et0_mm=5,
            et0_source="test",
            irrigation="flood",
            ecw_ds_m=8.0,
            area_m2=1000,
            pumped_m3=10,
            pump_flow_m3_per_h=10,
        )
    )
    assert report.leaching is not None and report.leaching.status == "too_saline"
    assert report.gross_m3 is None and report.over_irrigation is None
    assert report.run_time_hours is None


# --- yield ---


def test_yield_linear_region() -> None:
    # 100 - 3.57 * (9 - 4) = 82.15
    assert expected_yield_percent(9.0, PALM) == pytest.approx(82.15)


def test_yield_clamped_high() -> None:
    assert expected_yield_percent(2.0, PALM) == 100.0  # below threshold -> full yield


def test_yield_clamped_low() -> None:
    assert expected_yield_percent(40.0, PALM) == 0.0  # 100 - 3.57*36 < 0


def test_ece_from_ecw() -> None:
    assert ece_from_ecw(6.0, 1.5) == pytest.approx(9.0)


@pytest.mark.parametrize(
    ("crop", "ece50_table"),
    [("date_palm", 18), ("tomato", 7.6), ("cucumber", 6.3)],
)
def test_salt_constants_reproduce_fao29_table4(crop: str, ece50_table: float) -> None:
    """a + 100/b must match the 0 % column and a + 50/b the 50 % column of FAO-29 Table 4.

    Tolerance 0.2 dS/m: Table 4 is rounded, and b comes from FAO-29 eq. (11).
    """
    tol = get_crop(crop).salt_tolerance
    assert tol.threshold_ece is not None and tol.slope is not None and tol.ece_max is not None
    assert tol.threshold_ece + 100 / tol.slope == pytest.approx(tol.ece_max, abs=0.2)
    assert tol.threshold_ece + 50 / tol.slope == pytest.approx(ece50_table, abs=0.2)


# --- gross need, comparison, pump time ---


def test_gross_water_need_hand_worked() -> None:
    # 3.249 mm * 12,800 m2 = 41,587.2 L; / ((1 - 0.1) * 0.9) = 41,587.2 / 0.81 = 51,342.2 L
    assert gross_water_need_litres(3.249, 12_800, 0.1, 0.9) == pytest.approx(51_342.22, rel=1e-6)


def test_gross_rejects_bad_lr() -> None:
    with pytest.raises(ValueError):
        gross_water_need_litres(3, 100, 1.0, 0.9)


def test_over_irrigation_sign_and_size() -> None:
    assert over_irrigation_fraction(90, 30) == pytest.approx(2.0)  # 3x the need = +200 %
    assert over_irrigation_fraction(41, 50) == pytest.approx(-0.18)  # under-irrigation
    assert over_irrigation_fraction(50, 50) == 0.0


def test_pump_run_time() -> None:
    assert pump_run_time_hours(51.0, 15.0) == pytest.approx(3.4)
    with pytest.raises(ValueError):
        pump_run_time_hours(10, 0)


def test_full_demo_scenario() -> None:
    # 200 palms * 64 m2 = 12,800 m2; ET0 3.42; Kc 0.95 -> ETc 3.249 mm
    # drip LR = 0.093717; gross = 41,587.2 / ((1 - 0.093717) * 0.90) = 50,986.6 L
    report = compute_water_need(
        WaterNeedInput(
            crop=get_crop("date_palm"),
            et0_mm=3.42,
            et0_source="test",
            irrigation="drip",
            ecw_ds_m=6.0,
            palms=200,
            spacing_m=8,
            pumped_m3=41,
            pump_flow_m3_per_h=15,
        )
    )
    expected_l = 3.249 * 12_800 / ((1 - 6 / (2 * (4.0 + 100 / 3.57))) * 0.90)
    assert report.area_m2 == 12_800
    assert report.etc_mm == pytest.approx(3.249)
    assert report.gross_litres == pytest.approx(expected_l)
    assert report.gross_m3 == pytest.approx(50.99, abs=0.01)
    assert report.over_irrigation == pytest.approx(41 / (expected_l / 1000) - 1)
    assert report.over_irrigation < 0
    assert report.run_time_hours == pytest.approx(expected_l / 1000 / 15)
    # expected yield at ECe = 1.5 * 6 = 9 dS/m
    assert report.expected_yield_percent == pytest.approx(82.15)


def test_every_crop_has_sources_and_flags() -> None:
    for crop in load_crops().values():
        assert crop.kc.source.strip()
        assert crop.salt_tolerance.source.strip()
        assert isinstance(crop.kc.verified, bool)


def test_unverified_crop_warns() -> None:
    report = compute_water_need(
        WaterNeedInput(
            crop=get_crop("rhodes_grass"),
            et0_mm=5,
            et0_source="t",
            irrigation="flood",
            ecw_ds_m=4.0,
            area_m2=10_000,
        )
    )
    assert any("NOT verified" in w for w in report.warnings)
    assert report.leaching is not None and report.leaching.status == "unknown_tolerance"
    assert report.lr_applied == 0.0


def test_tomato_end_stage_range_uses_upper_bound() -> None:
    kc, note = get_crop("tomato").kc.for_stage("end")
    assert kc == 0.90 and note is not None


def test_defaults_efficiencies() -> None:
    m = load_defaults().irrigation_methods
    assert (m["drip"].efficiency, m["bubbler"].efficiency, m["flood"].efficiency) == (0.9, 0.8, 0.6)
