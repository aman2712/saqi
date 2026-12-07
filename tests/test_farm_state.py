"""First-reading confirmation and the meter digit-count rule."""

from __future__ import annotations

import pytest

from saqi.farm_state import FarmMeterState, MeterDigits, confirmation_message, digit_counts
from saqi.meter_reader import MeterReading
from saqi.validation import DIGIT_COUNT_MISMATCH, validate_reading


def _r(raw: str, confidence: float = 0.95) -> MeterReading:
    return MeterReading(
        value=float(raw), raw_digits=raw, confidence=confidence, issues=[], needs_retake=False
    )


def test_digit_counts() -> None:
    assert digit_counts("00595.825") == MeterDigits(integer=5, decimal=3)
    assert digit_counts("02296570") == MeterDigits(integer=8, decimal=0)
    assert digit_counts("123?5") is None and digit_counts(None) is None


def test_confirmation_message_template() -> None:
    assert confirmation_message(48312.0, MeterDigits(integer=6)) == (
        "I read 48,312 m³. Is that correct? Reply YES or send a new photo"
    )
    assert "595.825 m³" in confirmation_message(595.825, MeterDigits(integer=5, decimal=3))


# --- first reading -------------------------------------------------------------------------


def test_first_reading_always_needs_confirmation() -> None:
    state = FarmMeterState(farm_id="farm-1")
    res = validate_reading(_r("048312"), state=state)
    assert res.needs_confirmation and res.reading.needs_confirmation
    assert not res.passed and not res.reading.needs_retake  # not wrong, just unconfirmed
    assert res.confirmation_message == (
        "I read 48,312 m³. Is that correct? Reply YES or send a new photo"
    )
    assert res.pumped_m3 is None


def test_first_reading_with_problem_asks_for_retake_not_confirmation() -> None:
    res = validate_reading(_r("048312", confidence=0.3), state=FarmMeterState(farm_id="f"))
    assert res.reading.needs_retake and not res.needs_confirmation


def test_after_confirmation_readings_pass_normally() -> None:
    state = FarmMeterState(farm_id="f", pump_flow_m3_per_h=15).confirm("048312", 48312.0)
    res = validate_reading(_r("048353"), state=state)
    assert res.passed and not res.needs_confirmation
    assert res.pumped_m3 == pytest.approx(41.0)


# --- digit-count rule ----------------------------------------------------------------------


def test_extra_digit_regression() -> None:
    """Regression: synthetic farm_bulk meter 02296570 (8 wheels) read as 022965670 (9).

    The pump-capacity rule cannot catch this on a first reading. Once the 8-digit layout is
    confirmed, the extra digit is rejected even without a previous value.
    """
    state = FarmMeterState(farm_id="bulk", confirmed_digits=MeterDigits(integer=8))
    res = validate_reading(_r("022965670"), state=state)
    assert res.reading.needs_retake and not res.passed
    assert DIGIT_COUNT_MISMATCH in res.reason_codes
    assert DIGIT_COUNT_MISMATCH in (res.reading.retake_reason or "")


def test_dropped_digit_and_decimal_mismatch() -> None:
    state = FarmMeterState(farm_id="f", confirmed_digits=MeterDigits(integer=5, decimal=3))
    assert DIGIT_COUNT_MISMATCH in validate_reading(_r("00595.82"), state=state).reason_codes
    assert DIGIT_COUNT_MISMATCH in validate_reading(_r("0595.825"), state=state).reason_codes
    assert validate_reading(_r("00595.826"), state=state).reading.needs_retake is False


def test_same_layout_passes_even_with_leading_zeros() -> None:
    state = FarmMeterState(farm_id="f", confirmed_digits=MeterDigits(integer=8))
    res = validate_reading(_r("00000123"), state=state)
    assert res.passed and res.reason_codes == []


def test_without_state_old_behaviour_is_unchanged() -> None:
    res = validate_reading(_r("022965670"))
    assert res.passed and not res.needs_confirmation
