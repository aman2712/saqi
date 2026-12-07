"""What Saqi remembers about one farm's meter, between readings.

Kept deliberately small: the confirmed digit layout of the meter and the last confirmed
reading. Storage (database, WhatsApp session) comes later; this is the in-memory model the
validation rules use.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

_RAW = re.compile(r"^(\d+)(?:\.(\d+))?$")


class MeterDigits(BaseModel):
    """How many wheels the counter has: whole-m3 (integer) and decimal (red) wheels."""

    integer: int
    decimal: int = 0

    def describe(self) -> str:
        return f"{self.integer} whole + {self.decimal} decimal digits"


def digit_counts(raw_digits: str | None) -> MeterDigits | None:
    """'00595.825' -> 5 integer + 3 decimal digits. None if the string is not a clean reading."""
    if raw_digits is None:
        return None
    m = _RAW.match(raw_digits.strip())
    if not m:
        return None
    return MeterDigits(integer=len(m.group(1)), decimal=len(m.group(2) or ""))


class FarmMeterState(BaseModel):
    farm_id: str
    confirmed_digits: MeterDigits | None = None
    last_confirmed_value: float | None = None
    pump_flow_m3_per_h: float | None = None

    @property
    def is_first_reading(self) -> bool:
        return self.confirmed_digits is None

    def confirm(self, raw_digits: str, value: float) -> FarmMeterState:
        """The farm replied YES to the first reading: remember the meter's layout and value."""
        digits = digit_counts(raw_digits)
        if digits is None:
            raise ValueError(f"cannot confirm an unclean reading: {raw_digits!r}")
        return self.model_copy(update={"confirmed_digits": digits, "last_confirmed_value": value})

    def accept(self, value: float) -> FarmMeterState:
        """A later reading passed validation: it becomes the new reference value."""
        return self.model_copy(update={"last_confirmed_value": value})


def confirmation_message(value: float, digits: MeterDigits) -> str:
    """Template for the first-reading check, e.g. 'I read 48,312 m³. Is that correct? ...'."""
    number = f"{value:,.{digits.decimal}f}"
    return f"I read {number} m³. Is that correct? Reply YES or send a new photo"
