"""Meter-reading validation rules, model-output parsing and image metadata stripping."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from saqi.image_prep import prepare_image
from saqi.meter_reader import MeterReading, _ModelOutput, reading_from_model_output
from saqi.validation import validate_reading


def _reading(value: float | None, confidence: float = 0.95, **kw) -> MeterReading:
    return MeterReading(
        value=value,
        raw_digits=None if value is None else str(value),
        confidence=confidence,
        issues=kw.get("issues", []),
        needs_retake=kw.get("needs_retake", False),
        retake_reason=kw.get("retake_reason"),
    )


# --- validation rules ---


def test_valid_reading_passes_and_gives_pumped_volume() -> None:
    r = validate_reading(_reading(1041.0), previous_value=1000.0, pump_flow_m3_per_h=15)
    assert r.passed and not r.reading.needs_retake
    assert r.pumped_m3 == pytest.approx(41.0)


def test_reading_below_previous_fails() -> None:
    r = validate_reading(_reading(990.0), previous_value=1000.0, pump_flow_m3_per_h=15)
    assert not r.passed and r.reading.needs_retake
    assert "below the previous" in (r.reading.retake_reason or "")
    assert r.pumped_m3 is None


def test_increase_above_pump_capacity_fails() -> None:
    # 15 m3/h * 24 h = 360 m3 max; 400 m3 is impossible
    r = validate_reading(_reading(1400.0), previous_value=1000.0, pump_flow_m3_per_h=15)
    assert not r.passed and "exceeds" in (r.reading.retake_reason or "")


def test_increase_exactly_at_capacity_passes() -> None:
    r = validate_reading(_reading(1360.0), previous_value=1000.0, pump_flow_m3_per_h=15)
    assert r.passed


def test_capacity_scales_with_elapsed_hours() -> None:
    r = validate_reading(
        _reading(1400.0), previous_value=1000.0, pump_flow_m3_per_h=15, hours_since_previous=48
    )
    assert r.passed  # 720 m3 possible in 48 h


def test_low_confidence_requires_retake() -> None:
    r = validate_reading(
        _reading(1041.0, confidence=0.5), previous_value=1000.0, min_confidence=0.8
    )
    assert not r.passed and "Low confidence" in (r.reading.retake_reason or "")


def test_model_retake_flag_is_kept() -> None:
    reading = _reading(1041.0, needs_retake=True, retake_reason="Glare on the last wheel.")
    r = validate_reading(reading, previous_value=1000.0)
    assert not r.passed and "Glare" in (r.reading.retake_reason or "")


def test_no_value_requires_retake() -> None:
    r = validate_reading(_reading(None, retake_reason="Counter covered."))
    assert not r.passed and r.reading.needs_retake


def test_first_reading_without_history_passes() -> None:
    assert validate_reading(_reading(5.0)).passed


# --- model output -> MeterReading ---


def _out(**kw) -> _ModelOutput:
    base = dict(
        is_water_meter=True,
        integer_digits="00595",
        decimal_digits="825",
        unit="m3",
        confidence=0.97,
        issues=[],
        needs_retake=False,
        reason="",
    )
    base.update(kw)
    return _ModelOutput(**base)


def test_value_is_built_in_code() -> None:
    r = reading_from_model_output(_out())
    assert r.value == pytest.approx(595.825) and r.raw_digits == "00595.825"
    assert not r.needs_retake


def test_question_mark_forces_retake() -> None:
    r = reading_from_model_output(_out(integer_digits="005?5"))
    assert r.value is None and r.needs_retake


def test_not_a_meter() -> None:
    r = reading_from_model_output(_out(is_water_meter=False, integer_digits="", decimal_digits=""))
    assert r.needs_retake and "not_a_meter" in r.issues and r.value is None


def test_garbage_digits_rejected() -> None:
    r = reading_from_model_output(_out(integer_digits="12a4"))
    assert r.value is None and r.needs_retake


# --- image metadata ---


def test_prepare_image_strips_exif(tmp_path: Path) -> None:
    src = tmp_path / "with_exif.jpg"
    img = Image.new("RGB", (800, 600), (120, 130, 140))
    exif = Image.Exif()
    exif[0x010F] = "SomeCameraMaker"  # Make
    exif[0x8825] = {2: (25.0, 1.0, 0.0)}  # GPS IFD: latitude
    img.save(src, exif=exif)
    assert Image.open(src).getexif()  # precondition: the source has metadata

    out = tmp_path / "clean.jpg"
    out.write_bytes(prepare_image(src))
    cleaned = Image.open(out)
    assert not cleaned.getexif()
    assert "exif" not in cleaned.info and "icc_profile" not in cleaned.info
