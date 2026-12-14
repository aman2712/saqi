"""Regressions for problems found in the first live sessions (docs/testing/demos/)."""

import sqlite3

import pytest

from saqi.bot.conversation import Inbound
from saqi.bot.store import Store
from saqi.bot.text import find_numbers, parse_crop_answer, says_unknown
from saqi.meter_reader import MeterReading
from saqi.units import normalize_meter_unit
from tests.conftest import PHONE


@pytest.mark.parametrize("text", ["tomato in 4000m2", "tomato 4000m²", "Tomato 4000 m²."])
def test_area_typed_without_a_space(text):
    answer = parse_crop_answer(text)
    assert answer is not None and answer.area_m2 == 4000


def test_units_stuck_to_numbers():
    assert find_numbers("15m3/h") == [15.0]
    assert find_numbers("2ha") == [2.0]


@pytest.mark.parametrize("text", ["I don't know", "dont know", "skip", "لا أعرف", "पता नहीं"])
def test_unknown_answers(text):
    assert says_unknown(text)


@pytest.mark.parametrize(("label", "unit"), [
    ("m³", "m3"), ("M3", "m3"), ("м³", "m3"), ("Gallons", "us_gal"), ("US GAL", "us_gal"),
    ("litres", "l"), ("", None), (None, None), ("cubic feet", None), ("imperial gallons", None),
])
def test_meter_units(label, unit):
    assert normalize_meter_unit(label) == unit


def reading(raw: str, unit: str | None) -> MeterReading:
    return MeterReading(value=float(raw), raw_digits=raw, confidence=0.95, issues=[],
                        needs_retake=False, unit=unit)


def test_gallon_meter_is_converted_to_m3(ready_demo):
    """The first live session: 0201860 gallons was reported as 201,860 m3."""
    h = ready_demo
    h.send("RESET")
    h.send("DEMO")
    h.meter.queue.append(reading("0201860", "Gallons"))
    [confirm] = h.send(image=True)
    assert "201,860 gallons" in confirm and "764 m³" in confirm

    h.send("YES")
    assert h.farm().meter["last_value"] == pytest.approx(764.1, abs=0.05)
    row = h.store.readings(h.farm().id)[-1]
    assert (row["original_value"], row["unit"]) == (201860, "us_gal")
    assert row["value"] == pytest.approx(764.1, abs=0.05)

    h.clock.now += 24 * 3600  # +10,000 gallons = 37.9 m3
    h.meter.queue.append(reading("0211860", "Gallons"))
    h.send(image=True)
    assert h.farm().meter["last_value"] == pytest.approx(801.97, abs=0.05)


@pytest.mark.parametrize(("answer", "m3"), [("2", 201.86), ("m³", 201860), ("Gallons", 764.1)])
def test_unclear_unit_is_asked_not_assumed(ready_demo, answer, m3):
    h = ready_demo
    h.send("RESET")
    h.send("DEMO")
    h.meter.queue.append(reading("0201860", None))
    res = h.bot.handle(Inbound(phone=PHONE, media=[(str(h.photo), "image/jpeg")]))
    assert res.replies[-1].choices == ["m³", "litres", "gallons"]
    assert h.farm().meter["pending"]["kind"] == "meter_unit"
    h.send("YES")  # not an answer: asked again, nothing assumed
    assert "last_value" not in h.farm().meter

    h.send(answer)
    h.send("YES")
    assert h.farm().meter["last_value"] == pytest.approx(m3, abs=0.05)


def test_old_database_gets_the_new_columns(tmp_path):
    path = tmp_path / "old.sqlite3"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE readings (id INTEGER PRIMARY KEY, farm_id INTEGER, type TEXT, "
                "value REAL, raw TEXT, confidence REAL, confirmed INTEGER, simulated INTEGER, "
                "timestamp REAL)")
    old.close()
    store = Store(path)
    assert {"original_value", "unit"} <= {r["name"] for r in
                                          store.query("PRAGMA table_info(readings)")}
    store.close()
