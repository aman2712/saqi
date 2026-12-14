"""The number-grounding guard must catch every number the engine did not produce."""

from __future__ import annotations

import re

import pytest

from saqi.bot import advice
from saqi.bot.grounding import (
    DurationFact,
    Fact,
    GroundingError,
    check,
    extract_numbers,
    fill,
    ground_reply,
)
from saqi.bot.i18n import LANGS, finalize, missing_keys, t, table

FACTS = {
    "day_label": "Today (simulated day)",
    "crop": "date palm",
    "pumped": Fact(41, 0, "m3"),
    "need": Fact(51.04, 1, "m3"),
    "diff_pct": Fact(19.67, 0, "pct"),
    "run_time": DurationFact(3.4027),  # 3 h 24 min
    "flush": Fact(5.74, 1, "m3"),
    "ecw": Fact(6, 0, "dsm"),
}
REQUIRED = {"day_label", "pumped", "need", "diff_pct", "run_time"}
GOOD = ("📊 {day_label}: you pumped {pumped}, but the {crop} needed {need}.\n"
        "That's {diff_pct} too little.\n⏱ Run the pump {run_time} today.")


def test_extract_numbers_handles_formats_and_scripts() -> None:
    vals = [n.value for n in extract_numbers("48,312 m³ · 7,2 · ٤١ · ४१ · 3.42 · m3")]
    assert vals == [48312, 7.2, 41, 41, 3.42, 3]
    assert extract_numbers("m³ dS/m ET₀")[:1] == []  # superscript/subscript digits are not digits


def test_fill_and_check_good_reply() -> None:
    text = fill(GOOD, FACTS, "en")
    assert "*41 m³*" in text and "*51.0 m³*" in text and "*20%*" in text
    assert "*3 h 24 min*" in text
    assert check(text, FACTS) == []


def test_rounding_tolerance() -> None:
    assert check("about 51 m³", FACTS) == []  # 51.04 shown with 0 decimals
    assert check("51.04", FACTS) == []
    assert check("52", FACTS) != []
    assert check("51.1", FACTS) != []


@pytest.mark.parametrize(
    "bad",
    [
        "📊 {day_label}: pumped {pumped}, needed {need}: {diff_pct} (25%) less. Run {run_time}.",
        "📊 {day_label}: pumped {pumped}, needed {need} ({diff_pct}). Run {run_time} — about 4 h.",
        "📊 {day_label}: pumped {pumped}, needed {need} ({diff_pct}). Run {run_time}. ET0 was 3.4.",
        "📊 {day_label}: pumped {pumped}, needed {need} ({diff_pct}). Run {run_time} before 10 am.",
        "📊 {day_label}: ضخخت {pumped} واحتجت {need} ({diff_pct}). شغّل {run_time} أو ٥ ساعات.",
        "📊 {day_label}: {pumped} पंप, {need} चाहिए ({diff_pct})। {run_time} या ५ घंटे चलाएँ।",
        "📊 {day_label}: pumped {pumped} of 60 m3 needed ({diff_pct}). Run {run_time}.",
    ],
)
def test_invented_numbers_are_caught(bad: str) -> None:
    failures: list[dict] = []
    res = ground_reply(bad, GOOD, FACTS, "en", REQUIRED, on_failure=failures.append, kind="daily")
    assert res.source == "template"
    assert failures and any("ungrounded number" in p for p in failures[0]["problems"])
    assert check(res.text, FACTS) == []


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        ("{day_label}: pumped {pumped}, needed {need}, run {run_time}.", "missing placeholder"),
        ("{day_label}: {pumped} {need} {diff_pct} {run_time} {weather}", "unknown placeholder"),
        ("\n".join(["{day_label} {pumped} {need} {diff_pct} {run_time}"] + ["more"] * 6),
         "too many lines"),
    ],
)
def test_structural_failures_fall_back(bad: str, problem: str) -> None:
    failures: list[dict] = []
    res = ground_reply(bad, GOOD, FACTS, "en", REQUIRED, on_failure=failures.append)
    assert res.source == "template"
    assert any(problem in p for p in failures[0]["problems"])


def test_model_numbers_matching_facts_pass() -> None:
    """A model writing a correct value in Arabic-Indic digits still passes the final check."""
    cand = ("📊 {day_label}: ضخخت {pumped} واحتاج {crop} {need}، "
            "أقل بـ{diff_pct}. شغّل {run_time} (٤١).")
    res = ground_reply(cand, GOOD, FACTS, "ar", REQUIRED)
    assert res.source == "llm"


def test_good_candidate_used() -> None:
    res = ground_reply(GOOD, GOOD, FACTS, "en", REQUIRED)
    assert res.source == "llm" and res.failures == []


def test_bad_template_is_never_sent() -> None:
    with pytest.raises(GroundingError):
        ground_reply(None, "Run the pump for 5 hours, {pumped}.", FACTS, "en")


def test_text_facts_may_not_hide_digits() -> None:
    with pytest.raises(GroundingError):
        fill("{crop}", {"crop": "palm 2"}, "en")


# -- strings files -----------------------------------------------------------------------------


def test_every_language_has_every_key() -> None:
    for lang in LANGS:
        assert missing_keys(lang) == [], lang
        assert set(table(lang)) == set(table("en")), lang


def test_placeholders_match_english() -> None:
    ph = re.compile(r"\{([a-z_]+)\}")
    for lang in ("ar", "hi"):
        for key, en_text in table("en").items():
            assert sorted(ph.findall(t(lang, key))) == sorted(ph.findall(en_text)), (lang, key)


def test_strings_with_placeholders_have_no_literal_digits() -> None:
    """A digit typed into a templated string would make the guard reject the template."""
    ph = re.compile(r"\{[a-z_]+\}")
    for lang in LANGS:
        for key, text in table(lang).items():
            if ph.search(text) and not key.startswith("fmt."):
                assert not re.search(r"\d", ph.sub("", text)), (lang, key, text)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("ecw", [None, 6.0, 7.2, 30.0])
@pytest.mark.parametrize("pumped", [41.0, 51.0, 80.0])
def test_daily_templates_pass_guard_in_all_languages(lang: str, ecw: float | None,
                                                     pumped: float) -> None:
    profile = dict(advice.DEMO_PROFILE, ecw=ecw)
    report = advice.run_engine(profile, 3.42, "test", pumped_m3=pumped)
    composed = advice.compose_daily(profile, report, lang, simulated=True, gap_hours=3.0)
    res = ground_reply(None, composed.template(lang), composed.facts, lang, composed.required)
    assert check(res.text, composed.facts) == []
    assert len([ln for ln in res.text.splitlines() if ln.strip()]) <= 5


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize(("crop", "ecw"), [("date_palm", 7.2), ("date_palm", 2.0),
                                           ("tomato", 7.2), ("cucumber", 9.0),
                                           ("rhodes_grass", 7.2)])
def test_ec_templates_pass_guard(lang: str, crop: str, ecw: float) -> None:
    profile = dict(advice.DEMO_PROFILE, crop=crop, palms=None if crop != "date_palm" else 200,
                   area_m2=None if crop == "date_palm" else 5000.0)
    report = advice.run_engine(profile, 3.42, "test", ecw=ecw)
    composed = advice.compose_ec(profile, ecw, report, lang)
    res = ground_reply(None, composed.template(lang), composed.facts, lang, composed.required)
    assert check(res.text, composed.facts) == []


def test_readme_example_numbers() -> None:
    """Same numbers as the README engine example: 51.0 m³ needed, 20 % under, 3 h 24 min."""
    report = advice.run_engine(dict(advice.DEMO_PROFILE), 3.42, "test", pumped_m3=41)
    composed = advice.compose_daily(advice.DEMO_PROFILE, report, "en", simulated=True)
    text = ground_reply(None, composed.template("en"), composed.facts, "en").text
    assert "*51.0 m³*" in text and "*20%*" in text and "*3 h 24 min*" in text
    assert "less than needed" in text and "(simulated day)" in text


def test_arabic_lines_start_right_to_left() -> None:
    out = finalize("*41 م³*\nسطر", "ar")
    assert all(line.startswith("‏") for line in out.splitlines())
    assert finalize("x\ny", "en") == "x\ny"
