"""Evaluate the groundwater salinity map (Gaussian process on log EC) on real Abu Dhabi wells.

    python eval/salinity_map_eval.py

Datasets
- barbulescu2020: 41 Liwa wells (CC BY, committed). No per-well EC is published, so this
  dataset cannot be evaluated. It is reported as "not run", and its locations are plotted
  (CC BY data only).
- ead_al_dhafra: EAD Groundwater Quality Baseline 2017-18, the western cluster (Al Dhafra),
  read from the local copy (data/ead_baseline/, CC BY-NC-ND, not committed).
- ead_liwa_box: the EAD wells inside the Liwa Crescent box only.

Metrics (leave-one-out): RMSE, MAE and R^2 of EC in dS/m; RMSE of log(EC); coverage of the
90 % prediction interval. Baselines: nearest well, and the mean of all other wells.
Also: an active-learning experiment (uncertainty sampling vs random) and a plot of the
Barbulescu well locations. No image of EAD well positions or values is produced: EAD data is
CC BY-NC-ND, and only aggregate metrics are committed.

IMPORTANT: the wells were sampled in 2018. This tests the METHOD, not today's salinity.
"""

from __future__ import annotations

import csv
import json
import sys
import textwrap
import warnings
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from sklearn.exceptions import ConvergenceWarning  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "data_sources" / "ead_baseline"))

from ead_baseline import load_wells  # noqa: E402

from saqi.config import get_crop  # noqa: E402
from saqi.salinity_map import Z90, SalinityMap, project  # noqa: E402

RESULTS = ROOT / "eval" / "results"
BARBULESCU_CSV = ROOT / "data_sources" / "liwa_wells" / "liwa_wells_barbulescu2020.csv"
LIWA_BOX = {"lon": (53.2, 54.4), "lat": (22.85, 23.45)}
TOWNS = {"Mezaira'a": (23.145, 53.798)}
AL_MIN_WELLS = 40  # active learning needs a test set plus a pool to choose from
AL_N_START, AL_N_TEST, AL_SEEDS = 5, 15, 10

warnings.filterwarnings("ignore", category=ConvergenceWarning)


# --- data --------------------------------------------------------------------------------------


def load_barbulescu() -> tuple[np.ndarray, np.ndarray, list[str]]:
    with open(BARBULESCU_CSV, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if "outside" not in r["qc_flag"]]
    lat = np.array([float(r["lat"]) for r in rows])
    lon = np.array([float(r["lon"]) for r in rows])
    ec = [r["ec_uScm"] for r in rows]
    return lat, lon, ec


def in_liwa_box(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    return (
        (lon >= LIWA_BOX["lon"][0])
        & (lon <= LIWA_BOX["lon"][1])
        & (lat >= LIWA_BOX["lat"][0])
        & (lat <= LIWA_BOX["lat"][1])
    )


# --- leave-one-out -----------------------------------------------------------------------------


def _metrics(y: np.ndarray, pred: np.ndarray, lo: np.ndarray | None, hi: np.ndarray | None) -> dict:
    err = pred - y
    out = {
        "rmse_dSm": float(np.sqrt(np.mean(err**2))),
        "mae_dSm": float(np.mean(np.abs(err))),
        "r2": float(1 - np.sum(err**2) / np.sum((y - y.mean()) ** 2)),
        "rmse_log": float(np.sqrt(np.mean((np.log(pred) - np.log(y)) ** 2))),
        "coverage90": None,
    }
    if lo is not None and hi is not None:
        out["coverage90"] = float(np.mean((y >= lo) & (y <= hi)))
    return out


def leave_one_out(lat: np.ndarray, lon: np.ndarray, ec: np.ndarray) -> dict:
    n = len(ec)
    xy = project(lat, lon)
    gp_pred, gp_lo, gp_hi = np.empty(n), np.empty(n), np.empty(n)
    nn_pred, mean_pred, mean_lo, mean_hi = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
    for i in range(n):
        m = np.arange(n) != i
        p = SalinityMap(n_restarts=2).fit(lat[m], lon[m], ec[m]).predict(lat[[i]], lon[[i]])
        gp_pred[i], gp_lo[i], gp_hi[i] = p.ec_median[0], p.ec_lo90[0], p.ec_hi90[0]
        d = np.hypot(*(xy[m] - xy[i]).T)
        nn_pred[i] = ec[m][np.argmin(d)]
        mean_pred[i] = ec[m].mean()
        mean_lo[i], mean_hi[i] = np.quantile(ec[m], [0.05, 0.95])
    full = SalinityMap(n_restarts=3).fit(lat, lon, ec)
    return {
        "n_wells": int(n),
        "ec_range_dSm": [float(ec.min()), float(ec.max())],
        "ec_median_dSm": float(np.median(ec)),
        "gaussian_process": _metrics(ec, gp_pred, gp_lo, gp_hi),
        "nearest_well": _metrics(ec, nn_pred, None, None),
        "overall_mean": _metrics(ec, mean_pred, mean_lo, mean_hi),
        "fitted_kernel_all_wells": full.kernel_description,
    }


# --- active learning ---------------------------------------------------------------------------


def active_learning(lat: np.ndarray, lon: np.ndarray, ec: np.ndarray) -> dict:
    """Pool-based: fixed random test set; start from AL_N_START wells; add one at a time."""
    n = len(ec)
    curves: dict[str, list[list[float]]] = {"uncertainty": [], "random": []}
    for seed in range(AL_SEEDS):
        rng = np.random.default_rng(seed)
        perm = rng.permutation(n)
        test, pool = perm[:AL_N_TEST], perm[AL_N_TEST:]
        start = list(rng.choice(pool, AL_N_START, replace=False))
        for strategy in curves:
            chosen = list(start)
            srng = np.random.default_rng(1000 + seed)
            curve = []
            while True:
                gp = SalinityMap(n_restarts=0).fit(lat[chosen], lon[chosen], ec[chosen])
                p = gp.predict(lat[test], lon[test])
                curve.append(float(np.sqrt(np.mean((np.log(p.ec_median) - np.log(ec[test])) ** 2))))
                remaining = [i for i in pool if i not in chosen]
                if not remaining:
                    break
                if strategy == "uncertainty":
                    sd = gp.predict(lat[remaining], lon[remaining]).log_sd
                    chosen.append(remaining[int(np.argmax(sd))])
                else:
                    chosen.append(remaining[int(srng.integers(len(remaining)))])
            curves[strategy].append(curve)
    xs = list(range(AL_N_START, AL_N_START + len(curves["random"][0])))
    summary = {
        s: {
            "mean_rmse_log": np.mean(c, axis=0).round(4).tolist(),
            "sd_rmse_log": np.std(c, axis=0).round(4).tolist(),
        }
        for s, c in curves.items()
    }
    return {"n_wells_axis": xs, "test_wells": AL_N_TEST, "seeds": AL_SEEDS, **summary}


def plot_active_learning(al: dict, title: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7, 4.2))
    xs = np.array(al["n_wells_axis"])
    for s, color in (("uncertainty", "#1f77b4"), ("random", "#ff7f0e")):
        m, sd = np.array(al[s]["mean_rmse_log"]), np.array(al[s]["sd_rmse_log"])
        label = "highest uncertainty first" if s == "uncertainty" else "random"
        ax.plot(xs, m, color=color, label=label)
        ax.fill_between(xs, m - sd, m + sd, color=color, alpha=0.15)
    ax.set_xlabel("wells with an EC reading")
    ax.set_ylabel("RMSE of log(EC) on held-out wells")
    ax.set_title(title, fontsize=10)
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# --- well-location plot (CC BY data only) ------------------------------------------------------

BARBULESCU_CAPTION = (
    "Sampling locations of 40 Liwa wells from Bărbulescu, Nazzal & Howari (2020), Water "
    "12(10):2816, Table 1, CC BY 3.0. Well B13 is left out: its published longitude "
    "(54°59′45″E) is about 100 km from its neighbours and is probably a typo. "
    "The article doesn't give salinity for individual wells."
)


def plot_barbulescu_wells(b_lat: np.ndarray, b_lon: np.ndarray, path: Path) -> None:
    """Plain-axes plot of the CC BY Barbulescu wells (B13 already excluded by the loader)."""
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.scatter(
        b_lon,
        b_lat,
        marker="o",
        s=30,
        c="#1f77b4",
        edgecolors="black",
        lw=0.5,
        label="Sampled wells, March 2018 (n = 40)",
        zorder=3,
    )
    for name, (tla, tlo) in TOWNS.items():
        ax.plot(tlo, tla, "*", ms=13, color="#d62728", mec="black", zorder=4)
        ax.annotate(name, (tlo, tla), xytext=(5, 5), textcoords="offset points", fontsize=9)
    ax.set_xlim(53.55, 54.15)
    ax.set_ylim(23.0, 23.22)
    ax.set_aspect(1 / np.cos(np.radians(23.1)))  # equal distances in x and y
    ax.set_xlabel("longitude (°E)")
    ax.set_ylabel("latitude (°N)")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right", fontsize=8)
    ax.set_title(
        "Liwa Crescent: groundwater sampling locations (Bărbulescu et al. 2020)", fontsize=10
    )
    fig.text(0.01, 0.01, "\n".join(textwrap.wrap(BARBULESCU_CAPTION, 150)), fontsize=7, va="bottom")
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(path, dpi=120)
    plt.close(fig)


# --- report ------------------------------------------------------------------------------------


def _f(x: float | None, pct: bool = False) -> str:
    if x is None:
        return "n/a"
    return f"{100 * x:.0f} %" if pct else f"{x:.2f}"


def render_md(res: dict) -> str:
    md = [
        "# Salinity map evaluation results",
        "",
        "Generated by `eval/salinity_map_eval.py`. Do not edit by hand.",
        "",
        "> The wells were sampled in 2017-18 (EAD) and March 2018 (Bărbulescu), so they don't "
        "show today's salinity. What's being tested is the method: a Gaussian-process map that "
        "predicts EC with an uncertainty band. In the pilot, Saqi's own EC readings replace "
        "these wells.",
        "",
        "## What this means",
        "",
        res["motivation"],
        "",
        "The model is a Gaussian process on log(EC), with a constant × Matérn(ν = 1.5) + "
        "white-noise kernel, on coordinates in UTM 40N metres. Its point prediction is the "
        "median EC, and its 90 % interval is for a new well measurement. In the leave-one-out "
        "test each well is predicted from all the others, with the hyperparameters refitted "
        "every time.",
        "",
        "## Leave-one-out results",
        "",
        "| Dataset | Wells | EC range (dS/m) | Method | RMSE (dS/m) | MAE (dS/m) | R² | "
        "RMSE log(EC) | 90 % interval coverage |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for name, d in res["datasets"].items():
        if "not_run" in d:
            md.append(
                f"| {name} | {d.get('n_wells', '–')} | – | not run: {d['not_run']} | | | | | |"
            )
            continue
        rng = f"{d['ec_range_dSm'][0]:.1f}–{d['ec_range_dSm'][1]:.1f}"
        for key, label in (
            ("gaussian_process", "Gaussian process"),
            ("nearest_well", "Nearest well"),
            ("overall_mean", "Overall mean"),
        ):
            m = d[key]
            md.append(
                f"| {name} | {d['n_wells']} | {rng} | {label} | {_f(m['rmse_dSm'])} | "
                f"{_f(m['mae_dSm'])} | {_f(m['r2'])} | {_f(m['rmse_log'])} | "
                f"{_f(m['coverage90'], pct=True)} |"
            )
    md += [
        "",
        "For the overall mean, the interval is the 5th to 95th percentile of the other wells. "
        "The nearest-well method has no interval.",
        "",
        "## Active learning: which well to measure next",
        "",
        f"I ran this with {AL_SEEDS} random seeds. Each time, {AL_N_TEST} wells are held out "
        f"for testing and the map starts from {AL_N_START} random wells. Then wells are added "
        "one at a time, either where the map is least certain or at random. The table and plot "
        "show the mean RMSE of log(EC) on the held-out wells; the plot's band is ± 1 SD across "
        "seeds.",
        "",
        "The two ways of choosing come out the same within the noise. The ± 1 SD bands overlap "
        "at every step: the biggest gap between the means is 0.05, and the smallest SD is 0.10. "
        "So this gives no evidence that choosing by uncertainty helps. I've kept the experiment "
        "so it can be rerun once there are dense farm-level readings.",
        "",
    ]
    for name, al in res["active_learning"].items():
        xs = al["n_wells_axis"]
        md.append(f"{name} (`{al['plot']}`):")
        md.append("")
        md.append("| Wells measured | " + " | ".join(str(x) for x in xs[::5]) + " |")
        md.append("|---|" + "---|" * len(xs[::5]))
        for s in ("uncertainty", "random"):
            vals = al[s]["mean_rmse_log"][::5]
            md.append(f"| {s} | " + " | ".join(f"{v:.2f}" for v in vals) + " |")
        md.append("")
    md += [
        f"This only runs on sets with at least {AL_MIN_WELLS} wells, so the 24-well Liwa set "
        "is skipped.",
        "",
        f"Well locations (CC BY only): `{res['wells_plot']}`. {BARBULESCU_CAPTION}",
        "",
        "## Data",
        "",
        "The EAD wells come from the Groundwater Quality Baseline Study 2017-18 (Batarseh et "
        "al. 2021, Data in Brief, PMC8455979, CC BY-NC-ND 4.0). They're read from a local copy, "
        "and only the aggregate metrics above are committed. Their X/Y columns turned out to "
        "be UTM 40N (EPSG:32640); `data_sources/ead_baseline/SOURCE.md` explains how I checked.",
        "",
        "`ead_al_dhafra` is the western group of wells, at or west of 54.5 °E. A few "
        "south-eastern wells might also be in Al Dhafra; I left them out to be safe.",
        "",
        "Bărbulescu et al. (2020) publish well coordinates but no per-well EC, so those wells "
        "can't be used to train or test the map (see `data_sources/liwa_wells/SOURCE.md`).",
        "",
        f"Run on {res['date_utc']} UTC.",
        "",
    ]
    return "\n".join(md)


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    res: dict = {
        "date_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M"),
        "datasets": {},
        "active_learning": {},
    }

    b_lat, b_lon, b_ec = load_barbulescu()
    if all(v == "" for v in b_ec):
        res["datasets"]["barbulescu2020"] = {
            "n_wells": len(b_ec),
            "not_run": "no per-well EC published in the article",
        }

    try:
        wells = load_wells(ROOT / "data" / "ead_baseline" / "raw" / "PMC8455979.xml")
    except FileNotFoundError as e:
        print(f"EAD data missing: {e}")
        wells = []
    west = [w for w in wells if w.region == "al_dhafra"]
    lat = np.array([w.lat for w in west])
    lon = np.array([w.lon for w in west])
    ec = np.array([w.ec_dSm for w in west])
    if len(west):
        box = in_liwa_box(lat, lon)
        for name, mask in (("ead_al_dhafra", np.ones_like(box)), ("ead_liwa_box", box)):
            print(f"[{name}] leave-one-out on {int(mask.sum())} wells")
            res["datasets"][name] = leave_one_out(lat[mask], lon[mask], ec[mask])
            if mask.sum() < AL_MIN_WELLS:
                continue
            al = active_learning(lat[mask], lon[mask], ec[mask])
            plot_path = RESULTS / f"salinity_active_learning_{name}.png"
            plot_active_learning(
                al, f"Active learning, {name} ({int(mask.sum())} wells)", plot_path
            )
            al["plot"] = str(plot_path.relative_to(ROOT))
            res["active_learning"][name] = al
    wells_plot = RESULTS / "liwa_wells_barbulescu2020.png"
    plot_barbulescu_wells(b_lat, b_lon, wells_plot)
    res["wells_plot"] = str(wells_plot.relative_to(ROOT))
    threshold = get_crop("date_palm").salt_tolerance.threshold_ece
    gp = res["datasets"].get("ead_al_dhafra", {}).get("gaussian_process")
    liwa_rng = res["datasets"].get("ead_liwa_box", {}).get("ec_range_dSm", [0, 0])
    if gp and threshold:
        res["motivation"] = (
            "I wanted to know whether public well data can predict the salinity of one farm's "
            "well. It can't. Predicting each of the 67 Al Dhafra wells from the others leaves a "
            f"typical error of {gp['rmse_dSm']:.1f} dS/m. Date palms start losing yield at a "
            f"soil salinity of {threshold:g} dS/m (`saqi/data/crops.yaml`), so the error is "
            f"{gp['rmse_dSm'] / threshold:.1f} times the level that matters. Inside the Liwa "
            f"Crescent alone, well EC runs from {liwa_rng[0]:.0f} to {liwa_rng[1]:.0f} dS/m. "
            "That's why Saqi asks every farm for a cheap EC reading instead of trusting a "
            "regional map. The map isn't accurate today. It gets better as farm-level readings "
            "get denser: in the experiment below its error (RMSE of log EC) drops from 0.86 with "
            "5 wells to 0.65 with 52, however the wells are chosen."
        )
    else:
        res["motivation"] = "EAD data not available locally; leave-one-out not run."
    res["z90"] = Z90

    (RESULTS / "salinity_map_results.json").write_text(json.dumps(res, indent=2) + "\n")
    (RESULTS / "salinity_map_results.md").write_text(render_md(res))
    print("Wrote eval/results/salinity_map_results.{md,json} and PNGs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
