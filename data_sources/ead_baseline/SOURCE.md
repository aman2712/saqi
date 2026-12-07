# Source: EAD Groundwater Quality Baseline Study 2017–18

**Citation.** Batarseh, M. et al. (2021). Dataset for the physio-chemical parameters of
groundwater in the Emirate of Abu Dhabi, UAE. *Data in Brief*. PMCID PMC8455979. Data from
the Environment Agency – Abu Dhabi (EAD) Groundwater Quality Baseline Study: 145 wells,
sampled January–April 2018.

**Licence.** CC BY-NC-ND 4.0. **The data is not in this repository.**
`ead_baseline.py download` saves the article's full-text XML from Europe PMC to
`data/ead_baseline/raw/` (gitignored). The parser reads Table 1 from that local copy. Only
aggregate results are committed: the metrics in `eval/results/salinity_map_results.*` and
the active-learning error curve. No per-well value, coordinate, name or position image from
this dataset is committed. Even well positions are derived data under CC BY-NC-ND. The test
suite uses invented rows in the same layout.

## Table 1 columns used

`Well Name`, `X`, `Y`, `EC lab [µS/cm]`. The parser checks the header names and the EC unit,
and stops if either changes.

## Coordinate reference system

The article does not state the CRS of the X/Y columns, which are projected metres.

**Identified: WGS 84 / UTM zone 40N (EPSG:32640).** How this was checked:

1. **By elimination** (`identify_crs`, tested in `tests/test_liwa_data.py`). Under UTM 40N,
   100 % of the 145 wells fall inside Abu Dhabi's extent (51.5–56.1 °E, 22.6–25.0 °N). Under
   UTM 39N or 41N, 0 % do.
2. **Against known places**, by plotting all wells on satellite imagery with town markers
   (done during development; the plot is not committed). The eastern cluster surrounds
   Al Ain and Sweihan. The western wells line the Madinat Zayed – Mezaira'a road, the area
   around Ghayathi and the Liwa Crescent farm belt. No well falls in the sea or outside the
   emirate.
3. **The regions match the paper.** The paper says it sampled only the Al Ain and Al Dhafra
   regions. Converted positions form two groups separated by a clear gap in longitude:
   67 western wells and 78 eastern wells.

**Datum: not resolvable.** Nahrwan 1967 / UTM 40N (EPSG:27040) shifts every well by about
0.4 km, and the same checks cannot tell the two datums apart. That is negligible for a map
whose fitted correlation length is about 16 km. WGS 84 is used.

## "Al Dhafra" subset

`region == "al_dhafra"` means the western group (longitude ≤ 54.5 °E). A few south-eastern
wells fall in the eastern group but may lie inside Al Dhafra's
administrative boundary. Without a boundary polygon they are left out, which is the
conservative choice.
