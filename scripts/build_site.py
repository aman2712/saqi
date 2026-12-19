"""Regenerate every data file the website uses, from the repo itself.

    python scripts/build_site.py [--repo OWNER/NAME] [--branch main]

- site/data/crops.json, site/data/defaults.json, site/test-vectors.json
  (via scripts/export_engine_vectors.py)
- site/data/results.json      from eval/results/*.json and the README's Limitations section
- site/data/diagram.mmd       the Mermaid diagram, copied from README.md
- site/data/site_config.json  repo URL for "source" links (GITHUB_REPOSITORY in Actions)
- site/assets/demo/web/*.webp  light display copies of the demo photos
It also checks that site/data/demo_readings.json exists. That file needs the meter reader's
cache or the API, so it is made locally by scripts/make_demo_assets.py and committed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
RESULTS = ROOT / "eval" / "results"


def _load(name: str) -> dict | None:
    p = RESULTS / name
    return json.loads(p.read_text()) if p.exists() else None


def meter_results() -> dict:
    data = _load("meter_reader_results.json") or {"datasets": {}}
    keep = (
        "n",
        "exact_match_accuracy",
        "exact_or_last_digit_accuracy",
        "accuracy_when_accepted",
        "coverage",
        "confidently_wrong_n",
        "confidently_wrong_rate",
        "confidently_wrong_beyond_last_digit_n",
        "retake_precision",
        "retake_recall",
        "mean_cost_usd",
        "mean_latency_s",
    )
    rows = []
    plan = [
        ("Synthetic, all conditions", "synthetic", None, False),
        ("Synthetic farm bulk meters", "synthetic", "farm_bulk", False),
        ("Synthetic, all conditions", "synthetic_digit_rule", None, True),
        ("Synthetic farm bulk meters", "synthetic_digit_rule", "farm_bulk", True),
        ("Toloka household meters", "toloka", None, False),
    ]
    for label, key, tag, rule in plan:
        entry = data["datasets"].get(key, {})
        if "summary" not in entry:
            rows.append(
                {
                    "label": label,
                    "dataset_key": key,
                    "digit_rule": rule,
                    "not_run": entry.get("not_run", "not run"),
                }
            )
            continue
        s = entry["by_tag"][tag] if tag else entry["summary"]
        path = f"datasets.{key}." + (f"by_tag.{tag}" if tag else "summary")
        rows.append(
            {
                "label": label,
                "dataset_key": key,
                "tag": tag,
                "digit_rule": rule,
                "json_path": path,
                **{k: s.get(k) for k in keep},
                "run": entry["run"],
            }
        )
    return {
        "source": "eval/results/meter_reader_results.json",
        "total_api_cost_usd": data.get("total_api_cost_usd"),
        "rows": rows,
    }


def salinity_results() -> dict:
    d = _load("salinity_map_results.json") or {}
    return {
        "source": "eval/results/salinity_map_results.json",
        "motivation": d.get("motivation"),
        "datasets": d.get("datasets", {}),
        "active_learning": {
            k: {
                "n_wells_axis": v["n_wells_axis"],
                "uncertainty": v["uncertainty"]["mean_rmse_log"],
                "random": v["random"]["mean_rmse_log"],
            }
            for k, v in d.get("active_learning", {}).items()
        },
    }


def et_results() -> dict | None:
    d = _load("et_validation.json")
    if not d:
        return None
    return {
        "source": "eval/results/et_validation.json",
        "attribution": d.get("attribution"),
        "meta": d.get("meta"),
        "openmeteo_et0_vs_wapor_ret": d["openmeteo_et0_vs_wapor_ret"],
        "per_site": d["per_site"],
        "effective_kc_by_month_pooled_openmeteo": d["effective_kc_by_month_pooled_openmeteo"],
        "effective_kc_by_month_control": d["effective_kc_by_month_control"],
        "kc_mid_fao56": d["kc_mid_fao56"],
    }


def readme_section(title: str) -> str:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    m = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## )", text, flags=re.S | re.M)
    if not m:
        raise SystemExit(f"README section '{title}' not found")
    return m.group(1).strip()


def limitations() -> list[str]:
    items, cur = [], []
    for line in readme_section("Limitations").splitlines():
        if line.startswith("- "):
            if cur:
                items.append(" ".join(cur))
            cur = [line[2:].strip()]
        elif line.strip():
            cur.append(line.strip())
    if cur:
        items.append(" ".join(cur))
    return items


def diagram() -> str:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    m = re.search(r"```mermaid\n(.*?)```", text, flags=re.S)
    if not m:
        raise SystemExit("Mermaid diagram not found in README.md")
    return m.group(1)


def cache_bust() -> None:
    """Version the stylesheet and page scripts by content hash, so browsers never mix a new
    page with a cached old stylesheet after a deploy (GitHub Pages caches for 10 minutes)."""
    import hashlib

    css = {p.stem: hashlib.sha256(p.read_bytes()).hexdigest()[:10]
           for p in (SITE / "css").glob("*.css")}
    js = hashlib.sha256(b"".join(p.read_bytes() for p in sorted((SITE / "js").glob("*.js"))))
    js_v = js.hexdigest()[:10]
    for page in SITE.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        new = re.sub(r'href="css/([a-z]+)\.css(\?v=[0-9a-f]+)?"',
                     lambda m: f'href="css/{m[1]}.css?v={css[m[1]]}"', text)
        new = re.sub(r'src="js/([a-z]+)\.js(\?v=[0-9a-f]+)?"', rf'src="js/\1.js?v={js_v}"', new)
        if new != text:
            page.write_text(new, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "YOUR-USERNAME/saqi"))
    ap.add_argument("--branch", default=os.environ.get("GITHUB_REF_NAME", "main"))
    args = ap.parse_args(argv)

    subprocess.run([sys.executable, str(ROOT / "scripts" / "export_engine_vectors.py")], check=True)
    data = SITE / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "site_config.json").write_text(
        json.dumps(
            {
                "repo": args.repo,
                "branch": args.branch,
                "repo_url": f"https://github.com/{args.repo}",
                "blob_base": f"https://github.com/{args.repo}/blob/{args.branch}/",
                # Address of saqi/bot/web.py. Empty: live.html says the chat is offline.
                "chat_api": os.environ.get("SAQI_CHAT_API", "").strip().rstrip("/"),
            },
            indent=2,
        )
        + "\n"
    )
    (data / "diagram.mmd").write_text(diagram(), encoding="utf-8")
    (data / "results.json").write_text(
        json.dumps(
            {
                "generated_by": "scripts/build_site.py",
                "meter_reader": meter_results(),
                "salinity_map": salinity_results(),
                "et_validation": et_results(),
                "limitations": limitations(),
            },
            indent=1,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    # Light display copies of the demo photos (the PNGs are what the reader actually read).
    demo_dir = SITE / "assets" / "demo"
    web_dir = demo_dir / "web"
    web_dir.mkdir(parents=True, exist_ok=True)
    for photo in sorted([*demo_dir.glob("*.png"), *demo_dir.glob("*.jpg")]):
        with Image.open(photo) as im:
            im.convert("RGB").resize((480, 360), Image.LANCZOS).save(
                web_dir / f"{photo.stem}.webp", "WEBP", quality=80, method=6
            )
    old_plots = SITE / "assets" / "results"
    if old_plots.exists():
        shutil.rmtree(old_plots)  # charts are now drawn as SVG from results.json

    cache_bust()

    if not (data / "demo_readings.json").exists():
        raise SystemExit("site/data/demo_readings.json missing: run scripts/make_demo_assets.py")
    print(
        f"Site data rebuilt (repo links -> https://github.com/{args.repo}, branch {args.branch})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
