# Source: `liwa_wells_barbulescu2020.csv`

**Citation.** Bărbulescu, A., Nazzal, Y. and Howari, F. (2020). Assessing the Groundwater
Quality in the Liwa Area, the United Arab Emirates. *Water* 12(10), 2816.
https://doi.org/10.3390/w12102816

**Licence.** CC BY 3.0 (open-access article, MDPI). The CSV is a derived extract of the
article's Table 1. It is redistributed here with this attribution. Changes made: the
coordinates were converted from degrees.minutes.seconds to decimal degrees, and well IDs
`B01`–`B41` were added (B = Bărbulescu; the number is the article's sample number).

**How to rebuild.** `python data_sources/liwa_wells/extract_barbulescu2020.py`

## What the CSV contains

| Column | Meaning |
|---|---|
| `well_id` | `B` + sample number in the article (1–41) |
| `lat`, `lon` | Decimal degrees, converted from Table 1's D.M.S values ("23.05.07" = 23°05′07″) |
| `ec_uScm`, `tds_mgL` | **Empty.** See below. |
| `sample_date` | `2018-03`. The article says the samples were collected in March 2018; the day is not given. |
| `source` | Citation |
| `qc_flag` | Quality flags (see below) |

## Flags: values not extracted with confidence

1. **No per-well EC or TDS (all 41 wells), flag `ec_tds_not_published_per_well`.** The
   article publishes only summary statistics for EC (min 328, max 3003, mean 1478.5,
   SD 648.6 µS/cm) and TDS (min 136, max 1565, mean 863 mg/L). It also names the two highest
   EC values (3003 and 2995 µS/cm) but not their wells. No table, figure or supplement gives
   EC per well. These columns are left empty, not estimated.
2. **The published chemistry is internally inconsistent.** Mean Cl⁻ = 5,671 mg/L and mean
   Na⁺ = 2,923 mg/L (Table 2 of the article) imply total dissolved solids far above the
   reported TDS maximum of 1,565 mg/L. Either EC/TDS or the ion units are off by a large
   factor. Until the authors clarify this, the EC range should not be used as Liwa salinity.
3. **Well B13: longitude as published is 54°59′45″E** (flag `coordinate_outside_liwa_as_published`).
   That is about 100 km east of all its neighbours, which lie at 53°59′–54°03′E. It is very
   likely a typo (perhaps 53°59′45″ or 54°00′45″), but which one cannot be known, so the
   published value is kept and flagged. Downstream code skips flagged coordinates.
4. **Datum not stated.** We assume WGS84 (handheld GPS). Under a local datum
   (Nahrwan 1967), positions would shift by roughly 0.4 km, which is negligible at the scale
   of the salinity map.

## Location check

The coordinates are geographic, not projected, so no CRS conversion is needed. The 40
unflagged wells plot at 23.06–23.16 °N and 53.65–54.06 °E. They are 1.5–28 km from
Mezaira'a (23.145 °N, 53.798 °E), along the northern edge of the Liwa Crescent. The article's
text says the wells are "between Madinat Zayed and Meziyrah", but the nearest well is 58 km
from Madinat Zayed (23.68 °N). The wells cluster around Mezaira'a, east and west along the
crescent, not along the road north to Madinat Zayed. See
`eval/results/liwa_wells_barbulescu2020.png` (B13 not shown).

## What this means for Saqi

Without per-well EC, these 41 wells cannot train or test the salinity map. They are used
only as sampling locations, plotted in `eval/results/liwa_wells_barbulescu2020.png`, to show
where a survey like Saqi's pilot would collect EC readings. The map's leave-one-out evaluation therefore runs on
the EAD Groundwater Quality Baseline wells (see `data_sources/ead_baseline/SOURCE.md`).
