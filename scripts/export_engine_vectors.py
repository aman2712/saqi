"""Export engine data and parity test vectors for the website.

    python scripts/export_engine_vectors.py

Writes:
- site/data/crops.json      crops.yaml as JSON (the site's only copy of the crop constants)
- site/data/defaults.json   efficiencies, leaching methods, ECe/ECw factor, locations
- site/test-vectors.json    inputs and the Python engine's outputs for 50+ cases

The Python engine (saqi/water_need.py) is the reference. site/tests/parity.test.mjs checks
that the JavaScript port in site/js/engine.js matches every vector to 1e-9.
"""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from saqi.config import DATA_DIR, get_crop, load_defaults  # noqa: E402
from saqi.water_need import WaterNeedInput, compute_water_need  # noqa: E402

SITE = ROOT / "site"

# Towns in and near the Liwa Crescent (approximate town centres, for weather lookups only).
LOCATIONS = [
    {"name": "Mezaira'a, Liwa", "latitude": 23.145298, "longitude": 53.798073},
    {"name": "Hamim, Liwa", "latitude": 22.97, "longitude": 54.30},
    {"name": "Madinat Zayed", "latitude": 23.68, "longitude": 53.70},
    {"name": "Ghayathi", "latitude": 23.835, "longitude": 52.805},
]

NUMERIC_FIELDS = [
    "kc",
    "etc_mm",
    "area_m2",
    "net_litres",
    "efficiency",
    "lr_applied",
    "gross_litres",
    "gross_m3",
    "expected_yield_percent",
    "ece_estimated",
    "over_irrigation",
    "run_time_hours",
    "pumped_run_time_hours",
]


def export_data() -> None:
    raw = yaml.safe_load((DATA_DIR / "crops.yaml").read_text(encoding="utf-8"))["crops"]
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    (SITE / "data" / "crops.json").write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n")
    d = load_defaults()
    defaults = {
        "location": d.location.model_dump(),
        "palm_spacing_m": d.palm_spacing_m,
        "irrigation_methods": {k: v.model_dump() for k, v in d.irrigation_methods.items()},
        "ece_from_ecw_factor": d.ece_from_ecw_factor,
        "min_confidence": d.min_confidence,
        "open_meteo_base_url": d.open_meteo_base_url,
        "locations": LOCATIONS,
    }
    (SITE / "data" / "defaults.json").write_text(json.dumps(defaults, indent=2) + "\n")


def cases() -> list[dict]:
    """Varied inputs, including edge cases. Every crop, stage and irrigation type appears."""
    out: list[dict] = []
    crops = ["date_palm", "tomato", "cucumber", "rhodes_grass"]
    irrigations = ["drip", "bubbler", "flood"]
    ecws = [None, 0.0, 1.2, 3.0, 6.0, 9.99, 10.0, 25.0]
    # Full grid on the main crop, sampled grid on the others.
    for irr, ecw in itertools.product(irrigations, ecws):
        out.append(
            {
                "crop": "date_palm",
                "irrigation": irr,
                "ecw": ecw,
                "palms": 200,
                "spacing": 8.0,
                "et0": 3.42,
                "pumped": 41.0,
                "pump_flow": 15.0,
            }
        )
    for crop, stage, irr in itertools.product(crops[1:], ["ini", "mid", "end"], irrigations):
        out.append(
            {
                "crop": crop,
                "stage": stage,
                "irrigation": irr,
                "ecw": 2.5,
                "area": 5000.0,
                "et0": 6.1,
                "pumped": 25.0,
                "pump_flow": 8.0,
            }
        )
    out += [
        # summer extremes, tiny and huge farms, no pumping data, no pump flow
        {
            "crop": "date_palm",
            "irrigation": "flood",
            "ecw": 4.0,
            "palms": 1,
            "spacing": 8.0,
            "et0": 12.5,
            "pumped": 3.0,
            "pump_flow": 1.0,
        },
        {
            "crop": "date_palm",
            "irrigation": "drip",
            "ecw": 2.0,
            "palms": 5000,
            "spacing": 7.5,
            "et0": 9.87,
            "pumped": 2500.0,
            "pump_flow": 120.0,
        },
        {
            "crop": "date_palm",
            "irrigation": "bubbler",
            "ecw": 6.0,
            "palms": 150,
            "spacing": 9.0,
            "et0": 4.71,
        },
        {
            "crop": "date_palm",
            "irrigation": "drip",
            "palms": 120,
            "spacing": 8.0,
            "et0": 0.1,
            "pumped": 0.0,
            "pump_flow": 10.0,
        },
        {"crop": "tomato", "irrigation": "drip", "ecw": 31.0, "area": 1000.0, "et0": 5.0},
        {
            "crop": "cucumber",
            "irrigation": "flood",
            "ecw": 12.4999,
            "area": 800.0,
            "et0": 5.0,
            "pumped": 10.0,
            "pump_flow": 5.0,
        },
        {
            "crop": "date_palm",
            "irrigation": "drip",
            "ecw": 63.0,
            "area": 10000.0,
            "et0": 7.0,
            "pumped": 900.0,
            "pump_flow": 30.0,
        },
        {"crop": "date_palm", "irrigation": "drip", "ecw": 64.1, "area": 10000.0, "et0": 7.0},
        {
            "crop": "rhodes_grass",
            "irrigation": "flood",
            "ecw": 8.0,
            "area": 20000.0,
            "et0": 8.3,
            "pumped": 400.0,
            "pump_flow": 40.0,
        },
        {
            "crop": "date_palm",
            "irrigation": "drip",
            "ecw": 6.0,
            "palms": 200,
            "spacing": 8.0,
            "et0": 3.42,
            "pumped": 51.0,
            "pump_flow": 15.0,
            "stage": "ini",
        },
        # errors the engine must reject
        {"crop": "date_palm", "irrigation": "drip", "palms": 200, "spacing": 8.0, "et0": -1.0},
        {"crop": "date_palm", "irrigation": "drip", "area": 0.0, "et0": 3.0},
        {"crop": "date_palm", "irrigation": "drip", "ecw": -0.5, "area": 100.0, "et0": 3.0},
        {"crop": "date_palm", "irrigation": "drip", "area": 100.0, "et0": 3.0, "pump_flow": 0.0},
        {"crop": "date_palm", "irrigation": "drip", "area": 100.0, "et0": 0.0, "pumped": 5.0},
        {"crop": "date_palm", "irrigation": "drip", "et0": 3.0},
    ]
    return out


def run_case(c: dict) -> dict:
    try:
        r = compute_water_need(
            WaterNeedInput(
                crop=get_crop(c["crop"]),
                et0_mm=c["et0"],
                et0_source="vector",
                irrigation=c["irrigation"],
                ecw_ds_m=c.get("ecw"),
                area_m2=c.get("area"),
                palms=c.get("palms"),
                spacing_m=c.get("spacing"),
                stage=c.get("stage", "mid"),
                pumped_m3=c.get("pumped"),
                pump_flow_m3_per_h=c.get("pump_flow"),
            )
        )
    except ValueError as e:
        return {"error": str(e)}
    out = {k: getattr(r, k) for k in NUMERIC_FIELDS}
    out["leaching_status"] = r.leaching.status if r.leaching else None
    out["lr"] = r.leaching.lr if r.leaching else None
    out["kc_verified"] = r.kc_verified
    return out


def main() -> int:
    export_data()
    vectors = [{"input": c, "expected": run_case(c)} for c in cases()]
    (SITE / "test-vectors.json").write_text(
        json.dumps(
            {
                "generated_by": "scripts/export_engine_vectors.py",
                "reference": "saqi/water_need.py",
                "vectors": vectors,
            },
            indent=1,
        )
        + "\n"
    )
    n_err = sum("error" in v["expected"] for v in vectors)
    print(
        f"Wrote site/data/crops.json, site/data/defaults.json and {len(vectors)} vectors "
        f"({n_err} error cases) to site/test-vectors.json"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
