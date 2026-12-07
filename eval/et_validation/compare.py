"""Compare the engine's FAO-56 crop need with WaPOR satellite ET for Liwa date palms.

    python eval/et_validation/compare.py     # after wapor_gee.py has written its CSV

Inputs: data/et_validation/wapor_farms.csv (from wapor_gee.py), plus Open-Meteo historical
ET0 (archive API, no key) for each farm centroid, cached in data/et_validation/.
Outputs: eval/results/et_validation.md, eval/results/et_validation.json and PNG plots.

Comparisons per dekad:
1. FAO-56 crop need (Kc_mid x Open-Meteo ET0) vs WaPOR actual ET (AETI).
2. Open-Meteo ET0 vs WaPOR reference ET (RET), same location.
3. Effective Kc by calendar month = sum(AETI) / sum(ET0), compared with crops.yaml.

Caveat: satellite ET is water the crop CONSUMED (evaporation plus transpiration). It is not
water PUMPED. Pumped water also covers leaching, losses and over-irrigation.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from saqi.config import get_crop  # noqa: E402

WAPOR_CSV = ROOT / "data" / "et_validation" / "wapor_farms.csv"
FARMS = ROOT / "eval" / "et_validation" / "farms.geojson"
CACHE = ROOT / "data" / "et_validation" / "open_meteo"
RESULTS = ROOT / "eval" / "results"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"


def centroid(coords: list[list[float]]) -> tuple[float, float]:
    ring = coords[:-1] if coords[0] == coords[-1] else coords
    return (sum(p[1] for p in ring) / len(ring), sum(p[0] for p in ring) / len(ring))


def fetch_daily_et0(lat: float, lon: float, start: str, end: str) -> dict[date, float]:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{lat:.4f}_{lon:.4f}_{start}_{end}.json"
    if f.exists():
        payload = json.loads(f.read_text())
    else:
        r = httpx.get(
            ARCHIVE,
            params={
                "latitude": lat,
                "longitude": lon,
                "start_date": start,
                "end_date": end,
                "daily": "et0_fao_evapotranspiration",
                "timezone": "Asia/Dubai",
            },
            timeout=60,
        )
        r.raise_for_status()
        payload = r.json()
        f.write_text(json.dumps(payload))
    d = payload["daily"]
    return {
        date.fromisoformat(t): float(v)
        for t, v in zip(d["time"], d["et0_fao_evapotranspiration"], strict=True)
        if v is not None
    }


def dekad_mean(daily: dict[date, float], start: date, end_exclusive: date) -> float | None:
    vals = []
    d = start
    while d < end_exclusive:
        if d in daily:
            vals.append(daily[d])
        d += timedelta(days=1)
    return sum(vals) / len(vals) if vals else None


def effective_kc_by_month(rows: list[dict]) -> dict[int, float]:
    """Ratio of sums per calendar month: sum(AETI) / sum(ET0). Rows need month, aeti, et0."""
    num: dict[int, float] = defaultdict(float)
    den: dict[int, float] = defaultdict(float)
    for r in rows:
        if r["aeti"] is None or r["et0"] is None or r["et0"] <= 0:
            continue
        num[r["month"]] += r["aeti"]
        den[r["month"]] += r["et0"]
    return {m: num[m] / den[m] for m in sorted(den) if den[m] > 0}


def bias_rmse(a: list[float], b: list[float]) -> dict[str, float]:
    pairs = [(x, y) for x, y in zip(a, b, strict=True) if x is not None and y is not None]
    if not pairs:
        return {"n": 0}
    diff = [x - y for x, y in pairs]
    return {
        "n": len(pairs),
        "bias_mm_day": sum(diff) / len(diff),
        "rmse_mm_day": (sum(d * d for d in diff) / len(diff)) ** 0.5,
        "mean_a": sum(x for x, _ in pairs) / len(pairs),
        "mean_b": sum(y for _, y in pairs) / len(pairs),
    }


def _row(label: str, m: dict) -> str:
    keys = ("mean_a", "mean_b", "bias_mm_day", "rmse_mm_day")
    return f"| {label} | {m.get('n')} | " + " | ".join(f"{m.get(k, 0):.2f}" for k in keys) + " |"


def main() -> int:
    if not WAPOR_CSV.is_file():
        print(
            f"{WAPOR_CSV} not found. Run eval/et_validation/wapor_gee.py first "
            "(see eval/et_validation/README_GEE.md)."
        )
        return 1
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    kc_mid, _ = get_crop("date_palm").kc.for_stage("mid")
    farms = {
        f["properties"]["id"]: centroid(f["geometry"]["coordinates"][0])
        for f in json.loads(FARMS.read_text())["features"]
    }
    with open(WAPOR_CSV, encoding="utf-8") as f:
        wapor = list(csv.DictReader(f))
    start = min(r["start_date"] for r in wapor)
    end = max(r["end_date"] for r in wapor)

    rows = []
    for r in wapor:
        lat, lon = farms[r["farm_id"]]
        daily = fetch_daily_et0(lat, lon, start, end)
        s, e = date.fromisoformat(r["start_date"]), date.fromisoformat(r["end_date"])
        et0 = dekad_mean(daily, s, e)
        aeti = float(r["aeti_mm_day"]) if r["aeti_mm_day"] not in ("", "None") else None
        ret = float(r["ret_mm_day"]) if r["ret_mm_day"] not in ("", "None") else None
        rows.append(
            {
                "farm": r["farm_id"],
                "start": s,
                "month": s.month,
                "et0": et0,
                "aeti": aeti,
                "ret": ret,
                "fao56": None if et0 is None else kc_mid * et0,
            }
        )

    res = {
        "fao56_vs_wapor_aeti": bias_rmse([r["fao56"] for r in rows], [r["aeti"] for r in rows]),
        "openmeteo_et0_vs_wapor_ret": bias_rmse([r["et0"] for r in rows], [r["ret"] for r in rows]),
        "effective_kc_by_month_openmeteo_et0": effective_kc_by_month(rows),
        "effective_kc_by_month_wapor_ret": effective_kc_by_month(
            [{**r, "et0": r["ret"]} for r in rows]
        ),
        "kc_mid_fao56": kc_mid,
        "period": [start, end],
        "farms": list(farms),
    }

    RESULTS.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 4))
    for farm in farms:
        fr = sorted((r for r in rows if r["farm"] == farm), key=lambda r: r["start"])
        ax.plot([r["start"] for r in fr], [r["aeti"] for r in fr], lw=0.8, alpha=0.6)
    avg = defaultdict(list)
    for r in rows:
        if r["fao56"] is not None:
            avg[r["start"]].append(r["fao56"])
    xs = sorted(avg)
    ax.plot(xs, [sum(avg[x]) / len(avg[x]) for x in xs], "k-", lw=2, label="FAO-56 Kc x ET0")
    ax.set_ylabel("mm/day")
    ax.set_title("WaPOR actual ET per farm (thin lines) vs FAO-56 crop need (black)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS / "et_validation_timeseries.png", dpi=120)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4))
    for key, label in (
        ("effective_kc_by_month_openmeteo_et0", "AETI / Open-Meteo ET0"),
        ("effective_kc_by_month_wapor_ret", "AETI / WaPOR RET"),
    ):
        kc = res[key]
        ax.plot(list(kc), list(kc.values()), "o-", label=label)
    ax.axhline(kc_mid, color="k", ls="--", label=f"FAO-56 Kc mid = {kc_mid}")
    ax.set_xlabel("month")
    ax.set_ylabel("effective Kc")
    ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS / "et_validation_kc.png", dpi=120)
    plt.close(fig)

    (RESULTS / "et_validation.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    a, b = res["fao56_vs_wapor_aeti"], res["openmeteo_et0_vs_wapor_ret"]
    md = [
        "# Engine check against WaPOR satellite ET",
        "",
        "Satellite ET is water the palms **consumed**, not water **pumped**.",
        "",
        f"Period {start} to {end}; farms {', '.join(farms)}.",
        "",
        "| Comparison | n dekads | Mean A (mm/day) | Mean B (mm/day) | Bias A−B | RMSE |",
        "|---|---|---|---|---|---|",
        _row("A = FAO-56 Kc×ET0, B = WaPOR AETI", a),
        _row("A = Open-Meteo ET0, B = WaPOR RET", b),
        "",
        "Effective Kc by month (AETI / ET0):",
        "",
        "| Month | "
        + " | ".join(str(m) for m in res["effective_kc_by_month_openmeteo_et0"])
        + " |",
        "|---|" + "---|" * len(res["effective_kc_by_month_openmeteo_et0"]),
        "| vs Open-Meteo ET0 | "
        + " | ".join(f"{v:.2f}" for v in res["effective_kc_by_month_openmeteo_et0"].values())
        + " |",
        "",
        f"FAO-56 Kc mid for date palm: {kc_mid}.",
        "",
        "![time series](et_validation_timeseries.png)",
        "![effective Kc](et_validation_kc.png)",
        "",
    ]
    (RESULTS / "et_validation.md").write_text("\n".join(md))
    print("Wrote eval/results/et_validation.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
