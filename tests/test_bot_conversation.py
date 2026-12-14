"""The conversation state machine, SIMULATE, salinity, bad photos and error paths."""

from __future__ import annotations

import anthropic
import httpx
import pytest
from conftest import Harness, extraction, meter_reading

from saqi.bot.conversation import simulate_reading
from saqi.bot.media import MediaError
from saqi.ec_reader import EcReading

# -- first contact and language ---------------------------------------------------------------


def test_first_contact_consent_then_language(h: Harness) -> None:
    r = h.send("hi")
    assert len(r) == 2
    assert "student prototype for Tatweer Hackathon" in r[0]
    assert "Reply DELETE anytime to erase your data" in r[0]
    assert "العربية" in r[1] and "हिन्दी" in r[1]
    assert h.farm().stage == "lang"
    assert len(h.events("consent_shown")) == 1
    r = h.send("2")
    assert h.farm().language == "ar" and h.farm().stage == "farm"
    assert "العربية" in r[0]


def test_arabic_detected_automatically(h: Harness) -> None:
    r = h.send("السلام عليكم")
    farm = h.farm()
    assert farm.language == "ar" and farm.stage == "farm"
    assert "هاكاثون تطوير" in r[0] and "DEMO" in r[1]
    assert all(line.startswith("‏") for line in r[0].splitlines())


def test_hindi_detected_automatically(h: Harness) -> None:
    r = h.send("नमस्ते")
    assert h.farm().language == "hi" and "हैकाथॉन" in r[0]


def test_latin_text_in_language_step_means_english(h: Harness) -> None:
    h.send("hello")
    h.send("ok thanks")
    assert h.farm().language == "en" and h.farm().stage == "farm"


def test_lang_command_returns_to_previous_stage(ready_demo: Harness) -> None:
    h = ready_demo
    h.send("LANG")
    assert h.farm().stage == "lang"
    h.send("3")
    assert h.farm().stage == "ready" and h.farm().language == "hi"


# -- DEMO, first reading, confirmation ----------------------------------------------------------


def test_demo_flow_first_reading_needs_yes(h: Harness) -> None:
    h.send("hello")
    h.send("1")
    r = h.send("DEMO")
    assert "This is a simulated farm using real Liwa weather." in r[0]
    assert "*200*" in r[0] and "*6 dS/m*" in r[0] and "*15 m³/h*" in r[0]
    h.meter.queue.append(meter_reading("48312"))
    r = h.send(image=True)
    assert r == ["I read *48,312 m³*. Correct? Reply YES or send a new photo."]
    assert h.farm().stage == "confirm"
    r = h.send("YES")
    assert "Saved *48,312 m³*" in r[0] and "SIMULATE 41" in r[0]
    assert h.farm().meter["digits"] == {"integer": 5, "decimal": 0}


def test_new_photo_replaces_pending_reading(h: Harness) -> None:
    h.send("hello")
    h.send("1")
    h.send("DEMO")
    h.meter.queue += [meter_reading("48312"), meter_reading("48313")]
    h.send(image=True)
    r = h.send(image=True)
    assert "*48,313 m³*" in r[0]
    assert len(h.events("reading_corrected")) == 1
    h.send("no")
    assert h.farm().meter.get("pending") is None


def test_photo_before_setup_is_refused(h: Harness) -> None:
    h.send("hello")
    h.send("1")
    r = h.send(image=True)
    assert "DEMO or SETUP" in r[0]
    assert h.meter.paths == []


# -- SIMULATE ------------------------------------------------------------------------------------


def test_simulate_gives_labelled_advice(ready_demo: Harness) -> None:
    h = ready_demo
    r = h.send("SIMULATE 41")
    text = r[0]
    assert "(simulated day)" in text
    assert "*41 m³*" in text and "*51.0 m³*" in text and "*20%*" in text
    assert "*3 h 24 min*" in text
    assert "flush salt" in text
    assert h.farm().meter["sim_value"] == 48353
    assert h.farm().meter["last_value"] == 48312  # the real reading is untouched
    rows = h.store.readings(h.farm().id)
    assert rows[-1]["simulated"] == 1 and rows[-1]["value"] == 48353


def test_simulated_days_stack(ready_demo: Harness) -> None:
    h = ready_demo
    h.send("SIMULATE 41")
    h.send("SIMULATE 60")
    assert h.farm().meter["sim_value"] == 48312 + 41 + 60
    assert "more than needed" in h.send("SIMULATE 60")[0]


def test_simulate_over_pump_capacity(ready_demo: Harness) -> None:
    r = ready_demo.send("SIMULATE 400")  # 15 m³/h x 24 h = 360 m³
    assert "*360 m³*" in r[0] and "more than your pump" in r[0]
    assert ready_demo.farm().meter["sim_value"] is None


def test_simulate_needs_confirmed_reading(h: Harness) -> None:
    h.send("hello")
    h.send("1")
    h.send("DEMO")
    assert "confirm it with YES" in h.send("SIMULATE 41")[0]


def test_simulate_usage(ready_demo: Harness) -> None:
    assert "SIMULATE 41" in ready_demo.send("SIMULATE")[0]


def test_simulate_reading_logic() -> None:
    meter = {"digits": {"integer": 5, "decimal": 0}, "last_value": 48312.0, "sim_value": None}
    s = simulate_reading(meter, 15.0, 41)
    assert (s.value, s.raw, s.error) == (48353.0, "48353", None)
    meter["sim_value"] = s.value
    assert simulate_reading(meter, 15.0, 10).value == 48363.0
    assert simulate_reading(meter, 15.0, 361).error == "too_much"
    assert simulate_reading(meter, None, 361).error is None  # no pump known: no capacity rule
    rollover = {"digits": {"integer": 5, "decimal": 0}, "last_value": 99990.0, "sim_value": None}
    assert simulate_reading(rollover, 15.0, 41).error == "rollover"
    dec = {"digits": {"integer": 5, "decimal": 3}, "last_value": 595.825, "sim_value": None}
    s = simulate_reading(dec, 15.0, 41)
    assert s.raw == "00636.825" and s.error is None
    assert simulate_reading(meter, 15.0, -1).error == "invalid"


# -- next photo, bad photos ---------------------------------------------------------------------


def test_second_photo_a_day_later(ready_demo: Harness) -> None:
    h = ready_demo
    h.clock.now += 24 * 3600
    h.meter.queue.append(meter_reading("48353"))
    r = h.send(image=True)
    assert "*41 m³*" in r[0] and "(simulated day)" not in r[0] and "Today" in r[0]
    assert h.farm().meter["last_value"] == 48353
    assert "apart" not in r[0]


def test_second_photo_minutes_later_mentions_gap(ready_demo: Harness) -> None:
    h = ready_demo
    h.clock.now += 3 * 3600
    h.meter.queue.append(meter_reading("48330"))
    r = h.send(image=True)
    assert "*3 h* apart" in r[0]


@pytest.mark.parametrize(
    ("reading", "expect"),
    [
        (meter_reading(None, 0.3, ["glare"]), "light doesn't reflect on the glass"),
        (meter_reading(None, 0.3, ["blur"]), "blurry"),
        (meter_reading(None, 0.3, ["partial"]), "cut off"),
        (meter_reading(None, 0.2, ["not_a_meter"]), "doesn't look like a water meter"),
        (meter_reading("48400", 0.5), "Tip:"),  # low confidence
    ],
)
def test_bad_photos_get_one_concrete_tip(ready_demo: Harness, reading, expect: str) -> None:
    h = ready_demo
    h.clock.now += 24 * 3600
    h.meter.queue.append(reading)
    r = h.send(image=True)
    assert expect in r[0] and len(r) == 1
    assert h.events("retake_requested")


def test_digit_count_mismatch_explained(ready_demo: Harness) -> None:
    h = ready_demo
    h.clock.now += 24 * 3600
    h.meter.queue.append(meter_reading("483530"))
    r = h.send(image=True)
    assert "*5 digits*" in r[0] and "*6 digits*" in r[0]


def test_reading_going_backwards_explained(ready_demo: Harness) -> None:
    h = ready_demo
    h.clock.now += 24 * 3600
    h.meter.queue.append(meter_reading("48300"))
    r = h.send(image=True)
    assert "*48,300 m³*" in r[0] and "*48,312 m³*" in r[0] and "only count up" in r[0]


def test_increase_beyond_pump_explained(ready_demo: Harness) -> None:
    h = ready_demo
    h.clock.now += 24 * 3600
    h.meter.queue.append(meter_reading("48800"))
    r = h.send(image=True)
    assert "more than your pump can give" in r[0] and "*360.0 m³*" in r[0]


# -- salinity ------------------------------------------------------------------------------------


def test_ec_typed(ready_demo: Harness) -> None:
    r = ready_demo.send("EC 7.2")
    text = r[0]
    assert "*7.2 dS/m*" in text and "*10.8 dS/m*" in text
    assert "*76%*" in text  # 100 - 3.57 x (10.8 - 4.0)
    assert "*11%*" in text  # LR = 7.2 / (2 x (4 + 100/3.57))
    assert ready_demo.farm().profile["ecw"] == 7.2


def test_ec_in_microsiemens_is_converted(ready_demo: Harness) -> None:
    r = ready_demo.send("EC 7200")
    assert "*7.2 dS/m*" in r[0] and "µS/cm" in r[0]


def test_ec_too_saline_for_crop(h: Harness) -> None:
    h.send("hello")
    h.send("1")
    h.send("SETUP")
    h.send("tomato 5000 m2")
    h.send("1")
    h.send("15")
    h.send("1")
    r = h.send("EC 30")
    assert "Too saline for tomato" in r[0]


def test_ec_out_of_range(ready_demo: Harness) -> None:
    assert "looks wrong" in ready_demo.send("EC 0")[0]


def test_ec_photo_needs_confirmation(ready_demo: Harness) -> None:
    h = ready_demo
    assert "EC meter" in h.send("EC")[0]
    h.ec.queue.append(EcReading(value_ds_m=7.2, display="7.2", unit="mS_cm", confidence=0.95,
                                issues=[], needs_retake=False))
    r = h.send(image=True)
    assert r == ["I read *7.2 dS/m* on the EC meter. Correct? Reply YES or send a new photo."]
    assert h.farm().profile["ecw"] == 6.0  # not used until confirmed
    r = h.send("YES")
    assert "*7.2 dS/m*" in r[0] and h.farm().profile["ecw"] == 7.2


def test_ec_photo_retake(ready_demo: Harness) -> None:
    h = ready_demo
    h.send("EC")
    h.ec.queue.append(EcReading(value_ds_m=None, display="?.2", unit="mS_cm", confidence=0.4,
                                issues=["glare"], needs_retake=True, reason_code="unreadable"))
    assert "shade the screen" in h.send(image=True)[0]


# -- SETUP with free text -------------------------------------------------------------------------


def test_setup_with_free_text_answers(h: Harness) -> None:
    h.send("hello")
    h.send("1")
    h.send("SETUP")
    h.llm.extractions["about two hundred palm trees"] = extraction(
        intent="crop", crop="date_palm", number=200, unit="palms")
    r = h.send("about two hundred palm trees")
    assert "*200* date palms" in r[0] and "2/4" in r[0]
    h.send("drip")
    h.llm.extractions["my pump does about 15 cubic metres an hour"] = extraction(
        intent="pump_flow", number=15, unit="m3_per_h")
    r = h.send("my pump does about 15 cubic metres an hour")
    assert "*15 m³/h*" in r[0]
    r = h.send("", latitude=23.123456, longitude=53.765432)
    assert "your shared location" in r[0]
    p = h.farm().profile
    assert (p["lat"], p["lon"]) == (23.12, 53.77)  # rounded to ~1 km
    assert h.farm().stage == "meter_first"


def test_extracted_number_must_be_typed(h: Harness) -> None:
    h.send("hello")
    h.send("1")
    h.send("SETUP")
    h.send("200 date palms")
    h.send("1")
    h.llm.extractions["pump is 15 or so"] = extraction(intent="pump_flow", number=150,
                                                       unit="m3_per_h")
    assert parse_ok(h.send("pump is 15 or so")[0])
    assert h.farm().profile["pump_flow"] == 15.0  # the deterministic parser wins
    assert h.llm.extract_calls == []


def parse_ok(text: str) -> bool:
    return "*15 m³/h*" in text


def test_llm_number_not_in_text_is_dropped(ready_demo: Harness) -> None:
    h = ready_demo
    h.llm.extractions["please add a test day of 30 cubic metres"] = extraction(
        intent="simulate", number=41)
    r = h.send("please add a test day of 30 cubic metres")
    assert "SIMULATE 41" in r[0]  # number rejected -> usage hint, nothing simulated
    assert h.events("extract_number_rejected")


# -- the language model's reply goes through the guard -------------------------------------------


def test_llm_reply_used_when_grounded(ready_demo: Harness) -> None:
    h = ready_demo
    h.llm.phrases["daily"] = ("📊 {day_label}: {pumped} pumped, the palms needed {need} — "
                              "{diff_pct} short.\n⏱ Run the pump {run_time} today.\n"
                              "🧂 {flush} of that flushes salt.")
    r = h.send("SIMULATE 41")
    assert "short" in r[0] and "*3 h 24 min*" in r[0]
    assert h.events("reply_built")[-1]["detail"].count('"llm"') == 1
    assert not h.events("guard_failure")


def test_llm_reply_with_invented_number_falls_back(ready_demo: Harness) -> None:
    h = ready_demo
    h.llm.phrases["daily"] = ("📊 {day_label}: {pumped} pumped, need {need} ({diff_pct}).\n"
                              "⏱ Run the pump {run_time}, ideally before 9 am.")
    r = h.send("SIMULATE 41")
    assert "9 am" not in r[0] and "Recommended pump time today" in r[0]
    failures = h.events("guard_failure")
    assert len(failures) == 1 and "ungrounded number '9'" in failures[0]["detail"]


# -- errors: never silent -------------------------------------------------------------------------


def test_vision_failure_apologises(ready_demo: Harness) -> None:
    h = ready_demo
    req = httpx.Request("POST", "https://api.anthropic.com")
    h.meter.queue.append(anthropic.APIConnectionError(request=req))
    r = h.send(image=True)
    assert "couldn't read photos just now" in r[0]
    assert h.events("error")[-1]["detail"].find("vision") > 0


def test_media_failure_apologises(ready_demo: Harness) -> None:
    import contextlib

    @contextlib.contextmanager
    def broken(url: str):
        raise MediaError("HTTP 404")
        yield  # pragma: no cover

    ready_demo.bot.open_image = broken
    assert "couldn't download your photo" in ready_demo.send(image=True)[0]


def test_weather_failure_saves_nothing(ready_demo: Harness, monkeypatch) -> None:
    h = ready_demo
    h.et0.fail = True
    monkeypatch.setattr("saqi.bot.advice.cached_forecast_for_today", lambda *a, **k: None)
    r = h.send("SIMULATE 41")
    assert "couldn't get today's weather" in r[0]
    assert h.farm().meter["sim_value"] is None


def test_unexpected_crash_still_replies(ready_demo: Harness, monkeypatch) -> None:
    def boom(*a, **k):
        raise RuntimeError("bug")

    monkeypatch.setattr("saqi.bot.advice.compose_daily", boom)
    r = ready_demo.send("SIMULATE 41")
    assert r == ["😔 Sorry, something went wrong on my side. Please try again, or type HELP."]


def test_voice_note_gets_a_text_reply(ready_demo: Harness) -> None:
    from saqi.bot.conversation import Inbound

    res = ready_demo.bot.handle(Inbound(phone="whatsapp:+999000000001",
                                        media=[("u", "audio/ogg")]))
    assert "voice notes" in res.replies[0].text


# -- commands -------------------------------------------------------------------------------------


def test_status_help_reset_sample(ready_demo: Harness) -> None:
    h = ready_demo
    h.send("EC 7.2")
    s = h.send("STATUS")[0]
    assert "*200* date palms" in s and "*48,312 m³*" in s and "*7.2 dS/m*" in s
    assert "SIMULATE 41" in h.send("HELP")[0]
    res = h.bot.handle(__import__("saqi.bot.conversation", fromlist=["Inbound"]).Inbound(
        phone="whatsapp:+999000000001", text="SAMPLE"))
    assert res.replies[0].media_url == "https://x/s.png"
    h.send("RESET")
    assert h.farm().stage == "farm" and h.farm().profile == {}
    assert h.store.readings(h.farm().id) == []


@pytest.mark.parametrize("lang,choice", [("ar", "2"), ("hi", "3")])
def test_full_demo_in_other_languages(h: Harness, lang: str, choice: str) -> None:
    h.send("hello")
    h.send(choice)
    r = h.send("DEMO")
    assert "*200*" in r[0]
    h.meter.queue.append(meter_reading("48312"))
    assert "*48,312" in h.send(image=True)[0]
    h.send("نعم" if lang == "ar" else "हाँ")
    assert h.farm().stage == "ready"
    r = h.send("SIMULATE 41")[0]
    assert "*3 " in r and "*20%*" in r and "*51.0" in r
    r = h.send("EC 7.2")[0]
    assert "*76%*" in r
