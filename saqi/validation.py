"""Deterministic checks on a meter reading before Saqi accepts it.

Rules
1. A reading must not go below the previous reading (meters only count up).
2. The increase since the previous reading must be <= pump flow x hours elapsed
   (24 h for daily readings). A bigger jump means a misread digit or a second water source.
3. Low model confidence, or any failed rule, sets needs_retake = True with a short reason.
4. First reading of a farm: always needs_confirmation = True. The farm confirms the number
   (YES) before it is used, because rules 1-2 have nothing to compare against yet.
5. Once a reading is confirmed, the meter's digit layout (whole and decimal wheels) is known.
   A later reading with a different count sets needs_retake with reason
   "digit_count_mismatch". This catches an inserted or dropped digit, which can make the
   number about 10 times too large or too small.
"""

from __future__ import annotations

from pydantic import BaseModel

from saqi.config import load_defaults
from saqi.farm_state import FarmMeterState, confirmation_message, digit_counts
from saqi.meter_reader import MeterReading

DIGIT_COUNT_MISMATCH = "digit_count_mismatch"


class ValidationResult(BaseModel):
    reading: MeterReading
    passed: bool  # the number can be used now
    reasons: list[str]
    reason_codes: list[str] = []
    pumped_m3: float | None  # increase since the previous reading, if it is usable
    needs_confirmation: bool = False
    confirmation_message: str | None = None


def validate_reading(
    reading: MeterReading,
    previous_value: float | None = None,
    pump_flow_m3_per_h: float | None = None,
    hours_since_previous: float = 24.0,
    min_confidence: float | None = None,
    state: FarmMeterState | None = None,
) -> ValidationResult:
    threshold = load_defaults().min_confidence if min_confidence is None else min_confidence
    if state is not None:
        previous_value = state.last_confirmed_value if previous_value is None else previous_value
        pump_flow_m3_per_h = pump_flow_m3_per_h or state.pump_flow_m3_per_h
    reasons: list[str] = []
    codes: list[str] = []

    if reading.value is None:
        reasons.append(reading.retake_reason or "No number could be read.")
        codes.append("no_value")
    if reading.confidence < threshold:
        reasons.append(f"Low confidence ({reading.confidence:.2f} < {threshold:.2f}).")
        codes.append("low_confidence")

    if state is not None and state.confirmed_digits is not None and reading.value is not None:
        got = digit_counts(reading.raw_digits)
        if got != state.confirmed_digits:
            seen = got.describe() if got else repr(reading.raw_digits)
            reasons.append(
                f"{DIGIT_COUNT_MISMATCH}: this meter has {state.confirmed_digits.describe()}, "
                f"but the photo was read as {seen}."
            )
            codes.append(DIGIT_COUNT_MISMATCH)

    pumped: float | None = None
    if reading.value is not None and previous_value is not None:
        delta = reading.value - previous_value
        if delta < 0:
            reasons.append(
                f"Reading {reading.value:g} is below the previous reading {previous_value:g}."
            )
            codes.append("below_previous")
        elif pump_flow_m3_per_h is not None:
            max_possible = pump_flow_m3_per_h * hours_since_previous
            if delta > max_possible:
                reasons.append(
                    f"Increase of {delta:g} m3 exceeds what the pump can deliver "
                    f"({pump_flow_m3_per_h:g} m3/h x {hours_since_previous:g} h "
                    f"= {max_possible:g} m3)."
                )
                codes.append("above_pump_capacity")
        if not reasons:
            pumped = delta

    ok = not reasons and not reading.needs_retake
    if reading.needs_retake and reading.retake_reason and reading.retake_reason not in reasons:
        reasons.insert(0, reading.retake_reason)
        codes.insert(0, "model_retake")

    needs_confirmation = False
    message: str | None = None
    if ok and state is not None and state.is_first_reading and reading.value is not None:
        digits = digit_counts(reading.raw_digits)
        if digits is not None:
            needs_confirmation = True
            message = confirmation_message(reading.value, digits)

    updated = reading.model_copy(
        update={
            "needs_retake": not ok,
            "retake_reason": "; ".join(reasons) if reasons else None,
            "needs_confirmation": needs_confirmation,
        }
    )
    passed = ok and not needs_confirmation
    return ValidationResult(
        reading=updated,
        passed=passed,
        reasons=reasons,
        reason_codes=codes,
        pumped_m3=pumped if passed else None,
        needs_confirmation=needs_confirmation,
        confirmation_message=message,
    )
