"""The conversation: one inbound WhatsApp message in, a list of short replies out.

Stages
  lang            waiting for a language choice (after the consent message)
  farm            waiting for DEMO or SETUP
  setup_crop, setup_irrigation, setup_pump, setup_location     the 4 SETUP questions
  meter_first     farm ready, waiting for the first meter photo
  confirm         first meter reading read, waiting for YES (or a new photo)
  ready           a confirmed meter reading exists: photos, SIMULATE and EC give advice

Commands that work in any stage: HELP, STATUS, LANG, RESET, DELETE, DEMO, SETUP, SAMPLE.
`Bot.handle()` never raises: any failure becomes a short apology in the user's language.

Meter state (farm.meter)
  digits        confirmed digit layout {"integer": n, "decimal": m}, set on the first YES
  unit          what the meter counts in ("m3" | "l" | "us_gal"); every value here is in m3
  last_value    last confirmed REAL reading, last_at its time, last_raw its digit string
  sim_value     top of the SIMULATE chain (simulated days stack on top of the real reading);
                a later real photo is always checked against the real reading, never this
  pending       a reading waiting for YES: {"kind": "meter"|"ec", ...}, or waiting for the
                unit to be chosen: {"kind": "meter_unit", ...}
  expect        "ec_photo" after the user types EC on its own
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path

from saqi.bot import advice
from saqi.bot.advice import Composed, meter_fact, reading_fact, smart_decimals
from saqi.bot.grounding import Fact, FactValue, ground_reply
from saqi.bot.i18n import finalize, t
from saqi.bot.llm import BotLLM, Extraction
from saqi.bot.media import AUDIO_PREFIX, IMAGE_TYPES, MediaError
from saqi.bot.store import Farm, Store, phone_hash
from saqi.bot.text import (
    Command,
    clean,
    detect_script_language,
    has_digits,
    names_area_crop,
    number_in_text,
    parse_command,
    parse_crop_answer,
    parse_flow_answer,
    parse_irrigation_answer,
    parse_language_choice,
    parse_location_answer,
    parse_unit_answer,
    says_unknown,
)
from saqi.ec_reader import EcReaderBackend, EcReading
from saqi.et0 import ET0Error, fetch_et0
from saqi.farm_state import FarmMeterState, MeterDigits, digit_counts
from saqi.meter_reader import MeterReaderBackend, MeterReading
from saqi.units import meter_value_to_m3, normalize_meter_unit
from saqi.validation import DIGIT_COUNT_MISMATCH, ValidationResult, validate_reading

log = logging.getLogger("saqi.bot")

GLOBAL_COMMANDS = {"help", "status", "lang", "reset", "delete", "demo", "setup", "sample"}
FARM_READY_STAGES = {"meter_first", "confirm", "ready"}
MIN_FLOW, MAX_FLOW = 0.5, 500.0  # m3/h; outside this a typed pump flow is asked again
MAX_EC_DS_M = 60.0
AREA_FACTORS = {"m2": 1.0, "hectare": 10_000.0, "dunum": 1_000.0}
FLOW_FACTORS = {"m3_per_h": 1.0, "l_per_s": 3.6, "l_per_min": 0.06, "none": 1.0}


@dataclass
class Inbound:
    """One message from Twilio. `phone` is the raw sender, kept in memory only."""

    phone: str
    text: str = ""
    media: list[tuple[str, str]] = field(default_factory=list)  # (url, content type)
    latitude: float | None = None
    longitude: float | None = None
    message_sid: str = ""
    received_at: float = field(default_factory=time.time)

    @property
    def kind(self) -> str:
        if self.media:
            ctype = self.media[0][1]
            if ctype.startswith(AUDIO_PREFIX):
                return "audio"
            return "image" if ctype in IMAGE_TYPES else "media"
        if self.latitude is not None:
            return "location"
        return "text"


@dataclass
class Reply:
    text: str
    media_url: str | None = None
    choices: list[str] | None = None  # quick-reply buttons, where the channel has them


@dataclass
class HandleResult:
    farm_id: int | None  # None if the farm was deleted (nothing more may be stored)
    lang: str
    replies: list[Reply]


ImageOpener = Callable[[str], AbstractContextManager[Path]]


class _Ctx:
    def __init__(self, farm: Farm | None, lang: str) -> None:
        self.farm = farm
        self.lang = lang
        self.replies: list[Reply] = []
        self.deleted = False

    def say(self, text: str, media_url: str | None = None,
            choices: list[str] | None = None) -> None:
        self.replies.append(Reply(text, media_url, choices))


class Bot:
    def __init__(
        self,
        store: Store,
        salt: str,
        meter_backend: MeterReaderBackend,
        ec_backend: EcReaderBackend,
        open_image: ImageOpener,
        llm: BotLLM | None = None,
        llm_replies: bool = True,
        sample_url: str | None = None,
        et0_fetch: Callable = fetch_et0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.store = store
        self.salt = salt
        self.meter_backend = meter_backend
        self.ec_backend = ec_backend
        self.open_image = open_image
        self.llm = llm
        self.llm_replies = llm_replies
        self.sample_url = sample_url
        self.et0_fetch = et0_fetch
        self.clock = clock

    # ------------------------------------------------------------------------------------------
    # entry point
    # ------------------------------------------------------------------------------------------

    def handle(self, inbound: Inbound) -> HandleResult:
        ph = phone_hash(inbound.phone, self.salt)
        farm = self.store.get_farm(ph)
        ctx = _Ctx(farm, farm.lang if farm else "en")
        try:
            self._dispatch(ctx, ph, inbound)
        except Exception as e:  # never stay silent
            log.exception("unhandled error while handling a message")
            if ctx.farm is not None and not ctx.deleted:
                self.store.add_event(ctx.farm.id, "error", {"kind": "unhandled",
                                                            "error": e.__class__.__name__})
            ctx.replies = [Reply(t(ctx.lang, "errors.generic"))]
        if ctx.farm is not None and not ctx.deleted:
            self.store.save_farm(ctx.farm)
        replies = [Reply(finalize(r.text, ctx.lang), r.media_url, r.choices) for r in ctx.replies]
        farm_id = None if ctx.deleted or ctx.farm is None else ctx.farm.id
        return HandleResult(farm_id, ctx.lang, replies)

    # ------------------------------------------------------------------------------------------

    def _event(self, ctx: _Ctx, type_: str, detail: dict | None = None) -> None:
        if ctx.farm is not None and not ctx.deleted:
            self.store.add_event(ctx.farm.id, type_, detail)

    def _log_inbound(self, ctx: _Ctx, inbound: Inbound) -> None:
        assert ctx.farm is not None
        kind = inbound.kind
        text = {"image": "[photo]", "audio": "[voice note]", "location": "[location]",
                "media": "[file]"}.get(kind)
        if kind == "image" and inbound.text:
            text = f"[photo] {inbound.text}"
        self.store.add_message(ctx.farm.id, "in", text if text else inbound.text, kind,
                               timestamp=inbound.received_at)

    def _dispatch(self, ctx: _Ctx, ph: str, inbound: Inbound) -> None:
        text = clean(inbound.text)
        cmd = parse_command(text) if text else None

        if ctx.farm is None:
            self._first_contact(ctx, ph, inbound, text, cmd)
            return
        self._log_inbound(ctx, inbound)
        farm = ctx.farm

        if cmd is not None and cmd.name in GLOBAL_COMMANDS and inbound.kind != "image":
            self._global(ctx, cmd)
            return
        if inbound.kind == "audio":
            self._event(ctx, "voice_note")
            ctx.say(t(ctx.lang, "voice"))
            return
        if inbound.kind == "media":
            ctx.say(t(ctx.lang, "unsupported_media"))
            return
        if inbound.kind == "location" and farm.stage != "setup_location":
            ctx.say(t(ctx.lang, "location_ignored"))
            return
        if inbound.kind != "image" and not (cmd and cmd.name == "ec"):
            farm.meter.pop("expect", None)

        handler = getattr(self, f"_stage_{farm.stage}", None)
        if handler is None:  # unknown stage (old data): start over safely
            farm.stage = "farm"
            ctx.say(t(ctx.lang, "farm_menu"))
            return
        handler(ctx, inbound, text, cmd)

    # ------------------------------------------------------------------------------------------
    # first contact, global commands
    # ------------------------------------------------------------------------------------------

    def _first_contact(self, ctx: _Ctx, ph: str, inbound: Inbound, text: str,
                       cmd: Command | None) -> None:
        lang = detect_script_language(text) if text else None
        if cmd is not None and cmd.name == "delete":
            ctx.lang = lang or "en"
            ctx.say(t(ctx.lang, "nothing_to_delete"))
            return
        farm = self.store.create_farm(ph, lang, "farm" if lang else "lang")
        ctx.farm, ctx.lang = farm, lang or "en"
        self._log_inbound(ctx, inbound)
        self._event(ctx, "consent_shown", {"lang": ctx.lang, "auto_detected": bool(lang)})
        ctx.say(t(ctx.lang, "welcome"))
        ctx.say(t(ctx.lang, "farm_menu") if lang else t("en", "lang_menu"))

    def _global(self, ctx: _Ctx, cmd: Command) -> None:
        farm = ctx.farm
        assert farm is not None
        name = cmd.name
        self._event(ctx, "command", {"name": name})
        if name == "delete":
            self.store.delete_farm(farm.id)
            self.store.add_event(None, "farm_deleted", {})
            ctx.deleted = True
            ctx.say(t(ctx.lang, "deleted"))
        elif name == "help":
            ctx.say(t(ctx.lang, "help"))
        elif name == "status":
            ctx.say(self._grounded(ctx, advice.compose_status(farm.profile, farm.meter, ctx.lang)))
        elif name == "lang":
            if farm.stage != "lang":
                farm.profile["_prev_stage"] = farm.stage
            farm.stage = "lang"
            ctx.say(t(ctx.lang, "lang_menu"))
        elif name == "reset":
            self._clear_farm(farm)
            farm.stage = "farm"
            ctx.say(t(ctx.lang, "reset_done"))
        elif name == "demo":
            self._clear_farm(farm)
            farm.profile = dict(advice.DEMO_PROFILE)
            farm.stage = "meter_first"
            self._event(ctx, "demo_loaded")
            p = farm.profile
            ctx.say(self._grounded(ctx, Composed("demo", ["demo_loaded"], {
                "location": advice.describe_location(p, ctx.lang),
                "palms": Fact(p["palms"], 0),
                "spacing": Fact(p["spacing_m"], 0, "m", bold=False),
                "ecw": Fact(p["ecw"], smart_decimals(p["ecw"]), "dsm"),
                "pump": Fact(p["pump_flow"], smart_decimals(p["pump_flow"]), "m3h"),
            })))
        elif name == "setup":
            self._clear_farm(farm)
            farm.stage = "setup_crop"
            self._event(ctx, "setup_started")
            ctx.say(t(ctx.lang, "setup.q_crop"))
        elif name == "sample":
            if self.sample_url:
                self._event(ctx, "sample_sent")
                ctx.say(t(ctx.lang, "sample.caption"), media_url=self.sample_url)
            else:
                ctx.say(t(ctx.lang, "sample.unavailable"))

    def _clear_farm(self, farm: Farm) -> None:
        farm.profile = {}
        farm.meter = {}
        self.store.clear_readings(farm.id)

    # ------------------------------------------------------------------------------------------
    # language and farm menu
    # ------------------------------------------------------------------------------------------

    def _stage_lang(self, ctx: _Ctx, inbound: Inbound, text: str, cmd: Command | None) -> None:
        farm = ctx.farm
        assert farm is not None
        lang = parse_language_choice(text) if text else None
        lang = lang or (detect_script_language(text) if text else None)
        if lang is None and text and re.search(r"[A-Za-z]", text):
            ex = self._extract(ctx, text)
            lang = ex.language if ex and ex.language != "none" else "en"
        if lang is None:
            ctx.say(t("en", "lang_menu"))
            return
        farm.language = ctx.lang = lang
        self._event(ctx, "language_set", {"lang": lang})
        ctx.say(t(lang, "lang_set"))
        prev = farm.profile.pop("_prev_stage", None)
        if prev and prev not in ("lang", "farm"):
            farm.stage = prev
            if prev == "confirm" and farm.meter.get("pending"):
                self._say_pending(ctx, farm.meter["pending"])
            return
        farm.stage = "farm"
        ctx.say(t(lang, "farm_menu"))

    def _stage_farm(self, ctx: _Ctx, inbound: Inbound, text: str, cmd: Command | None) -> None:
        if inbound.kind == "image" or (cmd is not None and cmd.name in ("ec", "simulate")):
            ctx.say(t(ctx.lang, "meter.setup_first"))
            return
        ex = self._extract(ctx, text) if text else None
        if ex and ex.intent in ("demo", "setup"):
            self._global(ctx, Command(ex.intent))
            return
        ctx.say(t(ctx.lang, "farm_menu"))

    # ------------------------------------------------------------------------------------------
    # SETUP: 4 questions
    # ------------------------------------------------------------------------------------------

    def _stage_setup_crop(self, ctx: _Ctx, inbound: Inbound, text: str,
                          cmd: Command | None) -> None:
        farm = ctx.farm
        assert farm is not None
        ans = parse_crop_answer(text) if text else None
        crop, palms, area = (ans.crop, ans.palms, ans.area_m2) if ans else (None, None, None)
        if ans is None and text:
            ex = self._extract(ctx, text)
            if ex and ex.crop != "none" and ex.number is not None and ex.number > 0:
                crop = ex.crop
                if ex.unit in AREA_FACTORS:
                    area = ex.number * AREA_FACTORS[ex.unit]
                elif crop == "date_palm" and ex.number == int(ex.number):
                    palms = int(ex.number)
        if crop is None or (palms is None and area is None):
            key = "setup.retry_area" if names_area_crop(text) else "setup.retry_crop"
            ctx.say(t(ctx.lang, key))
            return
        d_spacing = 8.0
        farm.profile.update({"crop": crop, "palms": palms, "area_m2": area,
                             "spacing_m": d_spacing if palms else None})
        farm.stage = "setup_irrigation"
        facts: dict[str, FactValue] = {"crop_plural": t(ctx.lang, f"crop_plural.{crop}")}
        if palms:
            facts |= {"palms": Fact(palms, 0), "spacing": Fact(d_spacing, 0, "m", bold=False)}
            key = "setup.got_palms"
        else:
            facts["area"] = Fact(area, 0, "m2")
            key = "setup.got_area"
        ctx.say(self._grounded(ctx, Composed("setup", [key], facts)) + "\n"
                + t(ctx.lang, "setup.q_irrigation"))

    def _stage_setup_irrigation(self, ctx: _Ctx, inbound: Inbound, text: str,
                                cmd: Command | None) -> None:
        farm = ctx.farm
        assert farm is not None
        irrigation = parse_irrigation_answer(text) if text else None
        if irrigation is None and text:
            ex = self._extract(ctx, text)
            irrigation = ex.irrigation if ex and ex.irrigation != "none" else None
        if irrigation is None:
            ctx.say(t(ctx.lang, "setup.retry_irrigation"))
            return
        farm.profile["irrigation"] = irrigation
        farm.stage = "setup_pump"
        got = t(ctx.lang, "setup.got_irrigation").replace(
            "{irrigation}", t(ctx.lang, f"irrigation.{irrigation}"))
        ctx.say(got + "\n" + t(ctx.lang, "setup.q_pump"))

    def _stage_setup_pump(self, ctx: _Ctx, inbound: Inbound, text: str,
                          cmd: Command | None) -> None:
        farm = ctx.farm
        assert farm is not None
        if says_unknown(text):  # go on without it: no pump time or capacity check until set
            farm.profile["pump_flow"] = None
            farm.stage = "setup_location"
            self._event(ctx, "pump_skipped")
            ctx.say(t(ctx.lang, "setup.pump_skipped") + "\n" + t(ctx.lang, "setup.q_location"))
            return
        flow = self._parse_flow(ctx, text)
        if flow is None:
            ctx.say(t(ctx.lang, "setup.retry_pump"))
            return
        if not MIN_FLOW <= flow <= MAX_FLOW:
            ctx.say(t(ctx.lang, "setup.pump_unusual"))
            return
        farm.profile["pump_flow"] = flow
        farm.stage = "setup_location"
        ctx.say(self._grounded(ctx, Composed("setup", ["setup.got_pump"], {
            "pump": Fact(flow, smart_decimals(flow, 1), "m3h")})) + "\n"
            + t(ctx.lang, "setup.q_location"))

    def _parse_flow(self, ctx: _Ctx, text: str) -> float | None:
        if not text:
            return None
        parsed = parse_flow_answer(text)
        if parsed is not None:
            return round(parsed[0], 3)
        ex = self._extract(ctx, text)
        if ex and ex.intent in ("pump_flow", "other", "question") and ex.number is not None:
            return round(ex.number * FLOW_FACTORS.get(ex.unit, 1.0), 3)
        return None

    def _stage_setup_location(self, ctx: _Ctx, inbound: Inbound, text: str,
                              cmd: Command | None) -> None:
        farm = ctx.farm
        assert farm is not None
        if inbound.latitude is not None and inbound.longitude is not None:
            if not (-90 <= inbound.latitude <= 90 and -180 <= inbound.longitude <= 180):
                ctx.say(t(ctx.lang, "setup.retry_location"))
                return
            # rounded to ~1 km: enough for weather, not enough to pinpoint a farm
            key, lat, lon = "pin", round(inbound.latitude, 2), round(inbound.longitude, 2)
        else:
            key = parse_location_answer(text) if text else None
            if key is None and text:
                ex = self._extract(ctx, text)
                key = ex.location if ex and ex.location != "none" else None
            if key is None:
                ctx.say(t(ctx.lang, "setup.retry_location"))
                return
            lat, lon = advice.LOCATIONS[key]
        farm.profile.update({"location": key, "lat": lat, "lon": lon, "demo": False})
        farm.profile.setdefault("ecw", None)
        farm.stage = "meter_first"
        self._event(ctx, "setup_done", {"location": key})
        ctx.say(t(ctx.lang, "setup.done").replace(
            "{location}", advice.describe_location(farm.profile, ctx.lang)))

    # ------------------------------------------------------------------------------------------
    # meter stages
    # ------------------------------------------------------------------------------------------

    def _stage_meter_first(self, ctx: _Ctx, inbound: Inbound, text: str,
                           cmd: Command | None) -> None:
        self._farm_stage(ctx, inbound, text, cmd)

    def _stage_confirm(self, ctx: _Ctx, inbound: Inbound, text: str,
                       cmd: Command | None) -> None:
        self._farm_stage(ctx, inbound, text, cmd)

    def _stage_ready(self, ctx: _Ctx, inbound: Inbound, text: str, cmd: Command | None) -> None:
        self._farm_stage(ctx, inbound, text, cmd)

    def _farm_stage(self, ctx: _Ctx, inbound: Inbound, text: str, cmd: Command | None) -> None:
        farm = ctx.farm
        assert farm is not None
        if inbound.kind == "image":
            wants_ec = farm.meter.get("expect") == "ec_photo" or (cmd and cmd.name == "ec")
            url = inbound.media[0][0]
            if wants_ec:
                self._ec_photo(ctx, url)
            else:
                self._meter_photo(ctx, url)
            return
        pending = farm.meter.get("pending")
        if pending and pending["kind"] == "meter_unit":
            unit = parse_unit_answer(text) if text else None
            if unit:
                self._unit_chosen(ctx, pending, unit)
                return
            if cmd is None or cmd.name == "yes":
                self._say_pending(ctx, pending)
                return
        if cmd is None and text:
            cmd = self._command_from_llm(ctx, text)
        if cmd is None:
            if farm.stage == "confirm" and farm.meter.get("pending"):
                self._say_pending(ctx, farm.meter["pending"])
            elif farm.stage == "meter_first":
                ctx.say(t(ctx.lang, "meter.ask_photo"))
            else:
                ctx.say(t(ctx.lang, "unknown"))
            return
        if cmd.name == "yes":
            self._yes(ctx)
        elif cmd.name == "no":
            if farm.meter.pop("pending", None) is not None:
                self._event(ctx, "reading_rejected_by_user")
                ctx.say(t(ctx.lang, "meter.send_new"))
            else:
                ctx.say(t(ctx.lang, "meter.nothing_to_confirm"))
        elif cmd.name == "simulate":
            self._simulate(ctx, cmd)
        elif cmd.name == "ec":
            self._ec_typed(ctx, cmd)
        elif cmd.name == "pump_flow" and cmd.number is not None:
            if MIN_FLOW <= cmd.number <= MAX_FLOW:
                farm.profile["pump_flow"] = cmd.number
                ctx.say(self._grounded(ctx, Composed("setup", ["setup.got_pump"], {
                    "pump": Fact(cmd.number, smart_decimals(cmd.number, 1), "m3h")})))
            else:
                ctx.say(t(ctx.lang, "setup.pump_unusual"))
        elif cmd.name == "delete_hint":
            ctx.say(t(ctx.lang, "delete_hint"))
        elif cmd.name in GLOBAL_COMMANDS:
            self._global(ctx, cmd)
        else:
            ctx.say(t(ctx.lang, "unknown"))

    def _command_from_llm(self, ctx: _Ctx, text: str) -> Command | None:
        ex = self._extract(ctx, text)
        if ex is None:
            return None
        if ex.intent == "delete":  # never erase data on a guess: ask for the exact command
            return Command("delete_hint")
        if ex.intent in ("yes", "no", "help", "status", "lang", "reset", "demo", "setup"):
            return Command(ex.intent)
        if ex.intent in ("question", "greeting"):  # open questions are out of scope: show HELP
            return Command("help")
        if ex.intent == "simulate":
            return Command("simulate", ex.number, has_arg=ex.number is not None)
        if ex.intent == "ec":
            unit = {"us_cm": "us_cm", "ms_cm": "ms_cm", "ds_m": "ds_m"}.get(ex.unit)
            return Command("ec", ex.number, unit, has_arg=ex.number is not None)
        if ex.intent == "pump_flow" and ex.number is not None:
            return Command("pump_flow", round(ex.number * FLOW_FACTORS.get(ex.unit, 1.0), 3))
        return None

    def _yes(self, ctx: _Ctx) -> None:
        farm = ctx.farm
        assert farm is not None
        pending = farm.meter.get("pending")
        if not pending:
            ctx.say(t(ctx.lang, "meter.nothing_to_confirm"))
            return
        if pending["kind"] == "ec":
            farm.meter.pop("pending")
            self.store.confirm_reading(pending["reading_id"])
            self._event(ctx, "reading_confirmed", {"type": "ec", "value": pending["value"]})
            self._apply_ec(ctx, pending["value"], source="photo")
            return
        # first meter reading
        state = FarmMeterState(farm_id=str(farm.id)).confirm(pending["raw"], pending["value"])
        assert state.confirmed_digits is not None
        farm.meter.pop("pending")
        farm.meter.update({
            "digits": state.confirmed_digits.model_dump(),
            "last_value": pending["value"],
            "last_raw": pending["raw"],
            "unit": pending.get("unit", "m3"),
            "last_at": self.clock(),
            "sim_value": None,
        })
        self.store.confirm_reading(pending["reading_id"])
        farm.stage = "ready"
        self._event(ctx, "reading_confirmed", {"type": "meter", "value": pending["value"]})
        ctx.say(self._grounded(ctx, Composed("confirmed", ["meter.confirmed"], {
            "reading": meter_fact(pending["value"], pending["raw"], pending.get("unit", "m3")),
            "sim_example": Fact(advice.SIM_EXAMPLE_M3, 0, bold=False),
        })))

    def _confirm_text(self, ctx: _Ctx, pending: dict) -> str:
        if pending["kind"] == "ec":
            v = pending["value"]
            return self._grounded(ctx, Composed("ec_confirm", ["ec.confirm"], {
                "ecw": Fact(v, smart_decimals(v), "dsm")}))
        unit = pending.get("unit", "m3")
        facts: dict[str, FactValue] = {
            "reading": meter_fact(pending["value"], pending["raw"], unit)}
        if unit == "m3":
            return self._grounded(ctx, Composed("confirm", ["meter.confirm"], facts))
        facts["original"] = Fact(pending["original"],
                                 reading_fact(pending["original"], pending["raw"]).decimals,
                                 "gal" if unit == "us_gal" else "l")
        return self._grounded(ctx, Composed("confirm", ["meter.confirm_converted"], facts))

    def _say_pending(self, ctx: _Ctx, pending: dict) -> None:
        """Ask again about whatever is waiting for an answer."""
        if pending["kind"] != "meter_unit":
            ctx.say(self._confirm_text(ctx, pending))
            return
        shown = reading_fact(pending["original"], pending["raw"])
        seen = self._grounded(ctx, Composed("unit", ["meter.read_digits"], {
            "original": Fact(shown.value, shown.decimals)}))
        ctx.say(seen + "\n" + t(ctx.lang, "meter.ask_unit"),
                choices=[t(ctx.lang, f"unit_choice.{u}") for u in ("m3", "l", "us_gal")])

    def _unit_chosen(self, ctx: _Ctx, pending: dict, unit: str) -> None:
        self._event(ctx, "unit_chosen", {"unit": unit})
        reading = MeterReading(value=pending["original"], raw_digits=pending["raw"],
                               confidence=pending["confidence"], issues=[], needs_retake=False)
        self._hold_first_reading(ctx, reading, unit)

    def _hold_first_reading(self, ctx: _Ctx, reading: MeterReading, unit: str) -> None:
        """A farm's first reading: convert to m3 and wait for YES."""
        farm = ctx.farm
        assert farm is not None and reading.value is not None
        value = meter_value_to_m3(reading.value, unit)
        rid = self.store.add_reading(farm.id, "meter", value, reading.raw_digits,
                                     reading.confidence, original_value=reading.value, unit=unit)
        farm.meter["pending"] = {"kind": "meter", "value": value, "raw": reading.raw_digits,
                                 "original": reading.value, "unit": unit, "reading_id": rid}
        farm.stage = "confirm"
        self._event(ctx, "reading_pending", {"value": value, "original": reading.value,
                                             "unit": unit, "raw": reading.raw_digits})
        self._say_pending(ctx, farm.meter["pending"])

    # ------------------------------------------------------------------------------------------
    # photos
    # ------------------------------------------------------------------------------------------

    def _read_photo(self, ctx: _Ctx, url: str, kind: str, read: Callable[[Path], object]
                    ) -> object | None:
        """Download, strip, read, delete. Returns the reader's result or None (apology sent)."""
        self._event(ctx, "photo_received", {"type": kind})
        started = self.clock()
        try:
            with self.open_image(url) as path:
                result = read(path)
        except MediaError as e:
            log.warning("media error: %s", e)
            self._event(ctx, "error", {"kind": "media", "error": str(e)})
            ctx.say(t(ctx.lang, "errors.media"))
            return None
        except Exception as e:  # vision API down, timeout, invalid key...
            log.exception("photo reader failed")
            self._event(ctx, "error", {"kind": "vision", "error": e.__class__.__name__})
            ctx.say(t(ctx.lang, "errors.vision"))
            return None
        self._event(ctx, "photo_read", {"type": kind, "seconds": round(self.clock() - started, 2)})
        return result

    def _meter_photo(self, ctx: _Ctx, url: str) -> None:
        farm = ctx.farm
        assert farm is not None
        if farm.stage not in FARM_READY_STAGES:
            ctx.say(t(ctx.lang, "meter.setup_first"))
            return
        reading = self._read_photo(ctx, url, "meter",
                                   lambda p: self.meter_backend.read(p).reading)
        if reading is None:
            return
        assert isinstance(reading, MeterReading)
        detail = {"value": reading.value, "raw": reading.raw_digits,
                  "confidence": reading.confidence, "issues": list(reading.issues)}
        pump = farm.profile.get("pump_flow")

        known = farm.meter.get("unit", "m3") if farm.meter.get("digits") else None
        seen = normalize_meter_unit(reading.unit)

        if known is None:  # first reading of this farm: confirm before use
            result = validate_reading(reading, state=FarmMeterState(
                farm_id=str(farm.id), pump_flow_m3_per_h=pump))
            if not result.needs_confirmation:
                self._retake(ctx, result, detail)
                return
            assert reading.value is not None
            if farm.meter.get("pending", {}).get("kind") == "meter":
                self._event(ctx, "reading_corrected", {"replaced": farm.meter["pending"]["value"]})
            if seen is None:  # never assume m3: ask
                farm.meter["pending"] = {"kind": "meter_unit", "original": reading.value,
                                         "raw": reading.raw_digits,
                                         "confidence": reading.confidence}
                farm.stage = "confirm"
                self._event(ctx, "unit_asked", {"label": reading.unit})
                self._say_pending(ctx, farm.meter["pending"])
                return
            self._hold_first_reading(ctx, reading, seen)
            return

        if reading.value is not None and seen is not None and seen != known:
            self._event(ctx, "retake_requested",
                        detail | {"unit": reading.unit, "codes": ["unit_changed"]})
            ctx.say(t(ctx.lang, "retake.unit_changed"))
            return
        original = reading.value
        if original is not None:  # the rules and the engine work in m3
            reading = reading.model_copy(update={"value": meter_value_to_m3(original, known)})

        prev = farm.meter["last_value"]
        hours = max((self.clock() - farm.meter["last_at"]) / 3600.0, 1 / 60)
        state = FarmMeterState(
            farm_id=str(farm.id), confirmed_digits=MeterDigits(**farm.meter["digits"]),
            last_confirmed_value=prev, pump_flow_m3_per_h=pump)
        result = validate_reading(reading, previous_value=prev, pump_flow_m3_per_h=pump,
                                  hours_since_previous=hours, state=state)
        if not result.passed or result.pumped_m3 is None:
            self._retake(ctx, result, detail | {"previous": prev, "hours": hours})
            return
        report = self._engine(ctx, pumped=result.pumped_m3)
        if report is None:
            return
        assert reading.value is not None
        self.store.add_reading(farm.id, "meter", reading.value, reading.raw_digits,
                               reading.confidence, confirmed=True, original_value=original,
                               unit=known)
        farm.meter.update({"last_value": reading.value, "last_raw": reading.raw_digits,
                           "last_at": self.clock(), "sim_value": None})
        composed = advice.compose_daily(farm.profile, report, ctx.lang, simulated=False,
                                        gap_hours=hours)
        self._event(ctx, "reading_accepted", detail | {"pumped_m3": result.pumped_m3,
                                                       "hours": round(hours, 2)})
        self._event(ctx, "analysis", composed.engine)
        ctx.say(self._grounded(ctx, composed, use_llm=True))

    def _retake(self, ctx: _Ctx, result: ValidationResult, detail: dict) -> None:
        farm = ctx.farm
        assert farm is not None
        codes, issues = result.reason_codes, set(result.reading.issues)
        self._event(ctx, "retake_requested", detail | {"codes": codes})
        r = result.reading
        if DIGIT_COUNT_MISMATCH in codes:
            want = MeterDigits(**farm.meter["digits"])
            got = digit_counts(r.raw_digits)
            if got is not None:
                ctx.say(self._grounded(ctx, Composed("retake", ["retake.digit_count"], {
                    "expected_digits": Fact(want.integer + want.decimal, 0, "digits"),
                    "got_digits": Fact(got.integer + got.decimal, 0, "digits"),
                })))
                return
        if "below_previous" in codes and r.value is not None:
            ctx.say(self._grounded(ctx, Composed("retake", ["retake.below_previous"], {
                "reading": meter_fact(r.value, r.raw_digits, farm.meter.get("unit", "m3")),
                "previous": meter_fact(detail["previous"], farm.meter.get("last_raw"),
                                       farm.meter.get("unit", "m3")),
            })))
            return
        if "above_pump_capacity" in codes and r.value is not None:
            pump, hours = farm.profile["pump_flow"], detail["hours"]
            increase = r.value - detail["previous"]
            ctx.say(self._grounded(ctx, Composed("retake", ["retake.above_capacity"], {
                "increase": Fact(increase, smart_decimals(increase, 1), "m3"),
                "max_possible": Fact(pump * hours, 1, "m3"),
                "hours": Fact(hours, 0 if hours >= 2 else 1, "h"),
            })))
            return
        for issue, key in (("not_a_meter", "not_meter"), ("glare", "glare"), ("blur", "blur"),
                           ("partial", "partial"), ("occluded", "partial"), ("dark", "dark"),
                           ("dirt", "dirt"), ("tilt", "tilt")):
            if issue in issues:
                ctx.say(t(ctx.lang, f"retake.{key}"))
                return
        ctx.say(t(ctx.lang, "retake.generic"))

    # ------------------------------------------------------------------------------------------
    # SIMULATE
    # ------------------------------------------------------------------------------------------

    def _simulate(self, ctx: _Ctx, cmd: Command) -> None:
        farm = ctx.farm
        assert farm is not None
        if not farm.meter.get("digits"):
            ctx.say(t(ctx.lang, "meter.need_baseline"))
            return
        if cmd.number is None:
            ctx.say(t(ctx.lang, "simulate.usage"))
            return
        sim = simulate_reading(farm.meter, farm.profile.get("pump_flow"), cmd.number)
        if sim.error == "too_much":
            pump = farm.profile["pump_flow"]
            ctx.say(self._grounded(ctx, Composed("simulate", ["simulate.too_much"], {
                "max_possible": Fact(pump * 24, smart_decimals(pump * 24, 1), "m3")})))
            return
        if sim.error:
            ctx.say(t(ctx.lang, "simulate.rollover" if sim.error == "rollover"
                      else "simulate.usage"))
            return
        report = self._engine(ctx, pumped=cmd.number)
        if report is None:
            return
        self.store.add_reading(farm.id, "meter", sim.value, sim.raw, 1.0, confirmed=True,
                               simulated=True)
        farm.meter["sim_value"] = sim.value
        composed = advice.compose_daily(farm.profile, report, ctx.lang, simulated=True)
        self._event(ctx, "simulated_day", {"m3": cmd.number, "value": sim.value})
        self._event(ctx, "analysis", composed.engine)
        ctx.say(self._grounded(ctx, composed, use_llm=True))

    # ------------------------------------------------------------------------------------------
    # EC (salinity)
    # ------------------------------------------------------------------------------------------

    def _ec_typed(self, ctx: _Ctx, cmd: Command) -> None:
        farm = ctx.farm
        assert farm is not None
        if farm.stage not in FARM_READY_STAGES:
            ctx.say(t(ctx.lang, "meter.setup_first"))
            return
        if cmd.number is None:
            if cmd.has_arg:
                ctx.say(t(ctx.lang, "ec.usage"))
            else:
                farm.meter["expect"] = "ec_photo"
                ctx.say(t(ctx.lang, "ec.ask_photo"))
            return
        typed, value, converted = cmd.number, cmd.number, False
        if cmd.unit == "us_cm" or (cmd.unit is None and typed > MAX_EC_DS_M):
            value, converted = typed / 1000.0, True
        if not 0 < value <= MAX_EC_DS_M:
            ctx.say(t(ctx.lang, "ec.out_of_range"))
            return
        prefix = ""
        if converted:
            prefix = self._grounded(ctx, Composed("ec_converted", ["ec.converted"], {
                "typed": Fact(typed, smart_decimals(typed), "us_cm", bold=False),
                "ecw": Fact(value, smart_decimals(value, 3), "dsm"),
            })) + "\n"
        self.store.add_reading(farm.id, "ec", value, str(typed), 1.0, confirmed=True)
        self._apply_ec(ctx, value, source="typed", prefix=prefix)

    def _apply_ec(self, ctx: _Ctx, value: float, source: str, prefix: str = "") -> None:
        farm = ctx.farm
        assert farm is not None
        farm.profile["ecw"] = value
        report = None
        try:
            et0, src = advice.get_et0(farm.profile["lat"], farm.profile["lon"], self.et0_fetch)
            report = advice.run_engine(farm.profile, et0, src, ecw=value)
        except ET0Error as e:  # the salinity advice still works without today's weather
            self._event(ctx, "error", {"kind": "weather", "error": str(e)[:200]})
        composed = advice.compose_ec(farm.profile, value, report, ctx.lang)
        self._event(ctx, "ec_set", {"value": value, "source": source})
        self._event(ctx, "analysis", composed.engine | {"kind": "ec"})
        ctx.say(prefix + self._grounded(ctx, composed, use_llm=True))

    def _ec_photo(self, ctx: _Ctx, url: str) -> None:
        farm = ctx.farm
        assert farm is not None
        reading = self._read_photo(ctx, url, "ec", self.ec_backend.read)
        if reading is None:
            return
        assert isinstance(reading, EcReading)
        detail = reading.model_dump()
        if reading.needs_retake or reading.value_ds_m is None:
            self._event(ctx, "retake_requested", detail | {"codes": [reading.reason_code]})
            key = {"not_ec_meter": "ec.not_ec", "ppm": "ec.ppm"}.get(reading.reason_code or "",
                                                                     "ec.retake")
            ctx.say(t(ctx.lang, key))
            return
        if farm.meter.get("pending", {}).get("kind") == "ec":
            self._event(ctx, "reading_corrected", {"type": "ec"})
        rid = self.store.add_reading(farm.id, "ec", reading.value_ds_m, reading.display,
                                     reading.confidence)
        farm.meter.pop("expect", None)
        farm.meter["pending"] = {"kind": "ec", "value": reading.value_ds_m, "reading_id": rid}
        self._event(ctx, "reading_pending", detail)
        ctx.say(self._confirm_text(ctx, farm.meter["pending"]))

    # ------------------------------------------------------------------------------------------
    # shared helpers
    # ------------------------------------------------------------------------------------------

    def _engine(self, ctx: _Ctx, pumped: float):
        """Engine run with today's ET0. On failure: apology, nothing saved, returns None."""
        farm = ctx.farm
        assert farm is not None
        try:
            et0, src = advice.get_et0(farm.profile["lat"], farm.profile["lon"], self.et0_fetch)
        except ET0Error as e:
            log.warning("ET0 unavailable: %s", e)
            self._event(ctx, "error", {"kind": "weather", "error": str(e)[:200]})
            ctx.say(t(ctx.lang, "errors.weather"))
            return None
        return advice.run_engine(farm.profile, et0, src, pumped_m3=pumped)

    def _extract(self, ctx: _Ctx, text: str) -> Extraction | None:
        if self.llm is None or not text:
            return None
        stage = ctx.farm.stage if ctx.farm else "new"
        try:
            ex = self.llm.extract(text, stage, ctx.lang)
        except Exception:
            log.exception("intent extraction failed")
            ex = None
        if ex is None:
            self._event(ctx, "llm_extract", {"ok": False})
            return None
        if ex.number is not None and has_digits(text) and not number_in_text(ex.number, text):
            # input grounding: the model may only pass on a number the user typed
            self._event(ctx, "extract_number_rejected", {"number": ex.number})
            ex = ex.model_copy(update={"number": None})
        self._event(ctx, "llm_extract", {"ok": True, "intent": ex.intent})
        return ex

    def _grounded(self, ctx: _Ctx, composed: Composed, use_llm: bool = False) -> str:
        candidate = None
        if use_llm and self.llm is not None and self.llm_replies:
            started = self.clock()
            try:
                candidate = self.llm.phrase(composed.kind, ctx.lang, composed.template(ctx.lang),
                                            {k: "" for k in composed.facts},
                                            sorted(composed.required))
            except Exception:
                log.exception("reply phrasing failed")
                candidate = None
            self._event(ctx, "llm_phrase", {"ok": candidate is not None,
                                            "seconds": round(self.clock() - started, 2)})
        result = ground_reply(
            candidate, composed.template(ctx.lang), composed.facts, ctx.lang, composed.required,
            on_failure=lambda d: self._event(ctx, "guard_failure", d), kind=composed.kind)
        if use_llm:
            self._event(ctx, "reply_built", {"kind": composed.kind, "source": result.source})
        return result.text


@dataclass
class SimResult:
    value: float = 0.0
    raw: str = ""
    error: str | None = None  # "too_much" | "rollover" | "invalid"


def simulate_reading(meter: dict, pump_flow: float | None, m3: float) -> SimResult:
    """SIMULATE <m3>: a simulated day of pumping on top of the confirmed (or last simulated)
    reading, checked with the same `validate_reading` rules as a photo (24 h of pumping)."""
    if m3 < 0:
        return SimResult(error="invalid")
    digits = MeterDigits(**meter["digits"])
    base = meter["sim_value"] if meter.get("sim_value") is not None else meter["last_value"]
    value = base + m3
    width = digits.integer + (digits.decimal + 1 if digits.decimal else 0)
    raw = f"{value:0{width}.{digits.decimal}f}"
    reading = MeterReading(value=value, raw_digits=raw, confidence=1.0, issues=[],
                           needs_retake=False)
    state = FarmMeterState(farm_id="sim", confirmed_digits=digits, last_confirmed_value=base,
                           pump_flow_m3_per_h=pump_flow)
    result = validate_reading(reading, previous_value=base, pump_flow_m3_per_h=pump_flow,
                              hours_since_previous=24.0, min_confidence=0.0, state=state)
    if result.passed:
        return SimResult(value=value, raw=raw)
    if "above_pump_capacity" in result.reason_codes:
        return SimResult(error="too_much")
    if DIGIT_COUNT_MISMATCH in result.reason_codes:
        return SimResult(error="rollover")
    return SimResult(error="invalid")

