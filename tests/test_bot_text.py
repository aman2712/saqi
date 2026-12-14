"""Command and answer parsing in English, Arabic and Hindi; digits in three scripts."""

from __future__ import annotations

import pytest

from saqi.bot.text import (
    detect_script_language,
    find_numbers,
    normalize_digits,
    number_in_text,
    parse_command,
    parse_crop_answer,
    parse_flow_answer,
    parse_irrigation_answer,
    parse_language_choice,
    parse_location_answer,
)


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("HELP", "help"), ("help", "help"), ("مساعدة", "help"), ("मदद", "help"), ("?", "help"),
        ("STATUS", "status"), ("الحالة", "status"), ("स्थिति", "status"),
        ("LANG", "lang"), ("لغة", "lang"), ("भाषा", "lang"),
        ("RESET", "reset"), ("إعادة", "reset"), ("रीसेट", "reset"),
        ("DELETE", "delete"), ("delete.", "delete"), ("حذف", "delete"), ("हटाओ", "delete"),
        ("YES", "yes"), ("yes!", "yes"), ("نعم", "yes"), ("هاي", None), ("हाँ", "yes"),
        ("हां", "yes"), ("👍", "yes"),
        ("NO", "no"), ("لا", "no"), ("नहीं", "no"),
        ("DEMO", "demo"), ("تجربة", "demo"), ("डेमो", "demo"),
        ("SETUP", "setup"), ("إعداد", "setup"), ("सेटअप", "setup"),
        ("SAMPLE", "sample"), ("عينة", "sample"), ("नमूना", "sample"),
        ("my pump does about 15 cubic metres an hour", None),
        ("", None),
    ],
)
def test_commands_in_three_languages(text: str, name: str | None) -> None:
    cmd = parse_command(text)
    assert (cmd.name if cmd else None) == name


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("SIMULATE 41", 41.0), ("simulate 41", 41.0), ("SIMULATE41", 41.0),
        ("محاكاة ٤١", 41.0), ("सिमुलेट ४१", 41.0), ("SIMULATE 12.5", 12.5),
        ("SIMULATE", None),
    ],
)
def test_simulate_command(text: str, number: float | None) -> None:
    cmd = parse_command(text)
    assert cmd is not None and cmd.name == "simulate" and cmd.number == number


@pytest.mark.parametrize(
    ("text", "number", "unit"),
    [
        ("EC 7.2", 7.2, None), ("ec 7,2", 7.2, None), ("EC7.2", 7.2, None),
        ("EC 7.2 dS/m", 7.2, "ds_m"), ("EC 7.2 mS/cm", 7.2, "ms_cm"),
        ("EC 7200 µS/cm", 7200.0, "us_cm"), ("EC 7200 us/cm", 7200.0, "us_cm"),
        ("ملوحة ٧٫٢", 7.2, None), ("लवणता 7.2", 7.2, None), ("EC", None, None),
    ],
)
def test_ec_command(text: str, number: float | None, unit: str | None) -> None:
    cmd = parse_command(text)
    assert cmd is not None and cmd.name == "ec"
    assert cmd.number == number and cmd.unit == unit


def test_digits_and_numbers() -> None:
    assert normalize_digits("٤٨٣١٢") == "48312"
    assert normalize_digits("४८३१२") == "48312"
    assert normalize_digits("٧٫٢") == "7.2"
    assert find_numbers("48,312 m³ and 7.2") == [48312.0, 7.2]
    assert find_numbers("about fifteen") == []
    assert number_in_text(15, "my pump does about 15 cubic metres an hour")
    assert not number_in_text(150, "my pump does about 15 cubic metres an hour")


def test_language_detection() -> None:
    assert detect_script_language("مرحبا") == "ar"
    assert detect_script_language("नमस्ते") == "hi"
    assert detect_script_language("hello") is None
    assert detect_script_language("123") is None
    assert parse_language_choice("2") == "ar"
    assert parse_language_choice("العربية") == "ar"
    assert parse_language_choice("हिन्दी") == "hi"
    assert parse_language_choice("English") == "en"


def test_setup_answers() -> None:
    a = parse_crop_answer("200 date palms")
    assert a is not None and a.crop == "date_palm" and a.palms == 200
    a = parse_crop_answer("نخيل ٢٠٠")
    assert a is not None and a.crop == "date_palm" and a.palms == 200
    a = parse_crop_answer("200 खजूर")
    assert a is not None and a.palms == 200
    a = parse_crop_answer("tomato 5000 m2")
    assert a is not None and a.crop == "tomato" and a.area_m2 == 5000
    a = parse_crop_answer("2 hectares rhodes grass")
    assert a is not None and a.crop == "rhodes_grass" and a.area_m2 == 20000
    assert parse_crop_answer("tomato 50") is None  # count of what? ask again
    assert parse_crop_answer("I grow stuff") is None

    assert parse_irrigation_answer("1") == "drip"
    assert parse_irrigation_answer("بالتنقيط") == "drip"
    assert parse_irrigation_answer("बबलर") == "bubbler"
    assert parse_irrigation_answer("we use flood") == "flood"

    assert parse_flow_answer("15") == (15.0, 15.0, "m3/h")
    flow = parse_flow_answer("4 l/s")
    assert flow is not None and flow[0] == pytest.approx(14.4) and flow[2] == "l/s"
    assert parse_flow_answer("no idea") is None

    assert parse_location_answer("1") == "mezairaa"
    assert parse_location_answer("مدينة زايد") == "madinat_zayed"
    assert parse_location_answer("Ghayathi") == "ghayathi"
    assert parse_location_answer("Dubai") is None
