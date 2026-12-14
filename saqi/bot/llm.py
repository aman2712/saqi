"""The two jobs the language model does in the bot, and nothing else.

1. `extract()`: work out what a free-text message means and pull simple values out of it
   ("my pump does about 15 cubic metres an hour" -> intent=pump_flow, number=15, unit=m3_per_h).
   Called only when the deterministic parsers in `saqi.bot.text` find nothing. The caller
   checks any extracted number against the digits the user actually typed.
2. `phrase()`: turn the engine's facts into a short, friendly reply in the user's language,
   writing a {placeholder} for every number. Code fills the placeholders and the grounding
   guard checks the result (`saqi.bot.grounding`).

Both calls use structured outputs, a short timeout and no retries: if the model is slow or
fails, the bot falls back to deterministic parsing or the YAML template, so a farmer always
gets an answer.
"""

from __future__ import annotations

import json
import logging
from typing import Literal, Protocol

import anthropic
from pydantic import BaseModel, ValidationError

log = logging.getLogger("saqi.bot.llm")

Intent = Literal[
    "help", "status", "lang", "reset", "delete", "yes", "no", "demo", "setup", "simulate", "ec",
    "pump_flow", "crop", "irrigation", "location", "language_choice", "greeting", "question",
    "other",
]
Unit = Literal["m3", "m3_per_h", "l_per_s", "l_per_min", "ds_m", "ms_cm", "us_cm", "m2",
               "hectare", "dunum", "palms", "none"]

LANG_NAMES = {"en": "English", "ar": "Arabic (Gulf-friendly Modern Standard Arabic)",
              "hi": "Hindi (simple, everyday Hindi in Devanagari)"}


class Extraction(BaseModel):
    intent: Intent
    number: float | None
    unit: Unit
    crop: Literal["date_palm", "tomato", "cucumber", "rhodes_grass", "none"]
    irrigation: Literal["drip", "bubbler", "flood", "none"]
    location: Literal["mezairaa", "madinat_zayed", "ghayathi", "none"]
    language: Literal["en", "ar", "hi", "none"]


def _nullable_number() -> dict:
    return {"anyOf": [{"type": "number"}, {"type": "null"}]}


EXTRACT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": list(Intent.__args__)},  # type: ignore[attr-defined]
        "number": _nullable_number(),
        "unit": {"type": "string", "enum": list(Unit.__args__)},  # type: ignore[attr-defined]
        "crop": {"type": "string", "enum": ["date_palm", "tomato", "cucumber", "rhodes_grass",
                                            "none"]},
        "irrigation": {"type": "string", "enum": ["drip", "bubbler", "flood", "none"]},
        "location": {"type": "string", "enum": ["mezairaa", "madinat_zayed", "ghayathi",
                                                "none"]},
        "language": {"type": "string", "enum": ["en", "ar", "hi", "none"]},
    },
    "required": ["intent", "number", "unit", "crop", "irrigation", "location", "language"],
    "additionalProperties": False,
}

EXTRACT_SYSTEM = """\
You classify one WhatsApp message sent to Saqi, an irrigation assistant for date-palm and
vegetable farms in Al Dhafra (Abu Dhabi). Messages may be in English, Arabic, Hindi or a mix,
and may be informal or misspelled. You never answer the message; you only fill the JSON.

Intents
- help, status, lang (change language), reset (clear the farm), delete (erase my data),
  yes / no (answer to "is this reading correct?"), demo (try the demo farm), setup (set up
  my own farm), greeting, question (anything asked that is not a command), other.
- simulate: wants to add a simulated day of pumping; `number` = cubic metres.
- ec: gives well-water salinity; `number` = value, `unit` = ds_m / ms_cm / us_cm / none.
- pump_flow: gives the pump's flow rate; `number` and `unit` (m3_per_h, l_per_s, l_per_min).
- crop: says what is grown; `crop`, and `number` with `unit` = palms (a count of palm trees)
  or m2 / hectare / dunum (an area).
- irrigation: says how the farm is irrigated (`irrigation`).
- location: names the farm's town (`location`).
- language_choice: picks a language (`language`).

Numbers
- Copy only a number the user actually wrote, as digits or as words ("fifteen" -> 15).
  Never estimate, convert or calculate. If no number is given, `number` is null.
- Use "none" for any field that does not apply.

The current step of the conversation is given as context; use it to resolve short answers
(e.g. "2" during the irrigation question means irrigation option 2 = bubbler).
"""

PHRASE_SCHEMA: dict = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}

PHRASE_SYSTEM = """\
You write WhatsApp replies for Saqi, an irrigation assistant used by farm workers in
Al Dhafra (Abu Dhabi). You receive a reference reply and named placeholders. Rewrite the
reference as a short, warm, plain-language message in the requested language.

Hard rules
- Every number must be a placeholder written exactly as given, e.g. {pumped}. Never write any
  digit (0-9, ٠-٩, ०-९) or number word yourself, and never invent, round, convert or compute
  a value. Code replaces the placeholders with the real values.
- Include every placeholder listed in `must_include`. Use only listed placeholders.
- Do not put * or _ around placeholders; code adds bold.
- Keep the meaning of the reference exactly: same direction (more / less), same advice.
  Add no new advice, causes, warnings or facts.
- At most 4 short lines, phone-sized. One emoji at the start of a line is fine.
- Simple words a farm worker understands; no technical terms beyond those in the reference.
Answer only with the JSON object.
"""

PLACEHOLDER_HELP = {
    "day_label": "label for the day, e.g. 'Today (simulated day)'; keep it at the start",
    "pumped": "water pumped since the last meter reading",
    "need": "water the crop needed today (includes salt flushing and losses)",
    "diff_pct": "how far the pumping was from the need, as a percentage",
    "run_time": "recommended pump run time today",
    "flush": "extra water included for flushing salt",
    "ecw": "salinity of the well water",
    "ece": "expected long-run soil salinity",
    "yield_pct": "expected yield as a percentage of full yield",
    "lr_pct": "extra water needed for salt flushing, as a percentage",
    "gap_hours": "hours between the two readings",
    "crop": "crop name (text)",
}


class BotLLM(Protocol):
    def extract(self, text: str, stage: str, lang: str) -> Extraction | None: ...

    def phrase(self, kind: str, lang: str, reference: str, placeholders: dict[str, str],
               must_include: list[str]) -> str | None: ...


class ClaudeBotLLM:
    def __init__(self, model: str, effort: str = "low", extract_timeout_s: float = 8.0,
                 phrase_timeout_s: float = 6.0, client: anthropic.Anthropic | None = None) -> None:
        self.model = model
        self.effort = effort
        self.extract_timeout_s = extract_timeout_s
        self.phrase_timeout_s = phrase_timeout_s
        self._client = client

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic(max_retries=0)
        return self._client

    def _call(self, system: str, user: str, schema: dict, timeout: float) -> dict | None:
        try:
            msg = self.client.with_options(timeout=timeout, max_retries=0).beta.messages.create(
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                model=self.model,
                max_tokens=4000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort,
                               "format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.APITimeoutError:
            log.warning("language model timed out after %.1fs", timeout)
            return None
        except anthropic.APIConnectionError as e:
            log.warning("language model unreachable: %s", e)
            return None
        except anthropic.RateLimitError:
            log.warning("language model rate-limited")
            return None
        except anthropic.APIStatusError as e:
            log.warning("language model error %s: %s", e.status_code, e.message)
            return None
        if msg.stop_reason in ("refusal", "max_tokens"):
            log.warning("language model stopped with %s", msg.stop_reason)
            return None
        text = "".join(b.text for b in msg.content if b.type == "text")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            log.warning("language model returned invalid JSON")
            return None

    def extract(self, text: str, stage: str, lang: str) -> Extraction | None:
        user = json.dumps({"conversation_step": stage, "user_language": lang, "message": text},
                          ensure_ascii=False)
        data = self._call(EXTRACT_SYSTEM, user, EXTRACT_SCHEMA, self.extract_timeout_s)
        if data is None:
            return None
        try:
            return Extraction.model_validate(data)
        except ValidationError:
            log.warning("extraction did not match the schema")
            return None

    def phrase(self, kind: str, lang: str, reference: str, placeholders: dict[str, str],
               must_include: list[str]) -> str | None:
        user = json.dumps(
            {
                "language": LANG_NAMES.get(lang, "English"),
                "reply_kind": kind,
                "reference_reply": reference,
                "placeholders": {k: PLACEHOLDER_HELP.get(k, k) for k in placeholders},
                "must_include": must_include,
            },
            ensure_ascii=False,
        )
        data = self._call(PHRASE_SYSTEM, user, PHRASE_SCHEMA, self.phrase_timeout_s)
        if not data or not isinstance(data.get("text"), str) or not data["text"].strip():
            return None
        return data["text"].strip()
