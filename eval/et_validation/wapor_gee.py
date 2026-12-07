"""Export FAO WaPOR v3 actual and reference ET for Liwa date-palm farms (Google Earth Engine).

    pip install earthengine-api        # or: uv sync --extra gee
    earthengine authenticate
    python eval/et_validation/wapor_gee.py --project YOUR_GCP_PROJECT \
        --start 2023-01-01 --end 2025-12-31

Writes data/et_validation/wapor_farms.csv (gitignored): one row per farm and dekad, with
columns farm_id, start_date, end_date, aeti_mm_day, ret_mm_day, level, n_pixels.

NOT YET RUN: no Earth Engine access was available when this was written. On the first run,
check the printed band names, scale factors and units, and fix the constants below if needed.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FARMS = ROOT / "eval" / "et_validation" / "farms.geojson"
OUT = ROOT / "data" / "et_validation" / "wapor_farms.csv"

# Asset IDs as given in the task. TODO: confirm in the Earth Engine catalog on the first run.
AETI_L2 = "projects/UNFAO/wapor/v3/L2-AETI-D"  # 100 m, dekadal
AETI_L1 = "projects/UNFAO/wapor/v3/L1-AETI-D"  # 300 m, dekadal (fallback if L2 misses Liwa)
RET = "projects/UNFAO/wapor/v3/L1-RET-D"  # reference ET, dekadal
# WaPOR stores scaled integers. TODO: confirm the scale factor (assumed 0.1) and the unit
# (assumed mm/day, averaged over the dekad) from the image properties printed below.
DEFAULT_SCALE = 0.1
# Keep only tree-covered pixels, so sand between blocks does not dilute the farm average.
WORLDCOVER = "ESA/WorldCover/v200"
TREE_CLASS = 10


def _farms(ee):  # noqa: ANN001 - ee is the earthengine module
    gj = json.loads(FARMS.read_text())
    return [(f["properties"]["id"], ee.Geometry(f["geometry"])) for f in gj["features"]]


def _scale(img) -> float:  # noqa: ANN001
    props = img.toDictionary().getInfo()
    for key in ("scale_factor", "scale", "SCALE_FACTOR"):
        if key in props:
            return float(props[key])
    return DEFAULT_SCALE


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="Google Cloud project registered for EE")
    ap.add_argument("--start", default="2023-01-01")
    ap.add_argument("--end", default="2025-12-31")
    ap.add_argument("--level", choices=["L2", "L1"], default="L2")
    args = ap.parse_args(argv)

    import ee  # imported here so the rest of the repo does not need earthengine-api

    ee.Initialize(project=args.project)
    aeti = ee.ImageCollection(AETI_L2 if args.level == "L2" else AETI_L1).filterDate(
        args.start, args.end
    )
    ret = ee.ImageCollection(RET).filterDate(args.start, args.end)
    first = aeti.first()
    print("AETI band names:", first.bandNames().getInfo())
    print("AETI properties:", first.toDictionary().getInfo())
    print("RET properties:", ret.first().toDictionary().getInfo())
    s_aeti, s_ret = _scale(first), _scale(ret.first())
    print(f"Using scale factors AETI={s_aeti}, RET={s_ret}")

    trees = ee.Image(ee.ImageCollection(WORLDCOVER).first()).eq(TREE_CLASS)
    n_aeti = aeti.size().getInfo()
    if n_aeti == 0:
        raise SystemExit(f"No {args.level} AETI images for this period. Try --level L1.")

    aeti_list = aeti.toList(n_aeti)
    rows = []
    for farm_id, geom in _farms(ee):
        for i in range(n_aeti):
            img = ee.Image(aeti_list.get(i))
            start = ee.Date(img.get("system:time_start"))
            end = ee.Date(img.get("system:time_end"))
            r_img = ret.filterDate(start, end).mean()
            masked = img.multiply(s_aeti).updateMask(trees)
            stats = masked.reduceRegion(
                ee.Reducer.mean().combine(ee.Reducer.count(), sharedInputs=True),
                geom,
                scale=100 if args.level == "L2" else 300,
            ).getInfo()
            r_val = r_img.multiply(s_ret).reduceRegion(ee.Reducer.mean(), geom, scale=300).getInfo()
            band = next(iter(img.bandNames().getInfo()))
            rows.append(
                {
                    "farm_id": farm_id,
                    "start_date": start.format("YYYY-MM-dd").getInfo(),
                    "end_date": end.format("YYYY-MM-dd").getInfo(),
                    "aeti_mm_day": stats.get(f"{band}_mean"),
                    "ret_mm_day": next(iter(r_val.values()), None),
                    "level": args.level,
                    "n_pixels": stats.get(f"{band}_count"),
                }
            )
        print(f"{farm_id}: {n_aeti} dekads")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows to {OUT}. Next: python eval/et_validation/compare.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
