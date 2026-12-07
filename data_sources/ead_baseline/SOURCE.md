# Source: EAD Groundwater Quality Baseline Study 2017–18

Batarseh, M. et al. (2021). Dataset for the physio-chemical parameters of groundwater in the
Emirate of Abu Dhabi, UAE. *Data in Brief*. PMCID PMC8455979. The data comes from the
Environment Agency – Abu Dhabi (EAD) Groundwater Quality Baseline Study: 145 wells sampled
between January and April 2018.

## Licence, and what's in this repo

The article is CC BY-NC-ND 4.0, so the data itself isn't here. Running
`ead_baseline.py download` saves the article's full-text XML from Europe PMC into
`data/ead_baseline/raw/`, which git ignores. The parser reads Table 1 from that local copy.

The repo only holds aggregate results: the metrics in `eval/results/salinity_map_results.*`
and the active-learning error curve. Under this licence even a map of well positions counts
as derived data, so I haven't committed any per-well values, coordinates, names or position
plots. The tests use made-up rows in the same layout.

## Columns used

From Table 1: `Well Name`, `X`, `Y` and `EC lab [µS/cm]`. The parser checks the header names
and the EC unit, and stops if either has changed.

## Coordinate system

The article doesn't say what the X/Y columns are, beyond being projected coordinates in
metres. They turn out to be WGS 84 / UTM zone 40N (EPSG:32640). I checked that three ways:

1. By elimination (`identify_crs`, tested in `tests/test_liwa_data.py`). Read as UTM 40N,
   all 145 wells land inside Abu Dhabi's extent (51.5–56.1 °E, 22.6–25.0 °N). Read as UTM 39N
   or 41N, none do.
2. Against known places. During development I plotted every well on satellite imagery with
   towns marked (that plot isn't committed). The eastern wells surround Al Ain and Sweihan.
   The western ones follow the Madinat Zayed–Mezaira'a road and sit around Ghayathi and the
   Liwa farm belt. None is in the sea or outside the emirate.
3. Against the paper. It says it sampled only the Al Ain and Al Dhafra regions, and the
   converted positions split into two groups with a clear gap in longitude between them:
   67 wells in the west and 78 in the east.

I can't tell which datum they used. Nahrwan 1967 / UTM 40N (EPSG:27040) would move every
well by about 0.4 km, and none of the checks above can see a shift that small. It doesn't
matter here, because the map's fitted correlation length is about 16 km. I use WGS 84.

## The "Al Dhafra" subset

`region == "al_dhafra"` means the western group, at or west of 54.5 °E. A few south-eastern
wells landed in the eastern group but might be inside Al Dhafra's administrative boundary. I
don't have the boundary polygon, so I left them out to be safe.
