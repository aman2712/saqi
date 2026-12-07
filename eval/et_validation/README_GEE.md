# Engine check against satellite ET (FAO WaPOR v3 via Google Earth Engine)

**Status: superseded.** The check now runs without Earth Engine, from FAO's public WaPOR v3
files: `eval/et_validation/wapor_cog.py`, with results in `eval/results/et_validation.md`.
The Earth Engine scripts below were never run. They are kept as an alternative route.

## What it checks

1. **Crop need vs actual use.** FAO-56 crop need for mature date palms (Kc mid 0.95 ×
   Open-Meteo historical ET0) against WaPOR v3 actual evapotranspiration and interception
   (AETI), averaged over 7 palm-dominated farm blocks in the Liwa Crescent, dekad by dekad,
   2023–2025.
2. **Weather input.** Open-Meteo ET0 against WaPOR reference ET (RET) at the same places.
3. **Effective Kc by month** = AETI / ET0, compared with the FAO-56 value in
   `saqi/data/crops.yaml`. This is the number that would replace the unverified "no
   arid-climate adjustment" assumption.

**Caveat:** satellite ET measures the water the crop **consumed**. It is not the water
**pumped**. Pumping also covers salt leaching, losses and over-irrigation, which is exactly
the gap Saqi measures with the meter photo. AETI also includes soil evaporation and any
understorey (fodder under palms), and 100 m pixels mix palms with paths and sand.

## Setup

1. Sign up for Earth Engine (non-commercial use is free): https://earthengine.google.com/
   and register a Google Cloud project for it.
2. Install the client and log in:
   ```bash
   uv pip install earthengine-api      # or: pip install earthengine-api
   earthengine authenticate
   ```
3. Export WaPOR values for the farm polygons (`farms.geojson`):
   ```bash
   uv run python eval/et_validation/wapor_gee.py --project YOUR_GCP_PROJECT \
       --start 2023-01-01 --end 2025-12-31            # add --level L1 if L2 does not cover Liwa
   ```
   On the first run, check the printed band names, scale factors and units. The script
   assumes a scale factor of 0.1 and values in mm/day averaged over the dekad. Fix
   `DEFAULT_SCALE` if the metadata says otherwise. The asset IDs
   (`projects/UNFAO/wapor/v3/L2-AETI-D`, `L1-AETI-D`, `L1-RET-D`) should also be checked
   against the Earth Engine catalog.
4. Compare and write the report:
   ```bash
   uv run python eval/et_validation/compare.py
   ```
   This writes `eval/results/et_validation.md`, a `.json` and two PNG plots. Open-Meteo
   historical ET0 comes from the archive API (no key).

Pixels are masked to ESA WorldCover v200 "tree cover", so sand between farm blocks does not
pull the average down.

## Without Earth Engine (implemented)

`uv sync --extra wapor && uv run python eval/et_validation/wapor_cog.py` finds the files
through the FAO catalogue API and reads only small windows from them.

## Farm polygons

See `docs/et_validation_farms.md` for the 7 polygons and why each was chosen.
