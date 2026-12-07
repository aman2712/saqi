"""EAD Groundwater Quality Baseline Study 2017-18: download and parse (local copy only).

    python data_sources/ead_baseline/ead_baseline.py download   # -> data/ead_baseline/raw/
    python data_sources/ead_baseline/ead_baseline.py inspect

Source: Batarseh, M. et al. (2021). Dataset for the physio-chemical parameters of groundwater
in the Emirate of Abu Dhabi, UAE. Data in Brief. PMCID PMC8455979. Licence CC BY-NC-ND 4.0, so
the raw tables are NOT committed (data/ is gitignored). Only derived metrics are committed.

Table 1 columns: No, Well Name, X, Y, pH lab, Potassium, Magnesium, EC lab [µS/cm], SAR, %Na, PI.

CRS of X/Y (not stated in the article). Identified as WGS 84 / UTM zone 40N (EPSG:32640),
by elimination and by checking against known places (see `identify_crs` and SOURCE.md):
- UTM 39N or 41N puts the wells in Saudi Arabia, the sea, or Oman, outside the emirate.
- UTM 40N puts every well inside Abu Dhabi's extent, with two regional clusters that match
  the paper's two study regions: Al Ain (east) and Al Dhafra (west).
- Nahrwan 1967 / UTM 40N (EPSG:27040) shifts each well by about 0.4 km. The datum cannot be
  told apart with this data; the shift is negligible for a regional salinity map.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx
from pyproj import Transformer

EUROPE_PMC_XML = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC8455979/fullTextXML"
RAW = Path("data/ead_baseline/raw/PMC8455979.xml")
CRS = "EPSG:32640"
SOURCE = (
    "EAD Groundwater Quality Baseline Study 2017-18, via Batarseh et al. (2021), "
    "Data in Brief, PMC8455979, Table 1; CC BY-NC-ND 4.0"
)

# Abu Dhabi emirate bounding box (from EAD's published layer extent), used only for checks.
EMIRATE_BOX = {"lon": (51.5, 56.1), "lat": (22.6, 25.0)}
# The two study regions form two clusters separated by a wide longitude gap; wells west of
# this meridian are treated as Al Dhafra. Chosen from the gap in the data, see SOURCE.md.
AL_DHAFRA_MAX_LON = 54.5


@dataclass(frozen=True)
class EadWell:
    well_name: str
    x: float
    y: float
    lat: float
    lon: float
    ec_uScm: float

    @property
    def ec_dSm(self) -> float:
        return self.ec_uScm / 1000.0

    @property
    def region(self) -> str:
        return "al_dhafra" if self.lon <= AL_DHAFRA_MAX_LON else "al_ain"


def download(path: Path = RAW) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    r = httpx.get(EUROPE_PMC_XML, timeout=60, follow_redirects=True)
    r.raise_for_status()
    path.write_bytes(r.content)
    return path


def _cells(row_xml: str) -> list[str]:
    return [
        html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
        for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_xml, flags=re.S)
    ]


def parse_table1(xml_text: str) -> list[tuple[str, float, float, float]]:
    """Return (well_name, X, Y, EC µS/cm) for each row. Validates the header strictly."""
    for tw in re.findall(r"<table-wrap[ >].*?</table-wrap>", xml_text, flags=re.S):
        rows = re.findall(r"<tr>(.*?)</tr>", tw, flags=re.S)
        if not rows:
            continue
        header = _cells(rows[0])
        if "Well Name" in header and "X" in header and any(h.startswith("EC") for h in header):
            break
    else:
        raise ValueError("Table 1 (Well Name, X, Y, EC) not found")
    i_name, i_x, i_y = header.index("Well Name"), header.index("X"), header.index("Y")
    i_ec = next(i for i, h in enumerate(header) if h.startswith("EC"))
    if "µS/cm" not in header[i_ec] and "uS/cm" not in header[i_ec]:
        raise ValueError(f"unexpected EC unit in header: {header[i_ec]!r}")
    out = []
    for r in rows[1:]:
        c = _cells(r)
        out.append((c[i_name], float(c[i_x]), float(c[i_y]), float(c[i_ec])))
    return out


def identify_crs(xy: list[tuple[float, float]]) -> dict[str, float]:
    """Share of points inside the emirate box for each candidate CRS."""
    result = {}
    for epsg in ("EPSG:32639", "EPSG:32640", "EPSG:32641", "EPSG:27040"):
        t = Transformer.from_crs(epsg, "EPSG:4326", always_xy=True)
        inside = 0
        for x, y in xy:
            lon, lat = t.transform(x, y)
            inside += (
                EMIRATE_BOX["lon"][0] <= lon <= EMIRATE_BOX["lon"][1]
                and EMIRATE_BOX["lat"][0] <= lat <= EMIRATE_BOX["lat"][1]
            )
        result[epsg] = inside / len(xy)
    return result


def load_wells(path: Path = RAW) -> list[EadWell]:
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} not found. Run: python data_sources/ead_baseline/ead_baseline.py download"
        )
    rows = parse_table1(path.read_text(encoding="utf-8"))
    t = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    wells = []
    for name, x, y, ec in rows:
        lon, lat = t.transform(x, y)
        wells.append(EadWell(name, x, y, lat, lon, ec))
    return wells


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["download", "inspect"])
    args = ap.parse_args(argv)
    if args.command == "download":
        print(f"Saved {download()}")
        return 0
    wells = load_wells()
    print(f"{len(wells)} wells; CRS check: {identify_crs([(w.x, w.y) for w in wells])}")
    for region in ("al_dhafra", "al_ain"):
        ws = [w for w in wells if w.region == region]
        print(
            f"{region}: {len(ws)} wells, lon {min(w.lon for w in ws):.3f}-"
            f"{max(w.lon for w in ws):.3f}, EC {min(w.ec_dSm for w in ws):.2f}-"
            f"{max(w.ec_dSm for w in ws):.2f} dS/m"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
