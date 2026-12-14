"""Bridge from the farm profile to the existing engine, and from engine output to `Facts`.

No formula lives here: the numbers come from `saqi.water_need.compute_water_need`,
`saqi.salinity` and `saqi.et0.fetch_et0`. This module only chooses which of them a reply shows,
at what precision, and with which template lines.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from saqi.bot.grounding import DurationFact, Fact, FactValue
from saqi.bot.i18n import t
from saqi.config import get_crop, load_defaults
from saqi.et0 import ET0Error, ET0Forecast, default_cache_dir, fetch_et0, parse_open_meteo
from saqi.water_need import WaterNeedInput, WaterNeedReport, compute_water_need

# Liwa-area towns offered during SETUP. Mezaira'a is the engine's default location
# (saqi/data/defaults.yaml); the others are from Wikipedia's coordinates for each town.
LOCATIONS: dict[str, tuple[float, float]] = {
    "mezairaa": (23.145298, 53.798073),
    "madinat_zayed": (23.65222, 53.65361),
    "ghayathi": (23.84250, 52.81000),
}

# The simulated DEMO farm (the same farm as the README's engine example).
DEMO_PROFILE: dict = {
    "demo": True,
    "crop": "date_palm",
    "palms": 200,
    "spacing_m": 8.0,
    "area_m2": None,
    "irrigation": "drip",
    "ecw": 6.0,
    "pump_flow": 15.0,
    "location": "mezairaa",
    "lat": LOCATIONS["mezairaa"][0],
    "lon": LOCATIONS["mezairaa"][1],
}

SIM_EXAMPLE_M3 = 41.0  # the example in "type SIMULATE 41"; shown as a placeholder value
OK_BAND = 0.05  # |over/under-irrigation| within 5 % is reported as "close to what was needed"
DAILY_GAP_MIN_H, DAILY_GAP_MAX_H = 18.0, 30.0


def smart_decimals(value: float, max_decimals: int = 2) -> int:
    """Fewest decimals (up to max) that show the value exactly: 6 -> 0, 7.2 -> 1, 3.42 -> 2."""
    for d in range(max_decimals + 1):
        if abs(round(value, d) - value) < 1e-9:
            return d
    return max_decimals


def reading_fact(value: float, raw_digits: str | None = None) -> Fact:
    """A meter reading, shown with the meter's own number of decimal wheels."""
    decimals = 0
    if raw_digits and "." in raw_digits:
        decimals = len(raw_digits.split(".", 1)[1])
    else:
        decimals = smart_decimals(value, 3)
    return Fact(value, decimals, "m3")


def meter_fact(value_m3: float, raw_digits: str | None, unit: str) -> Fact:
    """A reading in m3. A converted one can't use the meter's decimal wheels for precision."""
    if unit == "m3":
        return reading_fact(value_m3, raw_digits)
    return Fact(value_m3, 0 if value_m3 >= 100 else 1 if value_m3 >= 10 else 3, "m3")


# ----------------------------------------------------------------------------------------------
# ET0 for a farm, with a fallback to an earlier cached forecast that covers today
# ----------------------------------------------------------------------------------------------


def _today() -> date:
    return datetime.now(ZoneInfo(load_defaults().location.timezone)).date()


def cached_forecast_for_today(lat: float, lon: float, cache_dir: Path | None = None,
                              today: date | None = None) -> ET0Forecast | None:
    """A forecast fetched on one of the last 6 days that includes a value for today."""
    cache_dir = cache_dir or default_cache_dir()
    today = today or _today()
    for back in range(1, 7):
        day = today - timedelta(days=back)
        f = cache_dir / f"{day.isoformat()}_{lat:.4f}_{lon:.4f}.json"
        if not f.exists():
            continue
        try:
            fc = parse_open_meteo(json.loads(f.read_text(encoding="utf-8")), today)
        except (ET0Error, ValueError):
            continue
        fc.source += f" [forecast fetched {day.isoformat()}, from cache]"
        return fc
    return None


def get_et0(lat: float, lon: float, fetch: Callable[..., ET0Forecast] = fetch_et0
            ) -> tuple[float, str]:
    """Today's ET0 (mm) and its source. Raises ET0Error if neither live nor cached data exists."""
    try:
        fc = fetch(lat, lon)
    except ET0Error:
        fc = cached_forecast_for_today(lat, lon)
        if fc is None:
            raise
    if fc.today_et0_mm <= 0:
        raise ET0Error(f"ET0 of {fc.today_et0_mm} mm is not usable")
    return fc.today_et0_mm, f"{fc.source}, {fc.today.isoformat()}"


# ----------------------------------------------------------------------------------------------
# Engine runs
# ----------------------------------------------------------------------------------------------


def run_engine(profile: dict, et0_mm: float, et0_source: str, pumped_m3: float | None = None,
               ecw: float | None = None) -> WaterNeedReport:
    return compute_water_need(
        WaterNeedInput(
            crop=get_crop(profile["crop"]),
            et0_mm=et0_mm,
            et0_source=et0_source,
            irrigation=profile["irrigation"],
            ecw_ds_m=profile.get("ecw") if ecw is None else ecw,
            area_m2=profile.get("area_m2"),
            palms=profile.get("palms"),
            spacing_m=profile.get("spacing_m"),
            pumped_m3=pumped_m3,
            pump_flow_m3_per_h=profile.get("pump_flow"),
        )
    )


@dataclass
class Composed:
    """A reply ready for grounding: template lines, the facts, and required placeholders."""

    kind: str
    keys: list[str]
    facts: dict[str, FactValue]
    required: set[str] = field(default_factory=set)
    engine: dict = field(default_factory=dict)  # numbers logged for the transcript / evidence

    def template(self, lang: str) -> str:
        return "\n".join(t(lang, k) for k in self.keys)


def compose_daily(profile: dict, report: WaterNeedReport, lang: str, simulated: bool,
                  gap_hours: float | None = None) -> Composed:
    crop_name = t(lang, f"crop.{report.crop_key}")
    facts: dict[str, FactValue] = {
        "day_label": t(lang, "daily.label_sim" if simulated else "daily.label_real"),
        "crop": crop_name,
    }
    engine = {
        "et0_mm": report.et0_mm,
        "et0_source": report.et0_source,
        "kc": report.kc,
        "area_m2": report.area_m2,
        "lr": report.lr_applied,
        "need_m3": report.gross_m3,
        "pumped_m3": report.pumped_m3,
        "over_irrigation": report.over_irrigation,
        "run_time_hours": report.run_time_hours,
        "simulated": simulated,
    }
    ecw = profile.get("ecw")
    if ecw is not None:
        facts["ecw"] = Fact(ecw, smart_decimals(ecw), "dsm")

    if report.gross_m3 is None:  # too saline for this crop: no need, no pump time
        return Composed("daily_too_saline", ["daily.too_saline"], facts, {"ecw", "crop"}, engine)

    assert report.pumped_m3 is not None and report.over_irrigation is not None
    pumped = report.pumped_m3
    facts["pumped"] = Fact(pumped, 0 if abs(pumped - round(pumped)) < 0.05 else 1, "m3")
    facts["need"] = Fact(report.gross_m3, 1, "m3")
    over = report.over_irrigation
    facts["diff_pct"] = Fact(abs(over) * 100, 0, "pct")
    direction = "ok" if abs(over) <= OK_BAND else ("over" if over > 0 else "under")
    keys = ["daily.pumped", f"daily.{direction}"]
    required = {"day_label", "pumped", "need"} | ({"diff_pct"} if direction != "ok" else set())
    if report.run_time_hours is not None:
        facts["run_time"] = DurationFact(report.run_time_hours)
        keys.append("daily.run")
        required.add("run_time")
    if report.lr_applied > 0 and ecw is not None:
        facts["flush"] = Fact(report.gross_m3 * report.lr_applied, 1, "m3")
        keys.append("daily.salt")
        required.add("flush")
        engine["flush_m3"] = report.gross_m3 * report.lr_applied
    elif ecw is None:
        keys.append("daily.no_ec")
    if gap_hours is not None and not (DAILY_GAP_MIN_H <= gap_hours <= DAILY_GAP_MAX_H):
        facts["gap_hours"] = Fact(gap_hours, 0 if gap_hours >= 2 else 1, "h")
        keys.append("daily.gap")
        required.add("gap_hours")
    engine["direction"] = direction
    return Composed("daily", keys, facts, required, engine)


def compose_ec(profile: dict, ecw: float, report: WaterNeedReport | None, lang: str) -> Composed:
    """Salinity reply. `report` is the engine run with this ECw (None if ET0 was unavailable)."""
    crop = get_crop(profile["crop"])
    crop_name = t(lang, f"crop.{crop.key}")
    facts: dict[str, FactValue] = {"crop": crop_name, "ecw": Fact(ecw, smart_decimals(ecw), "dsm")}
    engine: dict = {"ecw": ecw}
    if not crop.salt_tolerance.known:
        return Composed("ec_unknown", ["ec.unknown"], facts, {"crop"}, engine)

    from saqi.salinity import ece_from_ecw, expected_yield_percent, leaching_requirement

    d = load_defaults()
    ece = ece_from_ecw(ecw, d.ece_from_ecw_factor)
    yld = expected_yield_percent(ece, crop.salt_tolerance)
    method = d.irrigation_methods[profile["irrigation"]].leaching_method
    leaching = leaching_requirement(ecw, crop.salt_tolerance, method)
    engine.update({"ece": ece, "yield_pct": yld, "leaching_status": leaching.status,
                   "lr": leaching.lr})
    facts["ece"] = Fact(ece, 1, "dsm")
    keys = ["ec.water"]
    required = {"ecw", "ece"}
    if yld is not None and yld >= 99.5:
        keys.append("ec.yield_full")
    elif yld is not None:
        facts["yield_pct"] = Fact(yld, 0, "pct")
        keys.append("ec.yield")
        required.add("yield_pct")
    if leaching.status == "too_saline":
        keys.append("ec.too_saline")
        return Composed("ec_too_saline", keys, facts, required, engine)
    if leaching.lr is not None:
        facts["lr_pct"] = Fact(leaching.lr * 100, 0, "pct")
        if report is not None and report.gross_m3 is not None:
            flush = report.gross_m3 * report.lr_applied
            facts["flush"] = Fact(flush, 1, "m3")
            keys.append("ec.flush")
            required |= {"lr_pct", "flush"}
            engine.update({"flush_m3": flush, "need_m3": report.gross_m3,
                           "et0_mm": report.et0_mm})
            if report.run_time_hours is not None:
                facts["run_time"] = DurationFact(report.run_time_hours)
                keys.append("ec.run")
                required.add("run_time")
                engine["run_time_hours"] = report.run_time_hours
    return Composed("ec", keys, facts, required, engine)


def describe_location(profile: dict, lang: str) -> str:
    key = profile.get("location") or "pin"
    return t(lang, f"location.{key}") if key in LOCATIONS or key == "pin" else key


def compose_status(profile: dict, meter: dict, lang: str) -> Composed:
    facts: dict[str, FactValue] = {}
    keys: list[str] = []
    if profile.get("crop"):
        facts["location"] = describe_location(profile, lang)
        facts["crop_plural"] = t(lang, f"crop_plural.{profile['crop']}")
        facts["irrigation"] = t(lang, f"irrigation.{profile['irrigation']}")
        flow = profile.get("pump_flow")
        facts["pump"] = (t(lang, "status.pump_unknown") if flow is None
                         else Fact(flow, smart_decimals(flow, 1), "m3h"))
        if profile.get("palms"):
            facts["palms"] = Fact(profile["palms"], 0)
            keys.append("status.farm_palms")
        else:
            facts["area"] = Fact(profile["area_m2"], 0, "m2")
            keys.append("status.farm_area")
        if profile.get("demo"):
            keys.append("status.demo")
    else:
        return Composed("status", ["status.no_farm"], facts)
    if meter.get("last_value") is not None:
        facts["reading"] = meter_fact(meter["last_value"], meter.get("last_raw"),
                                      meter.get("unit", "m3"))
        keys.append("status.meter")
    else:
        keys.append("status.meter_none")
    if meter.get("sim_value") is not None:
        facts["sim_reading"] = meter_fact(meter["sim_value"], meter.get("last_raw"),
                                          meter.get("unit", "m3"))
        keys.append("status.sim")
    if profile.get("ecw") is not None:
        facts["ecw"] = Fact(profile["ecw"], smart_decimals(profile["ecw"]), "dsm")
        keys.append("status.ec")
    else:
        keys.append("status.ec_none")
    return Composed("status", keys, facts)
