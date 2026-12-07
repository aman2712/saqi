"""Liwa data: Barbulescu extraction, EAD parsing and CRS, the salinity map, and ET helpers."""

from __future__ import annotations

import csv
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "data_sources" / "liwa_wells"))
sys.path.insert(0, str(ROOT / "data_sources" / "ead_baseline"))

from ead_baseline import identify_crs, parse_table1  # noqa: E402
from extract_barbulescu2020 import dms_to_decimal  # noqa: E402
from extract_barbulescu2020 import parse_table1 as parse_barbulescu  # noqa: E402

from eval.et_validation.compare import bias_rmse, centroid, dekad_mean, effective_kc_by_month  # noqa: E402
from saqi.salinity_map import SalinityMap, project, salinity_class  # noqa: E402

BARBULESCU_CSV = ROOT / "data_sources" / "liwa_wells" / "liwa_wells_barbulescu2020.csv"


# --- Barbulescu extraction ---


def test_dms_to_decimal() -> None:
    assert dms_to_decimal("23.05.07") == pytest.approx(23 + 5 / 60 + 7 / 3600)
    with pytest.raises(ValueError):
        dms_to_decimal("23.75.00")
    with pytest.raises(ValueError):
        dms_to_decimal("23.5")


def test_parse_barbulescu_table() -> None:
    rows_html = "".join(
        f"<tr><td>{i}</td><td>23.05.07</td><td>53.59.44</td></tr>" for i in range(1, 41)
    )
    rows_html += "<tr><td>41</td><td>23.06.39</td><td>54.59.45</td></tr>"
    rows = parse_barbulescu(f"<table>{rows_html}</table>")
    assert len(rows) == 41
    assert rows[0]["ec_uScm"] == "" and "ec_tds_not_published_per_well" in rows[0]["qc_flag"]
    assert "outside_liwa" in rows[-1]["qc_flag"]  # 54 deg 59' E is ~100 km east of Liwa


def test_committed_csv_is_consistent() -> None:
    with open(BARBULESCU_CSV, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 41
    assert all(r["ec_uScm"] == "" and r["tds_mgL"] == "" for r in rows)  # never guessed
    ok = [r for r in rows if "outside" not in r["qc_flag"]]
    assert [r["well_id"] for r in rows if r not in ok] == ["B13"]
    for r in ok:  # all on the northern Liwa Crescent, near Mezaira'a
        assert 23.0 < float(r["lat"]) < 23.2 and 53.6 < float(r["lon"]) < 54.1


# --- EAD parsing and CRS ---

# Invented values in the layout of EAD Table 1 (the real table is CC BY-NC-ND, not copied).
EAD_XML = """
<table-wrap><label>Table 1</label><table><tbody>
<tr><td>No</td><td>Well Name</td><td>X</td><td>Y</td><td>pH lab [-]</td><td>EC lab [µS/cm]</td></tr>
<tr><td>1</td><td>TEST-W-0001</td><td>80000</td><td>2540000</td><td>7.26</td><td>12345</td></tr>
<tr><td>2</td><td>TEST-E-0002</td><td>375000</td><td>2700000</td><td>7.49</td><td>6789</td></tr>
</tbody></table></table-wrap>
"""


def test_parse_ead_table() -> None:
    rows = parse_table1(EAD_XML)
    assert rows == [
        ("TEST-W-0001", 80000.0, 2540000.0, 12345.0),
        ("TEST-E-0002", 375000.0, 2700000.0, 6789.0),
    ]


def test_ead_crs_is_utm40n() -> None:
    xy = [(80000, 2540000), (375000, 2700000), (120000, 2537000)]
    share = identify_crs(xy)
    assert share["EPSG:32640"] == 1.0
    assert share["EPSG:32639"] == 0.0 and share["EPSG:32641"] == 0.0


def test_project_round_trip_scale() -> None:
    # 0.1 degree of latitude is about 11.07 km at 23 N
    xy = project(np.array([23.1, 23.2]), np.array([53.8, 53.8]))
    assert np.hypot(*(xy[1] - xy[0])) == pytest.approx(11_070, rel=0.01)


# --- salinity map ---


@pytest.mark.filterwarnings("ignore::sklearn.exceptions.ConvergenceWarning")
def test_gp_recovers_smooth_field_and_interval() -> None:
    rng = np.random.default_rng(0)
    lat = rng.uniform(23.0, 23.3, 60)
    lon = rng.uniform(53.5, 54.0, 60)
    log_ec = 1.5 + 1.0 * (lon - 53.75) * 4 + rng.normal(0, 0.1, 60)  # east is saltier
    gp = SalinityMap(n_restarts=1).fit(lat, lon, np.exp(log_ec))
    p = gp.predict(np.array([23.15, 23.15]), np.array([53.55, 53.95]))
    assert p.ec_median[0] < p.ec_median[1]
    assert np.all(p.ec_lo90 < p.ec_median) and np.all(p.ec_median < p.ec_hi90)


def test_gp_rejects_nonpositive_ec() -> None:
    with pytest.raises(ValueError):
        SalinityMap().fit(np.array([23.1, 23.2]), np.array([53.8, 53.9]), np.array([1.0, 0.0]))


def test_salinity_classes_fao29_table1() -> None:
    assert salinity_class(0.5) == "none"
    assert salinity_class(0.7) == "slight_to_moderate"
    assert salinity_class(3.0) == "slight_to_moderate"
    assert salinity_class(6.0) == "severe"


# --- ET validation helpers ---


def test_effective_kc_ratio_of_sums() -> None:
    rows = [
        {"month": 1, "aeti": 3.0, "et0": 4.0},
        {"month": 1, "aeti": 1.0, "et0": 4.0},
        {"month": 2, "aeti": None, "et0": 5.0},
        {"month": 3, "aeti": 2.0, "et0": 0.0},
    ]
    assert effective_kc_by_month(rows) == {1: pytest.approx(0.5)}


def test_dekad_mean_and_bias() -> None:
    daily = {date(2024, 1, d): float(d) for d in range(1, 11)}
    assert dekad_mean(daily, date(2024, 1, 1), date(2024, 1, 11)) == pytest.approx(5.5)
    assert dekad_mean(daily, date(2024, 2, 1), date(2024, 2, 11)) is None
    r = bias_rmse([3.0, 5.0, None], [2.0, 5.0, 1.0])
    assert r["n"] == 2 and r["bias_mm_day"] == pytest.approx(0.5)
    assert r["rmse_mm_day"] == pytest.approx((0.5) ** 0.5)


def test_centroid_of_closed_ring() -> None:
    ring = [[53.0, 23.0], [54.0, 23.0], [54.0, 24.0], [53.0, 24.0], [53.0, 23.0]]
    assert centroid(ring) == (pytest.approx(23.5), pytest.approx(53.5))


def test_wapor_helpers() -> None:
    from eval.et_validation.wapor_cog import analyse, monthly, pearson

    assert pearson([1.0, 2.0, 3.0], [2.0, 4.0, 6.0]) == pytest.approx(1.0)
    assert pearson([1.0, 2.0], [1.0, 2.0]) is None
    rows = [
        {
            "site": "F",
            "start": "2024-01-01",
            "end": "2024-01-10",
            "aeti": 1.0,
            "aeti_p90": 1.5,
            "n_pixels": 10,
            "ret": 4.0,
            "et0": 5.0,
        },
        {
            "site": "F",
            "start": "2024-01-21",
            "end": "2024-01-31",
            "aeti": 2.0,
            "aeti_p90": 2.5,
            "n_pixels": 10,
            "ret": 4.0,
            "et0": 5.0,
        },
    ]
    m = monthly(rows)["F"]["2024-01"]
    assert m["aeti"] == pytest.approx((1.0 * 10 + 2.0 * 11) / 21)  # day-weighted
    res = analyse(rows, kc_mid=0.95)
    assert res["per_site"]["F"]["effective_kc_openmeteo"] == pytest.approx(3.0 / 10.0)
    assert res["openmeteo_et0_vs_wapor_ret"]["bias_mm_day"] == pytest.approx(1.0)
