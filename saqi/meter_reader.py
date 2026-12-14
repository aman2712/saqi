"""Read a water meter's counter from a photo.

`read_meter(image_path) -> MeterReading` is model-agnostic: it calls a `MeterReaderBackend`.
The first backend uses a vision-capable Claude model via the Anthropic API.

The model only transcribes digit strings. The number itself (`value`) is built from those
strings in code, so the language model never does arithmetic on a reading.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
from decimal import Decimal
from pathlib import Path
from typing import Literal, Protocol

import anthropic
from pydantic import BaseModel, Field, ValidationError

from saqi.image_prep import prepare_image, sha256_hex

Issue = Literal[
    "glare",
    "blur",
    "partial",
    "rolling_digit",
    "not_a_meter",
    "dark",
    "dirt",
    "tilt",
    "occluded",
    "other",
]

PROMPT_VERSION = "v1"
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "low"

# USD per million tokens (input, output). From Anthropic's published prices as of 2026-11.
# Used only to ESTIMATE cost in the evaluation; check current pricing before relying on it.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
}


class MeterReading(BaseModel):
    """One reading of a meter photo."""

    value: float | None = Field(description="Number as displayed, e.g. 595.825. None if unread.")
    raw_digits: str | None = Field(
        description="Digits as read, with '.' before decimal (red) wheels and '?' for unreadable."
    )
    confidence: float = Field(ge=0.0, le=1.0)
    issues: list[Issue] = Field(default_factory=list)
    needs_retake: bool
    retake_reason: str | None = None
    unit: str | None = None  # unit printed on the meter, as the model copied it
    needs_confirmation: bool = False  # set by validation on a farm's first reading


class ReaderCall(BaseModel):
    """A reading plus what it cost to get it (for evaluation)."""

    reading: MeterReading
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    cost_usd: float = 0.0
    cached: bool = False
    stop_reason: str | None = None


class MeterReaderBackend(Protocol):
    def read(self, image_path: str | Path) -> ReaderCall: ...


# ----------------------------------------------------------------------------------------------
# Prompt and output schema
# ----------------------------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You read the counter of a water meter from a photo, for an irrigation assistant on farms.
Your transcription decides how long a farm pump runs and is compared with yesterday's reading.
A wrong number is much worse than no number: when in doubt, ask for a retake.

What to read
- Read only the mechanical counter: the row of digit wheels (odometer / word-wheel) in the
  counter window. Read left to right and report exactly one character per wheel you can see,
  including leading zeros.
- `integer_digits`: wheels for whole cubic metres, usually black (or white on black).
- `decimal_digits`: wheels after a decimal mark, or wheels printed in red or framed in red.
  Leave empty if there are none.
- Ignore everything else: small round pointer dials, serial numbers, year of manufacture,
  printed ratings (Qn, DN, class), brand names, unit labels and handwriting.

Rolling wheels
- A wheel can be caught between two digits, showing the bottom of one and the top of the next.
  Always report the LOWER of the two digits (the one that is leaving the window), e.g. between
  3 and 4 report 3; between 9 and 0 report 9. Add "rolling_digit" to `issues`. A cleanly rolling
  wheel is not by itself a reason to retake.

Never guess
- If any wheel cannot be read with certainty (glare, blur, dirt, shadow, darkness, something
  covering it, tilt, or the counter cut off by the photo edge), put "?" in that position, set
  `needs_retake` to true, list the causes in `issues`, and say in `reason` what the worker
  should do differently (one short sentence).
- If you cannot tell how many wheels the counter has, because it is cut off at an edge
  or covered, add "partial" and set `needs_retake` to true.
- If the photo is not a water meter with a digit counter (for example a clock, a pressure
  gauge, an electricity meter, or no meter at all), set `is_water_meter` to false, add
  "not_a_meter", leave both digit fields empty and set `needs_retake` to true.

Confidence
- `confidence` is your probability (0 to 1) that every digit you reported is correct.
  Use values below 0.8 whenever any wheel needed effort to read.
"""

USER_TEXT = "Read this water meter. Answer only with the JSON object."

OUTPUT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "is_water_meter": {"type": "boolean"},
        "integer_digits": {
            "type": "string",
            "description": "Whole-m3 wheels, left to right; digits or '?'.",
        },
        "decimal_digits": {
            "type": "string",
            "description": "Decimal/red wheels, left to right; digits or '?'. Empty if none.",
        },
        "unit": {"type": "string", "description": "Unit printed on the meter, or empty."},
        "confidence": {"type": "number"},
        "issues": {
            "type": "array",
            "items": {"type": "string", "enum": list(Issue.__args__)},  # type: ignore[attr-defined]
        },
        "needs_retake": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": [
        "is_water_meter",
        "integer_digits",
        "decimal_digits",
        "unit",
        "confidence",
        "issues",
        "needs_retake",
        "reason",
    ],
    "additionalProperties": False,
}


class _ModelOutput(BaseModel):
    is_water_meter: bool
    integer_digits: str
    decimal_digits: str
    unit: str
    confidence: float
    issues: list[Issue]
    needs_retake: bool
    reason: str


_DIGITS = re.compile(r"^[0-9?]*$")


def reading_from_model_output(out: _ModelOutput) -> MeterReading:
    """Turn the model's transcription into a MeterReading. Builds `value` deterministically."""
    issues = list(dict.fromkeys(out.issues))  # dedupe, keep order
    integer = out.integer_digits.strip().replace(" ", "")
    decimal = out.decimal_digits.strip().replace(" ", "")
    confidence = min(1.0, max(0.0, out.confidence))
    needs_retake = out.needs_retake
    reason = out.reason.strip() or None

    if not out.is_water_meter:
        if "not_a_meter" not in issues:
            issues.append("not_a_meter")
        return MeterReading(
            value=None,
            raw_digits=None,
            confidence=confidence,
            issues=issues,
            needs_retake=True,
            retake_reason=reason or "Not a water meter.",
        )

    if not _DIGITS.match(integer) or not _DIGITS.match(decimal) or not integer:
        return MeterReading(
            value=None,
            raw_digits=(integer + ("." + decimal if decimal else "")) or None,
            confidence=confidence,
            issues=issues or ["other"],
            needs_retake=True,
            retake_reason=reason or "Counter digits could not be read.",
        )

    raw = integer + ("." + decimal if decimal else "")
    if "?" in raw:
        return MeterReading(
            value=None,
            raw_digits=raw,
            confidence=confidence,
            issues=issues,
            needs_retake=True,
            retake_reason=reason or "Some digits are unreadable.",
        )

    value = float(Decimal(raw))
    return MeterReading(
        value=value,
        raw_digits=raw,
        confidence=confidence,
        issues=issues,
        needs_retake=needs_retake,
        retake_reason=reason if needs_retake else None,
        unit=out.unit.strip() or None,
    )


# ----------------------------------------------------------------------------------------------
# Claude backend
# ----------------------------------------------------------------------------------------------


def default_cache_dir() -> Path:
    return Path(os.environ.get("SAQI_CACHE_DIR", ".cache/saqi")) / "meter_reader"


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    price = PRICES_PER_MTOK.get(model)
    if price is None:
        return float("nan")
    return (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000


class ClaudeMeterReader:
    """Reads meters with a vision-capable Claude model. Responses are cached on disk.

    Cache key: sha256(prepared image bytes) + model + effort + PROMPT_VERSION, so reruns are free
    and any prompt change invalidates the cache.
    """

    def __init__(
        self,
        model: str | None = None,
        effort: str | None = None,
        cache_dir: Path | None = None,
        client: anthropic.Anthropic | None = None,
        use_fallbacks: bool = True,
    ) -> None:
        self.model = model or os.environ.get("SAQI_READER_MODEL", DEFAULT_MODEL)
        self.effort = effort or os.environ.get("SAQI_READER_EFFORT", DEFAULT_EFFORT)
        self.cache_dir = (cache_dir or default_cache_dir()) / self.model / self.effort
        self._client = client
        self.use_fallbacks = use_fallbacks

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        return self._client

    def _cache_path(self, image_hash: str) -> Path:
        return self.cache_dir / PROMPT_VERSION / f"{image_hash}.json"

    def _call_api(self, jpeg: bytes) -> tuple[str, int, int, str | None]:
        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.standard_b64encode(jpeg).decode("ascii"),
                },
            },
            {"type": "text", "text": USER_TEXT},
        ]
        kwargs: dict = {
            "model": self.model,
            "max_tokens": 8000,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": content}],
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
            },
        }
        if self.use_fallbacks:
            # Server-side fallback: if a safety classifier declines, the API retries on a
            # fallback model inside the same call.
            msg = self.client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
            )
        else:
            msg = self.client.messages.create(**kwargs)
        text = "".join(b.text for b in msg.content if b.type == "text")
        return text, msg.usage.input_tokens, msg.usage.output_tokens, msg.stop_reason

    def read(self, image_path: str | Path) -> ReaderCall:
        jpeg = prepare_image(image_path)
        image_hash = sha256_hex(jpeg)
        cache_file = self._cache_path(image_hash)
        if cache_file.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            call = ReaderCall.model_validate(cached)
            call.cached = True
            return call

        start = time.perf_counter()
        text, in_tok, out_tok, stop = self._call_api(jpeg)
        latency = time.perf_counter() - start

        if stop == "refusal":
            reading = MeterReading(
                value=None,
                raw_digits=None,
                confidence=0.0,
                issues=["other"],
                needs_retake=True,
                retake_reason="The model declined to read this image.",
            )
        else:
            try:
                reading = reading_from_model_output(_ModelOutput.model_validate_json(text))
            except (ValidationError, json.JSONDecodeError):
                reading = MeterReading(
                    value=None,
                    raw_digits=None,
                    confidence=0.0,
                    issues=["other"],
                    needs_retake=True,
                    retake_reason=f"Invalid model output (stop_reason={stop}).",
                )
        call = ReaderCall(
            reading=reading,
            model=self.model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_s=latency,
            cost_usd=estimate_cost_usd(self.model, in_tok, out_tok),
            stop_reason=stop,
        )
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(call.model_dump_json(), encoding="utf-8")
        return call


_default_backend: MeterReaderBackend | None = None


def read_meter(image_path: str | Path, backend: MeterReaderBackend | None = None) -> MeterReading:
    """Read a meter photo with the given backend (default: Claude)."""
    global _default_backend
    if backend is None:
        if _default_backend is None:
            _default_backend = ClaudeMeterReader()
        backend = _default_backend
    return backend.read(image_path).reading
