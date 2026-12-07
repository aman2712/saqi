# Source: `liwa_wells_barbulescu2020.csv`

Bărbulescu, A., Nazzal, Y. and Howari, F. (2020). Assessing the Groundwater Quality in the
Liwa Area, the United Arab Emirates. *Water* 12(10), 2816.
https://doi.org/10.3390/w12102816

The article is open access from MDPI under CC BY 3.0. This CSV is an extract of its Table 1,
shared here with that attribution. I changed two things: the coordinates are converted from
degrees.minutes.seconds to decimal degrees, and each well has an ID from `B01` to `B41` (B
for Bărbulescu, then the article's sample number).

To rebuild it: `python data_sources/liwa_wells/extract_barbulescu2020.py`

## Columns

| Column | Meaning |
|---|---|
| `well_id` | `B` plus the article's sample number (1–41) |
| `lat`, `lon` | Decimal degrees, converted from Table 1's D.M.S values ("23.05.07" means 23°05′07″) |
| `ec_uScm`, `tds_mgL` | Empty; see below |
| `sample_date` | `2018-03`. The article says the samples were taken in March 2018 but doesn't give the day. |
| `source` | Citation |
| `qc_flag` | Quality flags, explained below |

## What I couldn't extract, and what looks wrong

The salinity columns are empty for all 41 wells (flag `ec_tds_not_published_per_well`). The
article only gives summary statistics: EC from 328 to 3003 µS/cm (mean 1478.5, SD 648.6) and
TDS from 136 to 1565 mg/L (mean 863). It mentions the two highest EC values, 3003 and
2995 µS/cm, without saying which wells they came from. I looked through the tables, figures
and supplements and found no per-well EC, so I left the columns empty rather than guess.

The chemistry doesn't add up, either. The article's Table 2 gives a mean chloride of
5,671 mg/L and a mean sodium of 2,923 mg/L. Those two alone come to far more dissolved solids
than the 1,565 mg/L TDS maximum it reports, so either the EC/TDS values or the ion units are
off by a large factor. I wouldn't use the EC range as a picture of Liwa salinity until the
authors clear this up.

Well B13's longitude is printed as 54°59′45″E (flag `coordinate_outside_liwa_as_published`).
That puts it about 100 km east of every neighbour, which all sit between 53°59′ and 54°03′E.
It's almost certainly a typo, maybe for 53°59′45″ or 54°00′45″, but there's no way to tell
which. I kept the published value and flagged it, and the code skips flagged wells.

The paper doesn't state the datum. I assume WGS84, since the positions were presumably taken
with handheld GPS. If they used the local Nahrwan 1967 datum instead, each well would move by
about 0.4 km, which doesn't matter at the scale of the salinity map.

## Where the wells are

These are plain latitude and longitude, so no projection is involved. The 40 unflagged wells
sit between 23.06 and 23.16 °N and between 53.65 and 54.06 °E. That's 1.5 to 28 km from
Mezaira'a (23.145 °N, 53.798 °E), along the northern edge of the Liwa Crescent. The article
says they lie "between Madinat Zayed and Meziyrah", but the closest one is 58 km from Madinat
Zayed (23.68 °N). In fact they cluster east and west of Mezaira'a along the crescent, not up
the road to Madinat Zayed. The plot is in `eval/results/liwa_wells_barbulescu2020.png` (B13
left out).

## How Saqi uses them

Without per-well EC, these wells can't train or test the salinity map. They only serve as
sampling locations, showing where a survey like Saqi's pilot would take EC readings. The
map's leave-one-out test runs on the EAD baseline wells instead (see
`data_sources/ead_baseline/SOURCE.md`).
