"""Read a handheld EC (salinity) meter's display from a photo.

Same pattern as `saqi.meter_reader`: the vision model only copies the characters on the
display and the unit printed next to them. Code builds the number, converts the unit to dS/m
and checks it (`validate_ec`). A photo-read EC value is always confirmed by the farm (YES)
before it is used, like a farm's first meter reading.
"""

from __future__ import annotations

import base64
import json
import os
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal, Protocol

import anthropic
from pydantic import BaseModel, ValidationError

from saqi.config import load_defaults
from saqi.image_prep import prepare_image

EcUnit = Literal["uS_cm", "mS_cm", "dS_m", "ppm", "other", "none"]
EcIssue = Literal["glare", "blur", "partial", "dark", "not_ec_meter", "tilt", "occluded", "other"]

MAX_PLAUSIBLE_DS_M = 60.0  # seawater is about 55 dS/m; anything above is a misread or wrong unit
DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = """\
You read the display of a handheld EC (electrical conductivity / salinity) meter from a photo,
for an irrigation assistant on farms. The value decides how much extra water a farm uses to
flush salt. A wrong number is worse than no number: when in doubt, ask for a retake.

- Copy the main reading exactly as displayed into `display`, including a decimal point if one
  is shown (e.g. "7.21", "1450", "0.85"). Do not convert or round.
- `unit`: the conductivity unit shown with the reading: uS_cm (µS/cm), mS_cm (mS/cm),
  dS_m (dS/m), ppm (TDS mode, also ppt), other, or none if no unit is visible.
- Ignore temperature readings (°C/°F), battery icons, and brand or model text.
- If any character cannot be read with certainty (glare, blur, cut off, dark, at an angle),
  put "?" in its place, set `needs_retake` true, and list the causes in `issues`.
- If the photo is not an EC/TDS meter display, set `is_ec_meter` false, add "not_ec_meter",
  leave `display` empty and set `needs_retake` true.
- `confidence`: your probability (0 to 1) that `display` and `unit` are exactly right.
"""

OUTPUT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "is_ec_meter": {"type": "boolean"},
        "display": {"type": "string"},
        "unit": {"type": "string", "enum": list(EcUnit.__args__)},  # type: ignore[attr-defined]
        "confidence": {"type": "number"},
        "issues": {
            "type": "array",
            "items": {"type": "string", "enum": list(EcIssue.__args__)},  # type: ignore[attr-defined]
        },
        "needs_retake": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["is_ec_meter", "display", "unit", "confidence", "issues", "needs_retake",
                 "reason"],
    "additionalProperties": False,
}


class _ModelOutput(BaseModel):
    is_ec_meter: bool
    display: str
    unit: EcUnit
    confidence: float
    issues: list[EcIssue]
    needs_retake: bool
    reason: str


class EcReading(BaseModel):
    value_ds_m: float | None
    display: str | None
    unit: EcUnit
    confidence: float
    issues: list[str]
    needs_retake: bool
    # not_ec_meter | ppm | unreadable | low_confidence | out_of_range
    reason_code: str | None = None


class EcReaderBackend(Protocol):
    def read(self, image_path: str | Path) -> EcReading: ...


def to_ds_m(value: float, unit: EcUnit) -> float | None:
    """mS/cm == dS/m; µS/cm / 1000. No unit: a value above 60 is taken to be µS/cm."""
    if unit in ("mS_cm", "dS_m"):
        return value
    if unit == "uS_cm":
        return value / 1000.0
    if unit == "none":
        return value / 1000.0 if value > MAX_PLAUSIBLE_DS_M else value
    return None  # ppm / other cannot be converted reliably


def validate_ec(out: _ModelOutput, min_confidence: float | None = None) -> EcReading:
    threshold = load_defaults().min_confidence if min_confidence is None else min_confidence
    confidence = min(1.0, max(0.0, out.confidence))
    base = {"display": out.display or None, "unit": out.unit, "confidence": confidence,
            "issues": list(dict.fromkeys(out.issues))}
    if not out.is_ec_meter:
        return EcReading(value_ds_m=None, needs_retake=True, reason_code="not_ec_meter", **base)
    if out.unit == "ppm":
        return EcReading(value_ds_m=None, needs_retake=True, reason_code="ppm", **base)
    display = out.display.strip().replace(",", ".").replace(" ", "")
    if not display or "?" in display or not re.fullmatch(r"\d+(\.\d+)?|\.\d+", display):
        return EcReading(value_ds_m=None, needs_retake=True, reason_code="unreadable", **base)
    try:
        raw = float(Decimal(display))
    except InvalidOperation:
        return EcReading(value_ds_m=None, needs_retake=True, reason_code="unreadable", **base)
    value = to_ds_m(raw, out.unit)
    if value is None:
        return EcReading(value_ds_m=None, needs_retake=True, reason_code="unreadable", **base)
    if out.needs_retake:
        return EcReading(value_ds_m=None, needs_retake=True, reason_code="unreadable", **base)
    if confidence < threshold:
        return EcReading(value_ds_m=None, needs_retake=True, reason_code="low_confidence", **base)
    if not 0 < value <= MAX_PLAUSIBLE_DS_M:
        return EcReading(value_ds_m=None, needs_retake=True, reason_code="out_of_range", **base)
    return EcReading(value_ds_m=value, needs_retake=False, **base)


class ClaudeEcReader:
    def __init__(self, model: str | None = None, effort: str | None = None,
                 client: anthropic.Anthropic | None = None) -> None:
        self.model = model or os.environ.get("SAQI_READER_MODEL", DEFAULT_MODEL)
        self.effort = effort or os.environ.get("SAQI_READER_EFFORT", "low")
        self._client = client

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic()
        return self._client

    def read(self, image_path: str | Path) -> EcReading:
        jpeg = prepare_image(image_path)  # metadata stripped, resized
        msg = self.client.beta.messages.create(
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            model=self.model,
            max_tokens=8000,
            system=SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {
                        "type": "base64", "media_type": "image/jpeg",
                        "data": base64.standard_b64encode(jpeg).decode("ascii")}},
                    {"type": "text", "text": "Read this EC meter. Answer only with the JSON."},
                ],
            }],
            output_config={"effort": self.effort,
                           "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        )
        if msg.stop_reason == "refusal":
            return EcReading(value_ds_m=None, display=None, unit="none", confidence=0.0,
                             issues=["other"], needs_retake=True, reason_code="unreadable")
        text = "".join(b.text for b in msg.content if b.type == "text")
        try:
            return validate_ec(_ModelOutput.model_validate_json(text))
        except (ValidationError, json.JSONDecodeError):
            return EcReading(value_ds_m=None, display=None, unit="none", confidence=0.0,
                             issues=["other"], needs_retake=True, reason_code="unreadable")
