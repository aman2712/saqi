"""Make the demo chat's images and record the meter reader's REAL output on them.

    python scripts/make_demo_assets.py          # needs ANTHROPIC_API_KEY (or a warm cache)

What it does
1. Renders one synthetic farm bulk meter (Woltman style, same face every day) at 8 daily
   readings, plus one glare-ruined photo and one EC pen photo. It uses the same drawing code
   as eval/synthetic/generate.py. These are our own synthetic images, never Toloka or
   Hangzhou photos.
2. Runs the real meter reader (saqi.meter_reader, cached on disk) on every meter photo.
3. Runs the real validation rules (saqi.validation with saqi.farm_state) in the order the
   farm would send the photos: first reading confirmed, then daily readings.
4. Writes site/assets/demo/*.png and site/data/demo_readings.json.

The demo page computes every water figure from these readings with the JS engine. Nothing in
the JSON is typed by hand except the scenario inputs (the meter's true values, the farm
profile and the EC pen value), which are labelled as such.

This needs the API (or the local cache), so it does not run in CI. Its outputs are committed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.synthetic.generate import H, W, _dust, _font, _render_bulk_meter, _sand  # noqa: E402
from saqi.env import load_dotenv  # noqa: E402
from saqi.farm_state import FarmMeterState  # noqa: E402
from saqi.meter_reader import PROMPT_VERSION, ClaudeMeterReader  # noqa: E402
from saqi.validation import validate_reading  # noqa: E402

OUT_IMG = ROOT / "site" / "assets" / "demo"
OUT_JSON = ROOT / "site" / "data" / "demo_readings.json"
FIXTURE = ROOT / "tests" / "fixtures" / "open_meteo_sample.json"
SEED = 2026  # one meter face for the whole week

# Scenario inputs (chosen, not measured): the meter's true value on each morning.
# Daily differences are the water pumped the day before.
TRUE_READINGS = [
    "0048312",
    "0048384",
    "0048479",
    "0048577",
    "0048670",
    "0048755",
    "0048832",
    "0048906",
]
EFFECTS = ["dust", None, "sand", "dust", None, "dust", None, "sand"]
FARM = {
    "name": "Demo farm (fictional)",
    "crop": "date_palm",
    "palms": 200,
    "spacing": 8.0,
    "irrigation": "drip",
    "pump_flow": 15.0,
    "location": "Mezaira'a, Liwa",
    "ec_pen_value_dsm": 6.0,  # value shown on the synthetic EC pen photo
}


def render_meter(reading: str, effect: str | None) -> Image.Image:
    img, box = _render_bulk_meter(np.random.default_rng(SEED), reading)
    fx = np.random.default_rng([SEED, int(reading)])
    if effect == "dust":
        img = _dust(img, fx)
    elif effect == "sand":
        img = _sand(img, fx, box)
    return img


def render_glare(reading: str) -> Image.Image:
    """Same meter, with a burnt-out sun reflection right across the digit wheels."""
    img, (x0, y0, x1, y1) = _render_bulk_meter(np.random.default_rng(SEED), reading)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    gx, gy = (x0 + x1) / 2 + 20, (y0 + y1) / 2
    mask = np.exp(-(((xx - gx) / 150) ** 2 + ((yy - gy) / 45) ** 2))
    arr = np.asarray(img, np.float32)
    arr = arr * (1 - 0.97 * mask[..., None]) + 255 * 0.97 * mask[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def render_ec_pen(value_dsm: float) -> Image.Image:
    """A pocket EC tester dipped in a cup, LCD showing the value in mS/cm (= dS/m)."""
    img = Image.new("RGB", (W, H), (214, 196, 160))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        (250, 330, 390, 470), radius=18, fill=(230, 235, 238), outline=(150, 160, 165), width=3
    )  # cup
    d.rectangle((262, 380, 378, 462), fill=(170, 190, 200))  # water
    d.rounded_rectangle((270, 40, 370, 400), radius=28, fill=(40, 70, 90))  # pen body
    d.rectangle((285, 90, 355, 170), fill=(190, 205, 170))  # LCD
    d.text((320, 118), f"{value_dsm:.2f}", fill=(20, 20, 20), font=_font(30), anchor="mm")
    d.text((320, 152), "mS/cm", fill=(20, 20, 20), font=_font(14), anchor="mm")
    d.text((320, 205), "EC TESTER", fill=(230, 230, 230), font=_font(14), anchor="mm")
    for i, label in enumerate(("ON", "CAL")):
        d.ellipse(
            (290 + i * 45, 240, 315 + i * 45, 265), fill=(200, 60, 50) if i == 0 else (90, 110, 120)
        )
        d.text((302 + i * 45, 280), label, fill=(230, 230, 230), font=_font(11), anchor="mm")
    return img


def reader_record(reader: ClaudeMeterReader, path: Path) -> dict:
    call = reader.read(path)
    r = call.reading
    return {
        "value": r.value,
        "raw_digits": r.raw_digits,
        "confidence": r.confidence,
        "issues": list(r.issues),
        "needs_retake": r.needs_retake,
        "retake_reason": r.retake_reason,
        "cached": call.cached,
        "latency_s": round(call.latency_s, 2),
        "cost_usd": round(call.cost_usd, 5),
    }


def main() -> int:
    load_dotenv()
    OUT_IMG.mkdir(parents=True, exist_ok=True)
    reader = ClaudeMeterReader()

    images = []
    for day, (reading, effect) in enumerate(zip(TRUE_READINGS, EFFECTS, strict=True)):
        name = f"meter_day{day}.png"
        render_meter(reading, effect).save(OUT_IMG / name)
        images.append({"file": name, "day": day, "true_reading": reading, "effect": effect})
    render_glare(TRUE_READINGS[2]).save(OUT_IMG / "meter_glare.png")
    render_ec_pen(FARM["ec_pen_value_dsm"]).save(OUT_IMG / "ec_pen.png")

    # Real reader output on every meter photo
    for img in images:
        img["reader"] = reader_record(reader, OUT_IMG / img["file"])
    glare = {
        "file": "meter_glare.png",
        "day": 2,
        "true_reading": TRUE_READINGS[2],
        "effect": "heavy_glare",
        "reader": reader_record(reader, OUT_IMG / "meter_glare.png"),
    }

    # Real validation, in the order the farm sends photos
    state = FarmMeterState(farm_id="demo", pump_flow_m3_per_h=FARM["pump_flow"])
    from saqi.meter_reader import MeterReading

    def validate(rec: dict) -> dict:
        reading = MeterReading(
            **{
                k: rec["reader"][k]
                for k in (
                    "value",
                    "raw_digits",
                    "confidence",
                    "issues",
                    "needs_retake",
                    "retake_reason",
                )
            }
        )
        res = validate_reading(reading, state=state)
        return {
            "passed": res.passed,
            "needs_confirmation": res.needs_confirmation,
            "confirmation_message": res.confirmation_message,
            "needs_retake": res.reading.needs_retake,
            "reasons": res.reasons,
            "reason_codes": res.reason_codes,
            "pumped_m3": res.pumped_m3,
        }

    sequence = []
    for img in images:
        if img["day"] == 2:  # the glare photo arrives first that morning
            glare["validation"] = validate(glare)
            sequence.append("meter_glare.png")
        img["validation"] = validate(img)
        v = img["validation"]
        if v["needs_confirmation"]:
            # The demo farm replies YES to the first reading.
            state = state.confirm(img["reader"]["raw_digits"], img["reader"]["value"])
        elif v["passed"]:
            state = state.accept(img["reader"]["value"])
        sequence.append(img["file"])

    fixture = json.loads(FIXTURE.read_text())
    et0 = [
        {"date": t, "et0_mm": v}
        for t, v in zip(
            fixture["daily"]["time"], fixture["daily"]["et0_fao_evapotranspiration"], strict=True
        )
    ]

    out = {
        "generated_by": "scripts/make_demo_assets.py",
        "reader": {
            "model": reader.model,
            "effort": reader.effort,
            "prompt_version": PROMPT_VERSION,
        },
        "farm": FARM,
        "et0": {
            "source": "Open-Meteo forecast for Mezaira'a saved on 2026-12-07 "
            "(tests/fixtures/open_meteo_sample.json)",
            "days": et0,
        },
        "photos": images,
        "glare_photo": glare,
        "ec_pen_photo": {
            "file": "ec_pen.png",
            "value_dsm": FARM["ec_pen_value_dsm"],
            "note": "The EC-photo reader is planned, not built. The value is the "
            "one drawn on this synthetic image.",
        },
        "send_order": sequence,
    }
    OUT_JSON.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    total = sum(i["reader"]["cost_usd"] for i in images if not i["reader"]["cached"])
    total += 0 if glare["reader"]["cached"] else glare["reader"]["cost_usd"]
    print(f"Wrote {OUT_JSON} and {len(images) + 2} images; new API cost ${total:.3f}")
    for i in [*images, glare]:
        r, v = i["reader"], i["validation"]
        ok = r["raw_digits"] == i["true_reading"]
        print(
            f"{i['file']:18} true {i['true_reading']} read {r['raw_digits']} conf "
            f"{r['confidence']:.2f} correct={ok} passed={v['passed']} "
            f"confirm={v['needs_confirmation']} retake={v['needs_retake']} "
            f"pumped={v['pumped_m3']} {v['reason_codes']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
