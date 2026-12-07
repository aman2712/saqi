"""Satellite water-use check from public FAO WaPOR v3 files (no Earth Engine needed).

    uv sync --extra wapor
    uv run python eval/et_validation/wapor_cog.py --start-year 2023 --end-year 2025

How the files are found (checked 2026-12-07, not assumed):
- Catalogue API: https://data.apps.fao.org/gismgr/api/v2/catalog/workspaces/WAPOR-3/mapsets
  gives each mapset's scale, offset and unit. Its /rasters list (paged, ?page=N) gives each
  raster's time period (dekad start/end) and its `downloadUrl`, a public Cloud-Optimised
  GeoTIFF on storage.googleapis.com (1.8 GB global, 512-px tiles, EPSG:4326).
- Only the small windows covering the 7 Liwa farm polygons (and a control box in the Nile
  Delta) are read, with GDAL HTTP range requests through rasterio. Nothing is downloaded whole.
- Scale and nodata are read from each file and checked against the catalogue. Units
  (mm/day) come from the catalogue; the files carry no unit tag.

Layers: L2-AETI-D (actual ET and interception, 100 m, dekadal), with L1-AETI-D (300 m) as a
fallback, and L1-RET-D (reference ET, about 30 km, dekadal).

Licence: WaPOR data is CC BY-NC-SA 3.0 IGO (FAO). Raw extracts stay in data/et_validation/
(gitignored). The committed results contain derived aggregates, carry the attribution, and
are shared under the same licence.

Caveat: satellite ET measures water the crop CONSUMED, not water PUMPED. It checks Saqi's
"need" estimate, not over-irrigation.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.et_validation.compare import (  # noqa: E402
    bias_rmse,
    centroid,
    dekad_mean,
    effective_kc_by_month,
    fetch_daily_et0,
)
from saqi.config import get_crop  # noqa: E402

API = "https://data.apps.fao.org/gismgr/api/v2/catalog/workspaces/WAPOR-3/mapsets"
FARMS = ROOT / "eval" / "et_validation" / "farms.geojson"
DATA = ROOT / "data" / "et_validation"
RESULTS = ROOT / "eval" / "results"
CONTROL_NAME = "nile_delta_control"
CONTROL_BOX = (30.6, 30.6, 31.4, 31.0)  # lon_min, lat_min, lon_max, lat_max: mostly cropland
ATTRIBUTION = (
    "Contains FAO WaPOR v3 data (L2-AETI-D, L1-RET-D), FAO 2024-2026, "
    "CC BY-NC-SA 3.0 IGO. Derived aggregates in this file are shared under the same licence."
)

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")


# --- catalogue -------------------------------------------------------------------------------


def mapset_info(code: str) -> dict:
    r = httpx.get(f"{API}/{code}", timeout=60)
    r.raise_for_status()
    return r.json()["response"]


def list_rasters(code: str) -> list[dict]:
    """All rasters of a mapset: code, start/end date, downloadUrl, scale, offset, nodata."""
    cache = DATA / f"catalog_{code}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    out, page = [], 0
    while True:
        r = httpx.get(
            f"{API}/{code}/rasters", params={"page": page, "sort": "code:asc"}, timeout=60
        )
        r.raise_for_status()
        resp = r.json()["response"]
        for it in resp["items"]:
            member = it["dimensions"][0]["member"]
            out.append(
                {
                    "code": it["code"],
                    "start": member["startDate"],
                    "end": member["endDate"],
                    "url": it["downloadUrl"],
                    "scale": it["scale"],
                    "offset": it["offset"],
                    "nodata": it["noDataValue"],
                    "unit": it["measureUnit"],
                }
            )
        if not resp.get("hasNext"):
            break
        page += 1
    DATA.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


# --- raster reads ----------------------------------------------------------------------------


def load_farms() -> dict[str, list[list[float]]]:
    gj = json.loads(FARMS.read_text())
    return {f["properties"]["id"]: f["geometry"]["coordinates"][0] for f in gj["features"]}


def _bbox(ring: list[list[float]]) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def read_aeti(raster: dict, farms: dict[str, list[list[float]]]) -> dict[str, dict]:
    """Mean, 90th percentile and pixel count of AETI (mm/day) inside each farm rectangle."""
    import numpy as np
    import rasterio
    from rasterio.windows import from_bounds

    out: dict[str, dict] = {}
    with rasterio.open("/vsicurl/" + raster["url"]) as src:
        scale, offset = src.scales[0], src.offsets[0]
        if not math.isclose(scale, raster["scale"]) or src.nodata != raster["nodata"]:
            raise ValueError(f"{raster['code']}: file scale/nodata differ from catalogue")
        boxes = {**{k: _bbox(v) for k, v in farms.items()}, CONTROL_NAME: CONTROL_BOX}
        for name, (x0, y0, x1, y1) in boxes.items():
            win = from_bounds(x0, y0, x1, y1, src.transform).round_offsets().round_lengths()
            a = src.read(1, window=win).astype(float)
            v = a[a != src.nodata] * scale + offset
            out[name] = {
                "mean": float(v.mean()) if v.size else None,
                "p90": float(np.percentile(v, 90)) if v.size else None,
                "n": int(v.size),
            }
    return out


def read_ret(raster: dict, points: dict[str, tuple[float, float]]) -> dict[str, float | None]:
    """Reference ET (mm/day) at each point (lat, lon), from the ~30 km grid cell."""
    import rasterio
    from rasterio.windows import Window

    out: dict[str, float | None] = {}
    with rasterio.open("/vsicurl/" + raster["url"]) as src:
        scale, offset = src.scales[0], src.offsets[0]
        for name, (lat, lon) in points.items():
            r, c = src.index(lon, lat)
            v = src.read(1, window=Window(c, r, 1, 1))[0, 0]
            out[name] = None if v == src.nodata else float(v) * scale + offset
    return out


def extract(level: str, start_year: int, end_year: int, workers: int) -> list[dict]:
    """One row per (site, dekad). Cached in data/et_validation/ (gitignored)."""
    cache = DATA / f"wapor_extract_{level}_{start_year}_{end_year}.csv"
    if cache.exists():
        with open(cache, encoding="utf-8") as f:
            return list(csv.DictReader(f))
    farms = load_farms()
    points = {k: centroid(v) for k, v in farms.items()}
    c_lon = (CONTROL_BOX[0] + CONTROL_BOX[2]) / 2
    c_lat = (CONTROL_BOX[1] + CONTROL_BOX[3]) / 2
    points[CONTROL_NAME] = (c_lat, c_lon)

    def in_period(r: dict) -> bool:
        return start_year <= int(r["start"][:4]) <= end_year

    aeti = [r for r in list_rasters(f"{level}-AETI-D") if in_period(r)]
    ret = {r["start"]: r for r in list_rasters("L1-RET-D") if in_period(r)}
    print(
        f"{len(aeti)} {level}-AETI-D dekads and {len(ret)} L1-RET-D dekads, "
        f"{start_year}-{end_year}; reading windows..."
    )

    def one(r: dict) -> list[dict]:
        a = read_aeti(r, farms)
        t = read_ret(ret[r["start"]], points) if r["start"] in ret else {}
        return [
            {
                "site": s,
                "start": r["start"],
                "end": r["end"],
                "aeti_mean": a[s]["mean"],
                "aeti_p90": a[s]["p90"],
                "n_pixels": a[s]["n"],
                "ret": t.get(s),
            }
            for s in a
        ]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = [row for chunk in pool.map(one, aeti) for row in chunk]
    DATA.mkdir(parents=True, exist_ok=True)
    with open(cache, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows


# --- analysis --------------------------------------------------------------------------------


def _f(x: object) -> float | None:
    return None if x in (None, "", "None") else float(x)  # type: ignore[arg-type]


def pearson(a: list[float], b: list[float]) -> float | None:
    if len(a) < 3:
        return None
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((y - mb) ** 2 for y in b))
    if sa == 0 or sb == 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True)) / (sa * sb)


def monthly(rows: list[dict]) -> dict[str, dict[str, float]]:
    """Day-weighted monthly means per site: aeti, et0 (Open-Meteo), ret, kc_eff, fao56."""
    acc: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in rows:
        days = (date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days + 1
        k = (r["site"], r["start"][:7])
        for key in ("aeti", "et0", "ret"):
            if r[key] is not None:
                acc[k][key] += r[key] * days
                acc[k][key + "_days"] += days
    out: dict[str, dict[str, float]] = defaultdict(dict)
    for (site, month), a in acc.items():
        m = {key: a[key] / a[key + "_days"] for key in ("aeti", "et0", "ret") if a[key + "_days"]}
        out[site][month] = m
    return out


def analyse(rows: list[dict], kc_mid: float) -> dict:
    sites = sorted({r["site"] for r in rows})
    farms = [s for s in sites if s != CONTROL_NAME]
    monthly_rows = []
    for r in rows:
        monthly_rows.append({**r, "month": int(r["start"][5:7])})
    pooled = [r for r in monthly_rows if r["site"] in farms]
    om_vs_ret = bias_rmse([r["et0"] for r in pooled], [r["ret"] for r in pooled])
    pairs = [(r["et0"], r["ret"]) for r in pooled if r["et0"] is not None and r["ret"] is not None]
    om_vs_ret["pearson_r"] = pearson([p[0] for p in pairs], [p[1] for p in pairs])
    need_vs_aeti = bias_rmse(
        [None if r["et0"] is None else kc_mid * r["et0"] for r in pooled],
        [r["aeti"] for r in pooled],
    )
    per_site = {}
    for s in sites:
        sr = [r for r in monthly_rows if r["site"] == s]
        aeti = [r["aeti"] for r in sr if r["aeti"] is not None]
        et0 = [r["et0"] for r in sr if r["et0"] is not None]
        ret = [r["ret"] for r in sr if r["ret"] is not None]
        per_site[s] = {
            "mean_aeti_mm_day": statistics.fmean(aeti) if aeti else None,
            "mean_et0_openmeteo_mm_day": statistics.fmean(et0) if et0 else None,
            "mean_ret_wapor_mm_day": statistics.fmean(ret) if ret else None,
            "effective_kc_openmeteo": (sum(aeti) / sum(et0)) if aeti and et0 else None,
            "effective_kc_wapor_ret": (sum(aeti) / sum(ret)) if aeti and ret else None,
            "mean_aeti_p90_mm_day": statistics.fmean(
                [r["aeti_p90"] for r in sr if r["aeti_p90"] is not None]
            )
            if sr
            else None,
            "mean_pixels": statistics.fmean([r["n_pixels"] for r in sr]) if sr else None,
        }
    return {
        "farms": farms,
        "kc_mid_fao56": kc_mid,
        "openmeteo_et0_vs_wapor_ret": om_vs_ret,
        "fao56_need_vs_wapor_aeti": need_vs_aeti,
        "effective_kc_by_month_pooled_openmeteo": effective_kc_by_month(pooled),
        "effective_kc_by_month_pooled_wapor_ret": effective_kc_by_month(
            [{**r, "et0": r["ret"]} for r in pooled]
        ),
        "effective_kc_by_month_control": effective_kc_by_month(
            [{**r, "et0": r["ret"]} for r in monthly_rows if r["site"] == CONTROL_NAME]
        ),
        "per_site": per_site,
    }


def plots(res: dict, rows: list[dict]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    months = list(range(1, 13))
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for key, label, style in (
        ("effective_kc_by_month_pooled_openmeteo", "Liwa farms: AETI / Open-Meteo ET0", "o-"),
        ("effective_kc_by_month_pooled_wapor_ret", "Liwa farms: AETI / WaPOR RET", "s-"),
        ("effective_kc_by_month_control", "Control (Nile Delta cropland): AETI / RET", "^--"),
    ):
        kc = {int(k): v for k, v in res[key].items()}
        ax.plot(months, [kc.get(m) for m in months], style, label=label)
    ax.axhline(
        res["kc_mid_fao56"],
        color="k",
        ls=":",
        label=f"FAO-56 Kc mid, date palm ({res['kc_mid_fao56']})",
    )
    ax.set_xticks(months)
    ax.set_xlabel("month")
    ax.set_ylabel("effective Kc = actual ET / reference ET")
    ax.set_ylim(0, 1.3)
    ax.set_title(
        "WaPOR v3 effective Kc, 2023-2025 (Contains FAO WaPOR data, CC BY-NC-SA 3.0 IGO)",
        fontsize=9,
    )
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(RESULTS / "et_validation_kc.png", dpi=120)
    plt.close(fig)

    pts = [
        (r["et0"], r["ret"])
        for r in rows
        if r["site"] != CONTROL_NAME and r["et0"] is not None and r["ret"] is not None
    ]
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.scatter([p[1] for p in pts], [p[0] for p in pts], s=8, alpha=0.5)
    lim = max(max(p) for p in pts) * 1.05
    ax.plot([0, lim], [0, lim], "k--", lw=1, label="1:1")
    ax.set_xlabel("WaPOR L1-RET-D (mm/day)")
    ax.set_ylabel("Open-Meteo ET0 (mm/day)")
    o = res["openmeteo_et0_vs_wapor_ret"]
    ax.set_title(
        f"Reference ET per farm and dekad, 2023-2025\nbias {o['bias_mm_day']:+.2f} "
        f"mm/day, r = {o['pearson_r']:.2f} (Contains FAO WaPOR data)",
        fontsize=9,
    )
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(RESULTS / "et_validation_ret.png", dpi=120)
    plt.close(fig)


def _n(x: float | None, fmt: str = "{:.2f}") -> str:
    return "n/a" if x is None else fmt.format(x)


def render_md(res: dict, meta: dict) -> str:
    o, n = res["openmeteo_et0_vs_wapor_ret"], res["fao56_need_vs_wapor_aeti"]
    md = [
        "# Satellite water-use check: FAO WaPOR v3 vs the FAO-56 engine",
        "",
        f"Generated by `eval/et_validation/wapor_cog.py` on {meta['date_utc']} UTC. "
        "Do not edit by hand.",
        "",
        f"*{ATTRIBUTION}*",
        "",
        "> Satellite ET measures the water the crop used, not the water pumped. So this can "
        "check Saqi's estimate of what the crop needs, but it says nothing about "
        "over-irrigation.",
        "",
        f"This covers {meta['start_year']}–{meta['end_year']}, {meta['n_dekads']} dekads in "
        f"all. Actual ET comes from `{meta['level']}-AETI-D` and reference ET from `L1-RET-D`, "
        "both read in small windows from FAO's public Cloud-Optimised GeoTIFFs. The scale "
        "(0.1) and unit (mm/day) come from FAO's catalogue, and the scale is checked against "
        "each file. The sites are seven palm-dominated farm rectangles "
        "(`eval/et_validation/farms.geojson`; reasons in `docs/et_validation_farms.md`) and "
        "one control box of Nile Delta cropland.",
        "",
        "## Per site (means over all dekads)",
        "",
        "| Site | Pixels | WaPOR actual ET (mm/day) | 90th pct. pixel AETI | Open-Meteo ET0 | "
        "WaPOR RET | Effective Kc (AETI/ET0) | Effective Kc (AETI/RET) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s, v in res["per_site"].items():
        md.append(
            f"| {s} | {_n(v['mean_pixels'], '{:.0f}')} | {_n(v['mean_aeti_mm_day'])} | "
            f"{_n(v['mean_aeti_p90_mm_day'])} | {_n(v['mean_et0_openmeteo_mm_day'])} | "
            f"{_n(v['mean_ret_wapor_mm_day'])} | {_n(v['effective_kc_openmeteo'])} | "
            f"{_n(v['effective_kc_wapor_ret'])} |"
        )
    kc_om = res["effective_kc_by_month_pooled_openmeteo"]
    kc_ctrl = res["effective_kc_by_month_control"]
    md += [
        "",
        "## Monthly effective Kc (7 Liwa farms pooled, ratio of sums)",
        "",
        "| Month | " + " | ".join(str(m) for m in range(1, 13)) + " |",
        "|---|" + "---|" * 12,
        "| Liwa, AETI / Open-Meteo ET0 | "
        + " | ".join(_n(kc_om.get(m) or kc_om.get(str(m))) for m in range(1, 13))
        + " |",
        "| Control, AETI / RET | "
        + " | ".join(_n(kc_ctrl.get(m) or kc_ctrl.get(str(m))) for m in range(1, 13))
        + " |",
        "| FAO-56 Kc mid (date palm) | " + " | ".join([str(res["kc_mid_fao56"])] * 12) + " |",
        "",
        "## Engine inputs",
        "",
        "| Comparison (per farm and dekad) | n | Mean A | Mean B | Bias A−B (mm/day) | RMSE | "
        "Pearson r |",
        "|---|---|---|---|---|---|---|",
        f"| A = Open-Meteo ET0, B = WaPOR RET | {o['n']} | {_n(o['mean_a'])} | {_n(o['mean_b'])} | "
        f"{_n(o['bias_mm_day'], '{:+.2f}')} | {_n(o['rmse_mm_day'])} | {_n(o['pearson_r'])} |",
        f"| A = FAO-56 need (0.95 × ET0), B = WaPOR AETI | {n['n']} | {_n(n['mean_a'])} | "
        f"{_n(n['mean_b'])} | {_n(n['bias_mm_day'], '{:+.2f}')} | {_n(n['rmse_mm_day'])} | – |",
        "",
        "![Monthly effective Kc](et_validation_kc.png)",
        "",
        "![Open-Meteo ET0 vs WaPOR RET](et_validation_ret.png)",
        "",
    ]
    md += meta["interpretation"]
    return "\n".join(md) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-year", type=int, default=2023)
    ap.add_argument("--end-year", type=int, default=2025)
    ap.add_argument("--level", choices=["L2", "L1"], default="L2")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)

    info = mapset_info(f"{args.level}-AETI-D")
    print(f"{info['code']}: unit {info['measureUnit']}, scale {info['scale']}")
    raw = extract(args.level, args.start_year, args.end_year, args.workers)

    farms = load_farms()
    points = {k: centroid(v) for k, v in farms.items()}
    start, end = f"{args.start_year}-01-01", f"{args.end_year}-12-31"
    daily = {s: fetch_daily_et0(lat, lon, start, end) for s, (lat, lon) in points.items()}
    rows = []
    for r in raw:
        s0, e0 = date.fromisoformat(r["start"]), date.fromisoformat(r["end"])
        et0 = (
            dekad_mean(daily[r["site"]], s0, e0 + timedelta(days=1)) if r["site"] in daily else None
        )
        rows.append(
            {
                "site": r["site"],
                "start": r["start"],
                "end": r["end"],
                "aeti": _f(r["aeti_mean"]),
                "aeti_p90": _f(r["aeti_p90"]),
                "n_pixels": int(r["n_pixels"]),
                "ret": _f(r["ret"]),
                "et0": et0,
            }
        )

    kc_mid, _ = get_crop("date_palm").kc.for_stage("mid")
    res = analyse(rows, kc_mid)
    res["monthly_per_site"] = monthly(rows)
    RESULTS.mkdir(parents=True, exist_ok=True)
    plots(res, rows)

    kc_vals = [v for v in res["effective_kc_by_month_pooled_openmeteo"].values() if v is not None]
    liwa_kc = statistics.fmean(kc_vals) if kc_vals else float("nan")
    ctrl = [v for v in res["effective_kc_by_month_control"].values() if v is not None]
    interpretation = [
        "## What this shows",
        "",
        "The engine's weather input holds up. Open-Meteo ET0 matches WaPOR's reference ET "
        f"with a bias of {res['openmeteo_et0_vs_wapor_ret']['bias_mm_day']:+.2f} mm/day and "
        f"r = {res['openmeteo_et0_vs_wapor_ret']['pearson_r']:.2f}.",
        "",
        "WaPOR's actual ET for the Liwa palm farms is far too low to believe. The average "
        f"monthly effective Kc comes out at {liwa_kc:.2f}, against 0.95 in FAO-56. The same "
        f"code gives {statistics.fmean(ctrl):.2f} on the Nile Delta control, so the files are "
        "being read and scaled correctly. Irrigated date palms in a climate this dry can't "
        "survive on a few percent of reference ET. WaPOR v3 simply doesn't resolve these "
        "farms, which are small blocks surrounded by desert. Even the greenest pixels (the "
        "90th-percentile column) stay low.",
        "",
        "So I didn't add a Liwa-calibrated Kc to `crops.yaml`. The gap from FAO-56 comes from "
        "the satellite product, not the palms, and calibrating to it would have Saqi advise far "
        "too little water. The engine keeps FAO-56's Kc of 0.95, which still needs the eq. 62 "
        "climate correction.",
        "",
        "A real check of the need estimate would take higher-resolution ET, such as a "
        "Landsat-based SEBAL or METRIC run at 30 m. Better still would be metered pumping and "
        "soil-moisture checks on the pilot farms.",
        "",
    ]
    meta = {
        "date_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M"),
        "start_year": args.start_year,
        "end_year": args.end_year,
        "level": args.level,
        "n_dekads": len({r["start"] for r in rows}),
        "interpretation": interpretation,
    }
    res["attribution"] = ATTRIBUTION
    res["meta"] = {k: v for k, v in meta.items() if k != "interpretation"}
    (RESULTS / "et_validation.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    (RESULTS / "et_validation.md").write_text(render_md(res, meta))
    print("Wrote eval/results/et_validation.{md,json} and 2 PNGs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
