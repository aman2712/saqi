# Constants, defaults and formulas

This page lists every number the engine uses, where it came from, and whether I've checked
it. The values themselves live in `saqi/data/crops.yaml` and `saqi/data/defaults.yaml`.
"Verified" means I compared the value by hand with the cited source, using the FAO web
editions as they stood on 2026-12-07.

## Formulas

| Step | Formula | Source | Code |
|---|---|---|---|
| Reference evapotranspiration | ET0 (mm/day), FAO-56 Penman-Monteith, from the Open-Meteo forecast API (`et0_fao_evapotranspiration`) | Open-Meteo; FAO-56 ch. 2–4 | `saqi/et0.py` |
| Crop water use | ETc = Kc × ET0 | FAO-56 eq. 56 | `water_need.crop_et` |
| Area | A = given m², or palms × spacing² | Definition | `water_need.planted_area_m2` |
| Volume | 1 mm over 1 m² = 1 L; 1,000 L = 1 m³ | Definition | `saqi/units.py` |
| Leaching, surface/flood | LR = ECw / (5·ECe_threshold − ECw) | FAO-29 eq. (9), after Rhoades (1974), Rhoades & Merrill (1976). Checked on the FAO page. | `salinity.leaching_requirement` |
| Leaching, drip / high-frequency | LR = ECw / (2·ECe_max), ECe_max = a + 100/b | Not verified. I've seen this form credited to Ayers & Westcot (FAO-29), but I couldn't find it in the FAO-29 chapter 2–3 web text. My best guess for the original is Keller & Bliesner (1990, *Sprinkle and Trickle Irrigation*). TODO: confirm and cite. | `salinity.leaching_requirement` |
| Too saline | If the denominator ≤ 0 or LR ≥ 1, return status `too_saline` and no water volume | Follows from the formula; LR ≥ 1 means no amount of water can control the salt | `salinity.leaching_requirement` |
| Applied water | AW = ET / (1 − LR) | FAO-29 eq. (7). Checked on the FAO page. | `water_need.gross_water_need_litres` |
| Gross need | W = ETc·A / ((1 − LR)·η) | FAO-29 eq. (7) divided by application efficiency η | `water_need.gross_water_need_litres` |
| Relative yield | Y = 100 − b·(ECe − a), clamped to 0–100 % | FAO-29 eq. (10), after Maas & Hoffman (1977). Checked. | `salinity.expected_yield_percent` |
| Yield slope | b = 100 / (ECe at 0 % − ECe at 100 %) | FAO-29 eq. (11). Checked. | values in `crops.yaml` |
| Soil salinity from water | ECe ≈ 1.5 × ECw | FAO-29 Table 4, footnote 2: assumes a 15–20 % leaching fraction. Checked. Used only to estimate yield when no soil ECe is measured. | `salinity.ece_from_ecw` |
| Over-irrigation | (W_pumped − W_needed) / W_needed; positive = over, negative = under | Definition | `water_need.over_irrigation_fraction` |
| Pump run time | t = W_needed / Q | Definition | `water_need.pump_run_time_hours` |

## Crop factors (Kc), FAO-56 Table 12

| Crop | Kc ini | Kc mid | Kc end | Verified | Note |
|---|---|---|---|---|---|
| Date palm (mature) | 0.90 | 0.95 | 0.95 | yes | Row "Date Palms", h = 8 m. The engine uses Kc mid by default (evergreen). |
| Tomato | 0.6 | 1.15 | 0.70–0.90 | yes | Kc ini is the group value for Solanaceae. For a Kc end range the engine uses the upper bound (0.90) and says so. |
| Cucumber (fresh market) | 0.6 | 1.00 | 0.75 | yes | Row "Cucumber – Fresh Market". |
| Rhodes grass | 0.55 | 1.00 | 0.85 | no | Stand-in values. FAO-56 has no Rhodes grass row, so these come from "Bermuda hay – averaged cutting effects". TODO: find a published Kc for Rhodes grass. |

Table 12 assumes a sub-humid climate (RHmin about 45 %, wind u2 about 2 m/s). FAO-56 eq. 62
adjusts Kc mid for other climates. Liwa is drier and windier, so the adjustment goes up, and
for a tall crop like date palm it can be around +0.1. The engine doesn't apply it yet. TODO:
apply eq. 62 with local RHmin, wind and crop height.

## Salt tolerance, FAO-29 Table 4

a = threshold ECe (100 % yield), ECe_max = ECe at 0 % yield, b from eq. (11).

| Crop | a (dS/m) | ECe_max (dS/m) | b (%/dS/m) | Verified | Maas (1984) slope, for comparison |
|---|---|---|---|---|---|
| Date palm | 4.0 | 32 | 3.57 | yes | 3.6 |
| Tomato | 2.5 | 13 | 9.52 | yes | 9.9 |
| Cucumber | 2.5 | 10 | 13.3 | yes | 13 |
| Rhodes grass | – | – | – | no | FAO-29 Table 5 rates it "moderately tolerant" but gives no numbers. TODO: find a threshold and slope. Until then the engine reports `unknown_tolerance` and adds no leaching water. |

A test (`tests/test_engine.py::test_salt_constants_reproduce_fao29_table4`) checks that a + 100/b
and a + 50/b match the 0 % and 50 % columns of Table 4 to within 0.2 dS/m. The Maas (1984)
slopes differ slightly from eq. (11) because Table 4 is rounded. TODO: decide which to use.

## Defaults (assumptions; override them per farm)

| Default | Value | Why | Status |
|---|---|---|---|
| Location | Mezaira'a, Liwa: 23.145298 N, 53.798073 E, Asia/Dubai | Hackathon brief | – |
| Palm spacing | 8 m × 8 m (64 m² per palm) | Hackathon brief; `--spacing` overrides | assumption |
| Drip efficiency η | 0.90 | Typical design value for a well-kept drip system (0.85–0.95) | assumption; TODO: measure in the pilot |
| Bubbler efficiency η | 0.80 | Typical value | assumption; TODO: measure in the pilot |
| Flood/basin efficiency η | 0.60 | Typical value | assumption; TODO: measure in the pilot |
| Leaching formula for bubblers | surface (FAO-29 eq. 9) | Bubblers fill a basin around each palm; the surface formula is the conservative choice | assumption; TODO: check in the pilot |
| Leaching formula for drip | high-frequency (see above) | Daily, localised wetting | formula source not verified |
| Area for drip | full planted area (palms × spacing²) | Simple, and consistent with Kc for full cover. FAO-56 ch. 9 reduces Kc for partial cover; not applied | assumption |
| Rain | none | Liwa gets little rain; rain is not yet subtracted | assumption |
| Minimum reader confidence | 0.80 | Below this a reading is sent back for a retake | chosen; tune after the pilot |
| Max daily meter increase | pump flow × hours since last reading (24 h by default) | Physical limit of the pump | rule |
| First reading of a farm | never used until the farm replies YES | Nothing to compare it with yet | rule (`saqi/validation.py`) |
| Meter digit layout | whole and decimal wheel counts, fixed after confirmation; any change → retake (`digit_count_mismatch`) | Catches inserted or dropped digits (about 10× errors) | rule (`saqi/farm_state.py`) |
| Open-Meteo timeout | 10 s | – | – |

## Meter reader constants

| Constant | Value | Where |
|---|---|---|
| Default model | `claude-opus-5-5` (env `SAQI_READER_MODEL`) | `saqi/meter_reader.py` |
| Default effort | `low` (env `SAQI_READER_EFFORT`) | `saqi/meter_reader.py` |
| Image size sent | long side 600–1568 px, JPEG quality 90, no metadata | `saqi/image_prep.py` |
| Prices used for cost estimates (USD per million input/output tokens) | Opus 5.5: 4 / 20; Sonnet 5.5: 2 / 10; Haiku 5.5: 0.10 / 0.50 | `saqi/meter_reader.py`. Published prices as of 2026-11; estimates only |

## Salinity map constants

| Constant | Value | Source / reason | Where |
|---|---|---|---|
| Model | Gaussian process on log(EC) | Log because EC is positive and skewed (1–62 dS/m in the EAD wells) | `saqi/salinity_map.py` |
| Kernel | constant × Matérn(ν = 1.5) + white noise; length-scale bounds 1–300 km | Matérn 1.5 allows a rough but continuous field; white noise covers measurement error and very local variation | `saqi/salinity_map.py` |
| Projection | WGS 84 → UTM 40N (EPSG:32640), metres | UTM zone covering Abu Dhabi | `saqi/salinity_map.py` |
| 90 % interval | exp(mean ± 1.645 · sd), sd including the noise term | Interval for a new well measurement | `saqi/salinity_map.py` |
| Irrigation-water classes | ECw < 0.7 none; 0.7–3.0 slight to moderate; > 3.0 severe restriction | FAO-29 Table 1. Checked on the FAO page. | `salinity_map.salinity_class` |
| EAD X/Y CRS | EPSG:32640 (datum vs Nahrwan 1967 not resolvable, ±0.4 km) | See `data_sources/ead_baseline/SOURCE.md` | `data_sources/ead_baseline/ead_baseline.py` |
| "Al Dhafra" wells | longitude ≤ 54.5 °E | Gap in the data between the two study regions; conservative | same |

## Open TODOs

1. Confirm the source of the drip leaching formula, LR = ECw / (2·ECe_max).
2. Find a Kc for Rhodes grass (now a Bermuda-hay proxy, `verified: false`).
3. Find a salt-tolerance threshold and slope for Rhodes grass.
4. Decide between FAO-29 eq. (11) slopes and Maas (1984) slopes.
5. Apply the FAO-56 eq. 62 climate correction to Kc mid for Liwa.
6. Measure irrigation efficiencies on pilot farms and check the leaching method for bubblers.
