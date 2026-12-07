# Satellite check via Google Earth Engine (backup route, never run)

You don't need this file to reproduce the results. The satellite check now runs straight
from FAO's public WaPOR v3 files:

```bash
uv sync --extra wapor
uv run python eval/et_validation/wapor_cog.py
```

That script finds the files through FAO's catalogue API and reads only small windows of
them. Its results are in `eval/results/et_validation.md`.

I wrote the Earth Engine scripts below first, before I knew the public files were
available, and I didn't have an Earth Engine account to run them. I've kept them as a
second route. They add one thing the public-file version doesn't: a tree-cover mask that
drops sand pixels between farm blocks.

## What it checks

The comparison is the same as in `wapor_cog.py`:

1. FAO-56 crop need for mature date palms (Kc mid 0.95 × Open-Meteo historical ET0) against
   WaPOR v3 actual evapotranspiration and interception (AETI), dekad by dekad, 2023–2025,
   on 7 palm-dominated farm blocks in the Liwa Crescent.
2. Open-Meteo ET0 against WaPOR reference ET (RET) at the same places.
3. Effective Kc by month (AETI / ET0), against the FAO-56 value in `saqi/data/crops.yaml`.

Satellite ET measures the water the crop used, not the water pumped. Pumping also covers
salt leaching, losses and over-irrigation, and that gap is what Saqi's meter photo measures.
AETI also includes evaporation from the soil and anything growing under the palms.

## Running it

1. Sign up for Earth Engine at https://earthengine.google.com/ (free for non-commercial
   use) and register a Google Cloud project for it.
2. Install the client and log in:
   ```bash
   uv sync --extra gee           # or: pip install earthengine-api
   earthengine authenticate
   ```
3. Export WaPOR values for the farm polygons in `farms.geojson`:
   ```bash
   uv run python eval/et_validation/wapor_gee.py --project YOUR_GCP_PROJECT \
       --start 2023-01-01 --end 2025-12-31            # add --level L1 if L2 does not cover Liwa
   ```
   On the first run, check the band names, scale factors and units it prints. The script
   assumes a scale factor of 0.1 and values in mm/day averaged over each dekad; change
   `DEFAULT_SCALE` if the metadata disagrees. Check the asset IDs
   (`projects/UNFAO/wapor/v3/L2-AETI-D`, `L1-AETI-D`, `L1-RET-D`) against the Earth Engine
   catalogue too.
4. Build the report:
   ```bash
   uv run python eval/et_validation/compare.py
   ```
   This writes `eval/results/et_validation.md`, a `.json` and two PNG plots, replacing the
   results from `wapor_cog.py`. Historical ET0 comes from Open-Meteo's archive API (no key
   needed).

The polygons, and why I chose each one, are in `docs/et_validation_farms.md`.
