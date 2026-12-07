"""Rebuild liwa_wells_barbulescu2020.csv from the open-access article (CC BY 3.0).

    python data_sources/liwa_wells/extract_barbulescu2020.py            # downloads the article
    python data_sources/liwa_wells/extract_barbulescu2020.py --html f   # use a local copy

Barbulescu, A., Nazzal, Y. & Howari, F. (2020). Assessing the Groundwater Quality in the Liwa
Area, the United Arab Emirates. Water 12(10), 2816. https://doi.org/10.3390/w12102816

What the article contains (checked 2026-12-07):
- Table 1: coordinates of 41 sampled wells as degrees.minutes.seconds ("23.05.07" means
  23°05'07"). These are geographic coordinates, NOT projected, and the datum is not stated.
  We assume WGS84 (handheld GPS).
- Sampling: "41 wells situated in the Liwa zone in March 2018".
- EC and TDS: ONLY summary statistics (min/max/mean/SD) are published. There are no per-well
  values in the tables, text or supplements. The ec_uScm and tds_mgL columns are left empty
  and flagged. They are never filled in by guessing.
"""

from __future__ import annotations

import argparse
import csv
import html
import re
import sys
from pathlib import Path

import httpx

URL = "https://www.mdpi.com/2073-4441/12/10/2816/htm"
OUT = Path(__file__).parent / "liwa_wells_barbulescu2020.csv"
SOURCE = "Barbulescu, Nazzal & Howari (2020), Water 12(10):2816, Table 1; CC BY 3.0"
FIELDS = ["well_id", "lat", "lon", "ec_uScm", "tds_mgL", "sample_date", "source", "qc_flag"]
_DMS = re.compile(r"^(\d{1,3})\.(\d{2})\.(\d{2})$")

# Sanity box for the Liwa Crescent (generous). Wells outside it get flagged.
LIWA_BOX = {"lat": (22.85, 23.45), "lon": (53.2, 54.4)}
NO_EC_FLAG = "ec_tds_not_published_per_well"


def dms_to_decimal(text: str) -> float:
    """'23.05.07' -> 23 + 5/60 + 7/3600. Raises ValueError on bad input."""
    m = _DMS.match(text.strip())
    if not m:
        raise ValueError(f"not D.M.S: {text!r}")
    d, mi, s = (int(g) for g in m.groups())
    if mi >= 60 or s >= 60:
        raise ValueError(f"minutes/seconds out of range: {text!r}")
    return d + mi / 60 + s / 3600


def parse_table1(article_html: str) -> list[dict[str, str]]:
    tables = re.findall(r"<table.*?</table>", article_html, flags=re.S)
    if not tables:
        raise ValueError("no tables found in the article HTML")
    rows: list[dict[str, str]] = []
    for tr in re.findall(r"<tr.*?</tr>", tables[0], flags=re.S):
        cells = [
            html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)
        ]
        # Each row holds up to three (sample no., north, east) triples side by side.
        for i in range(0, len(cells) - 2, 3):
            no, north, east = cells[i : i + 3]
            if not no.isdigit():
                continue
            lat, lon = dms_to_decimal(north), dms_to_decimal(east)
            flags = [NO_EC_FLAG]
            in_box = (
                LIWA_BOX["lat"][0] <= lat <= LIWA_BOX["lat"][1]
                and LIWA_BOX["lon"][0] <= lon <= LIWA_BOX["lon"][1]
            )
            if not in_box:
                flags.append(f"coordinate_outside_liwa_as_published(E={east},N={north})")
            rows.append(
                {
                    "well_id": f"B{int(no):02d}",
                    "lat": f"{lat:.6f}",
                    "lon": f"{lon:.6f}",
                    "ec_uScm": "",
                    "tds_mgL": "",
                    "sample_date": "2018-03",
                    "source": SOURCE,
                    "qc_flag": ";".join(flags),
                }
            )
    rows.sort(key=lambda r: r["well_id"])
    if len(rows) != 41:
        raise ValueError(f"expected 41 wells in Table 1, parsed {len(rows)}")
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", type=Path, help="local copy of the article HTML")
    args = ap.parse_args(argv)
    if args.html:
        text = args.html.read_text(encoding="utf-8", errors="replace")
    else:
        r = httpx.get(URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=60, follow_redirects=True)
        r.raise_for_status()
        text = r.text
    rows = parse_table1(text)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    flagged = [r["well_id"] for r in rows if "outside" in r["qc_flag"]]
    print(f"Wrote {len(rows)} wells to {OUT}. Outside the Liwa box: {flagged or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
