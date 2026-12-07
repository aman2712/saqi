# Saqi (ساقي)

Saqi is a WhatsApp assistant for farms in Liwa and the wider Al Dhafra region of Abu Dhabi.
Each day a farm worker sends a photo of the well's water meter. Saqi reads the number,
subtracts yesterday's reading to get the water pumped, and compares it with what the crop
needed that day. Crop need comes from the FAO-56 method and live weather. Saqi then
replies with how long to run the pump tomorrow. A weekly photo of a low-cost EC meter tracks
well salinity, and Saqi adds the extra water needed to flush salt below the roots (FAO-29).
Replies will come as text and voice in Arabic, Hindi, Urdu, Bengali or Malayalam. The owner
gets a weekly summary. One rule runs through the design: the language model never makes up
numbers. Every figure comes from a deterministic engine that cites its sources.

This repository is the first piece of work for Tatweer Hackathon Edition 2, Track 1:
Environment (Check-in 2). It contains the water-need engine, the meter-photo reader and a
first evaluation of the reader.

## The problem in Al Dhafra

Groundwater under the Liwa Crescent fell by up to 14 m over 12 years
([EAD Groundwater Atlas, reported by Khaleej Times, 2019](https://www.khaleejtimes.com/nation/abu-dhabi/groundwater-atlas-to-help-conservation-in-abu-dhabi)).
The same atlas counts 118,183 water wells in the emirate of Abu Dhabi, 38,507 of them in
Al Dhafra
([Khaleej Times, 2019](https://www.khaleejtimes.com/nation/abu-dhabi/groundwater-atlas-to-help-conservation-in-abu-dhabi)).
The Environment Agency – Abu Dhabi (EAD) names saline groundwater and flood irrigation in
Al Dhafra as drivers of soil salinity
([Gulf News](https://gulfnews.com/uae/environment/abu-dhabi-turns-to-artificial-intelligence-to-tackle-soil-salinity-crisis-1.500278606)).
Research found that farms apply about 3 times the water their crops need
([The National, 25 Feb 2022](https://www.thenationalnews.com/uae/environment/2022/02/25/software-could-help-to-save-up-to-80-per-cent-of-water-used-on-uae-farms/)).
AI smart meters cover only about 80 farms, in Al Wathba, and need new hardware
([Abu Dhabi Department of Energy](https://www.doe.gov.ae/en/Media-Centre/News/Abu-Dhabi-Department-of-Energy-and-Abu-Dhabi-Agriculture-and-Food-Safety-Authority-Launch)).
ADAFSA's Ghars platform offers AI chatbots and general irrigation calculators, not guidance
for a specific farm
([WAM, 21 Oct 2025](https://www.wam.ae/en/article/bmbeo36-adafsa-launches-ghars-educational-platform%E2%80%9D-global)).
On most farms, nobody compares what the well pumped with what the crop needed.

## How Saqi works

Solid green boxes are built in this repository. Grey dashed boxes are planned.

```mermaid
flowchart LR
    W["WhatsApp message<br/>meter photo, EC photo, voice<br/>(planned)"] --> H["Webhook<br/>(planned)"]
    H --> MR["Meter reader<br/>Claude vision + validation rules<br/>(built)"]
    H --> ER["EC meter reader<br/>(planned)"]
    OM["Open-Meteo ET0<br/>(built)"] --> E
    MR --> E["Water-need engine<br/>FAO-56 + FAO-29<br/>(built)"]
    ER --> E
    E --> A["Advisor agent<br/>with farm memory<br/>(planned)"]
    A --> R["Reply: text + voice<br/>Arabic, Hindi, Urdu, Bengali, Malayalam<br/>(planned)"]
    ER -. "anonymised readings" .-> M["Groundwater salinity map<br/>Gaussian process + uncertainty<br/>(method built and tested on 2018 wells;<br/>live data planned)"]

    classDef built fill:#d4f4dd,stroke:#2e7d32,color:#000
    classDef planned fill:#eeeeee,stroke:#9e9e9e,stroke-dasharray:4 3,color:#000
    class MR,E,OM built
    class W,H,ER,A,R,M planned
```

## What's in this repo today

| Part | Files | Status |
|---|---|---|
| Water-need engine | `saqi/water_need.py`, `saqi/salinity.py`, `saqi/et0.py`, `saqi/units.py`, `saqi/data/*.yaml` | Built, unit-tested |
| Command-line demo | `saqi/demo.py` | Built |
| Meter reader | `saqi/meter_reader.py`, `saqi/image_prep.py`, `saqi/validation.py` | Built, evaluated |
| Synthetic meter photos | `eval/synthetic/generate.py` | Built, deterministic |
| Dataset adapters | `eval/datasets/` | Toloka and synthetic used. Hangzhou written but not yet run (see below) |
| Evaluation | `eval/meter_reader_eval.py`, `eval/metrics.py`, `eval/results/` | Built, results below |
| Salinity map | `saqi/salinity_map.py`, `eval/salinity_map_eval.py` | Built, evaluated on real Al Dhafra wells |
| Liwa well data | `data_sources/liwa_wells/` (committed, CC BY), `data_sources/ead_baseline/` (parser only) | Built |
| Satellite ET check | `eval/et_validation/wapor_cog.py` (public WaPOR v3 files) | Built and run, results below |
| Farm meter state | `saqi/farm_state.py` (first-reading confirmation, digit-count rule) | Built, tested |
| Constants and sources | `docs/assumptions.md` | Every number with its source |

### Setup

Python 3.11+ and [uv](https://docs.astral.sh/uv/) (or pip).

```bash
uv sync --extra kaggle          # or: pip install -e ".[kaggle]" pytest ruff
cp .env.example .env            # add ANTHROPIC_API_KEY (needed only for the meter reader)
uv run pytest                   # 93 tests, no network needed
uv run ruff check .
```

### Run the water-need engine

```bash
uv run python -m saqi.demo --palms 200 --spacing 8 --crop date_palm --ecw 6 \
    --irrigation drip --pumped 41 --pump-flow 15
# offline: add --et0 4.2 to skip the Open-Meteo call
```

The demo prints every step. On 7 Dec 2026 at Mezaira'a, Open-Meteo gave ET0 = 3.42 mm/day,
and 200 mature palms on 8 m spacing, with drip irrigation and well water at 6 dS/m, needed
51.0 m³. If the meter showed 41 m³ pumped, that is 20 % **under**-irrigation, and the pump
should run 3 h 24 min at 15 m³/h. Crops available: `date_palm`, `tomato`, `cucumber`,
`rhodes_grass` (Rhodes grass values are proxies; see `docs/assumptions.md`).

### Run the meter reader

```python
from saqi.env import load_dotenv
from saqi.meter_reader import read_meter
from saqi.validation import validate_reading

load_dotenv()  # reads ANTHROPIC_API_KEY from .env
reading = read_meter("photo.jpg")  # EXIF/GPS is stripped before upload
checked = validate_reading(reading, previous_value=1000.0, pump_flow_m3_per_h=15)
print(checked.reading, checked.pumped_m3)
```

The model is `claude-opus-5-5` by default. Change it with `SAQI_READER_MODEL` and the effort
with `SAQI_READER_EFFORT`. The model only transcribes the digit strings. The number is built
from those strings in code, then checked by rules in `saqi/validation.py`:
- the reading must not go backwards;
- it must not rise faster than the pump can deliver;
- the model's confidence must be at least 0.80;
- a farm's **first** reading is never used until the farm confirms it ("I read 48,312 m³. Is
  that correct? Reply YES or send a new photo");
- after that, a reading whose count of whole or decimal digits differs from the confirmed
  meter is sent back for a retake (`digit_count_mismatch`).

### Run the evaluation

```bash
uv run python eval/synthetic/generate.py                     # 300 images -> data/synthetic/
uv run python eval/datasets/download_toloka.py               # needs Kaggle credentials
uv run python eval/datasets/download_hangzhou.py             # needs a Dryad token, or manual download
uv run python eval/meter_reader_eval.py --dataset all --n 200 --seed 42
uv run python eval/meter_reader_eval.py --dataset synthetic --n 300 --seed 42   # incl. farm_bulk

# salinity map on real wells
uv run python data_sources/ead_baseline/ead_baseline.py download                # CC BY-NC-ND, stays local
uv run python eval/salinity_map_eval.py

# satellite water-use check (public WaPOR v3 files, windowed reads)
uv sync --extra wapor
uv run python eval/et_validation/wapor_cog.py --start-year 2023 --end-year 2025
```

API responses are cached in `.cache/saqi/`, so a rerun of the same sample is free.

## First results

Meter reader: `claude-opus-5-5`, effort `low`, prompt `v1`, seed 42. Toloka is a seeded sample
of 200 images; the synthetic set is all 300 images. Full tables, results per condition and
the worst failures are in
[`eval/results/meter_reader_results.md`](eval/results/meter_reader_results.md).

| Dataset | Images | Exact match | Exact or ±1 in last digit | Accuracy of accepted numbers | Accepted (coverage) | Confidently wrong | …beyond ±1 last digit | Retake precision / recall | Cost per image |
|---|---|---|---|---|---|---|---|---|---|
| Synthetic, all conditions | 300 | 93.3 % | 93.3 % | 98.5 % | 94.8 % | 3 (1.0 %) | 3 (1.0 %) | 89.1 % / 100 % | $0.0094 |
| ↳ of which `farm_bulk` (Woltman bulk meter, dust / sun / sand) | 30 | 90.0 % | 90.0 % | 93.1 % | 96.7 % | 2 (6.7 %) | 2 (6.7 %) | n/a | $0.0093 |
| Synthetic + digit-count rule (meters of known layout) | 270 | 93.3 % | 93.3 % | 99.5 % | 93.8 % | 1 (0.4 %) | 1 (0.4 %) | 82.2 % / 100 % | $0.0095 |
| ↳ of which `farm_bulk` + digit-count rule | 30 | 90.0 % | 90.0 % | **100 %** | 90.0 % | **0** | **0** | n/a | $0.0093 |
| Toloka (household meters) | 200 | 56.0 % | 62.5 % | 86.8 % | 64.5 % | 17 (8.5 %) | 4 (2.0 %) | n/a | $0.0157 |
| Hangzhou (word-wheel) | – | not run yet | | | | | | | |

What these numbers say:

- **Synthetic set.** Rolling digits were read correctly 29 of 30 times. Every photo that
  needed a retake was flagged: 90 of 90 occluded, cropped or not-a-meter photos. Clocks and
  pressure gauges were all rejected as "not a meter". Blur caused most of the unnecessary
  retakes.
- **Farm bulk meters (synthetic).** A new style added for farm wells: large Woltman-type
  meters with 6–8 black wheels and red pointer dials (as distractors), outdoors, with a dust
  film, harsh sun or sand on the glass. 27 of 30 were read exactly. Both dangerous errors
  inserted an extra digit on an 8-wheel counter with sand on the glass (for example,
  02296570 read as 022965670). That makes the number about 10 times too large.
  **Fixed with two safeguards:** a farm's first reading always has to be confirmed by the
  farm, and after that the meter's digit count is known. Re-scoring the same model replies
  with the digit-count rule (each synthetic meter given its true layout, as if its first
  reading had been confirmed) turns both errors into retake requests: confidently wrong
  drops from 2 to 0, at the cost of coverage falling from 96.7 % to 90 %. Across the whole
  synthetic set it drops from 3 to 1. The one left is a red "3" read as "9" with the right
  digit count, which this rule cannot catch. Retake precision falls (89 % → 82 %) only
  because these misreads now count as "unexpected" retakes; the not-a-meter images, which
  have no layout, are also left out of that row.
- **Toloka.** These are real phone photos of household meters, in poor light, with dirty and
  scratched glass. Saqi accepted 64.5 % of photos and asked for a retake on the rest. Of the
  numbers it accepted, 86.8 % matched the label exactly. 13 of the 17 accepted-but-wrong
  numbers differ only by one in the last red digit, which on these meters is one litre. They
  come from a convention difference, not a misread. Saqi reports the lower digit of a wheel
  caught between two digits. The Toloka labels often use the upper one (we checked sample
  images by eye). The 4 larger errors are real misreads, up to 1 m³.
- **Cost and speed.** About 1–1.6 US cents and 2.5–3.2 s per photo.
- **Hangzhou.** Not run yet. Dryad only allows downloads with an account or API token. The
  download script, the parser (written from the dataset README) and a test for it are ready.

Total estimated API cost of all evaluation runs so far: **$5.98**.

## Tested on real Liwa data

> **The wells below were sampled in 2017–18. They do not show today's salinity.** This tests
> a method. In the pilot, Saqi's own weekly EC readings replace these wells.

**Can public well data tell one farm how salty its well is? No, and that is why Saqi
exists.** We built a salinity map from the best public data, a Gaussian-process model over
the 67 Al Dhafra wells in EAD's 2017–18 baseline survey. Then we checked how well it
predicts a well it has not seen. The typical error is about 9.3 dS/m. That is more than twice
the soil salinity at which date palms start to lose yield (threshold ECe 4 dS/m in
`saqi/data/crops.yaml`). In the Liwa Crescent alone, well water ranges from fresh to very
saline. A regional map cannot replace a measurement on the farm. So Saqi asks every farm for
a cheap weekly EC reading. The map is not accurate today; it improves with farm-level
reading density as those readings accumulate.

Leave-one-out test (each well predicted from all the others; Gaussian process on log EC,
Matérn + white-noise kernel). Full results:
[`eval/results/salinity_map_results.md`](eval/results/salinity_map_results.md).

| Wells | Method | RMSE (dS/m) | MAE (dS/m) | R² | RMSE of log(EC) | 90 % interval coverage |
|---|---|---|---|---|---|---|
| EAD baseline, Al Dhafra (67 wells, EC 1.1–40.9 dS/m) | **Gaussian process** | **9.33** | **6.54** | **0.06** | **0.71** | **84 %** |
| | Nearest well | 11.98 | 8.12 | −0.55 | 0.88 | – |
| | Overall mean | 9.78 | 8.18 | −0.03 | 0.90 | 88 % |
| EAD baseline, Liwa Crescent only (24 wells) | **Gaussian process** | 12.85 | **10.72** | −0.21 | **1.03** | 79 % |
| | Nearest well | 15.95 | 12.93 | −0.87 | 1.24 | – |
| | Overall mean | **12.18** | 10.89 | −0.09 | 1.15 | 83 % |
| Barbulescu et al. 2020 (41 Liwa wells) | not run: the article gives no per-well EC | | | | | |

- The map does clearly better than copying the nearest well. It does only slightly better
  than one regional average across Al Dhafra, and no better within the Liwa Crescent alone.
- Its 90 % intervals cover 79–84 % of wells: close to the target, but a little too narrow.
- **Choosing which well to measure next:** adding wells where the map is most uncertain
  gives the same error as adding wells at random. The difference is within the noise, so it
  is not an advantage. With either choice the error falls as wells are added (RMSE of log
  EC from 0.86 with 5 wells to 0.65 with 52), which is the case for dense farm-level
  readings (`eval/results/salinity_active_learning_ead_al_dhafra.png`).
- EAD's data is CC BY-NC-ND. It is read from a local copy, and only aggregate metrics are in
  this repository: no per-well values, coordinates or maps.

![Liwa well sampling locations](eval/results/liwa_wells_barbulescu2020.png)

*Sampling locations of 40 Liwa wells from Bărbulescu, Nazzal & Howari (2020), Water
12(10):2816, Table 1 (CC BY 3.0). Well B13 is left out: its published longitude is about
100 km from its neighbours and is probably a typo. The article publishes no per-well salinity
for these wells.*

**Satellite check of the water-need engine (FAO WaPOR v3, 2023–2025).** The engine's need
estimate was compared with FAO's satellite water-use maps on 7 palm-dominated Liwa farm
blocks (`docs/et_validation_farms.md`). Only small windows of the public files were read,
with no Earth Engine account needed. Full results:
[`eval/results/et_validation.md`](eval/results/et_validation.md).

| Check | Result |
|---|---|
| Open-Meteo ET0 (the engine's weather input) vs WaPOR reference ET | bias +0.13 mm/day, r = 0.99 over 756 farm-dekads: **consistent** |
| WaPOR actual ET over the 7 palm farms | 0.14–0.63 mm/day on average, effective Kc 0.02–0.09 (FAO-56: 0.95) |
| Same code on Nile Delta cropland (control) | effective Kc 0.55 (monthly 0.39–0.72): plausible |

The weather input checks out. WaPOR's actual-ET values for Liwa palms are implausibly low:
irrigated palms in a hyper-arid climate cannot live on a few percent of reference ET, and the
control shows the reading and scaling are right. WaPOR v3 does not resolve these small oasis
farms, so it cannot validate (or recalibrate) the crop factor. No Liwa-calibrated Kc was
added; the engine keeps FAO-56. Satellite ET measures the water a crop *consumed*, not the
water *pumped*, so this check could only ever test Saqi's need estimate, not over-irrigation.

**Regional salinity layer (EAD GroundwaterSalinity2016).** Not used. The layer's own metadata
on the Abu Dhabi SDI server says "For use by Abu Dhabi government entities only", so Saqi
does not query or store it.

## Limitations

- The evaluation so far uses household meters from Russia (Toloka), plus synthetic images
  (including synthetic farm bulk meters). It does not use photos of real bulk meters on UAE
  farm wells. The Hangzhou word-wheel set (China) is not run yet.
- The salinity map is tested on 2017–18 wells, not on current readings, and its intervals
  are slightly too narrow (79–84 % coverage for a 90 % interval). Public well data cannot
  predict one farm's salinity; the map is only expected to become useful as farm-level
  readings accumulate.
- The crop-need estimate is not yet validated against measured water use. WaPOR v3 confirms
  the ET0 weather input but does not resolve Liwa's farms, so the crop factor still relies on
  FAO-56. The pilot's metered pumping will be the real check.
- The digit-count rule only works after a farm has confirmed its first reading.
- Validation on real Al Dhafra farm meters will happen in the pilot (13–19 Dec 2026).
- Engine constants marked `verified: false` in `saqi/data/crops.yaml` still need checking.
  So does the source of the drip leaching formula (see `docs/assumptions.md`).
- Crop factors (Kc) come from FAO-56 Table 12 for a sub-humid climate and are not yet
  adjusted for Liwa's dry, windy conditions. The engine assumes full ground cover, no rain
  and default irrigation efficiencies.
- The synthetic images are made by our own code. Good results on them show the pipeline
  works. They do not prove field accuracy.

## Roadmap

- **11–12 Dec 2026:** advisor agent, farm memory, voice replies.
- **13–15 Dec 2026:** first 2 Al Dhafra farms.
- **16–19 Dec 2026:** pilot with 3–5 farms, first salinity map, video.

## Privacy

- Each farm's data stays with that farm. Only anonymised readings (salinity, approximate
  location) are combined, for the salinity map.
- Photos are stripped of all metadata (EXIF, including GPS) before they are sent to the
  vision model (`saqi/image_prep.py`).
- The repository holds no personal data: no photos of people, no names, no addresses and no
  GPS metadata. Third-party datasets and generated images are kept out of git
  (`.gitignore`). Secrets live in `.env`, which is never committed.

## Data sources and licences

| Source | Used for | Licence | In this repo? |
|---|---|---|---|
| Bărbulescu, Nazzal & Howari (2020), *Water* 12(10):2816, [doi:10.3390/w12102816](https://doi.org/10.3390/w12102816) | 41 Liwa well locations (Table 1) | CC BY 3.0 | Yes: `data_sources/liwa_wells/` with `SOURCE.md` (attribution, flags) |
| EAD Groundwater Quality Baseline Study 2017–18, via Batarseh et al. (2021), *Data in Brief*, [PMC8455979](https://pmc.ncbi.nlm.nih.gov/articles/PMC8455979/) | 145 wells with EC; salinity-map evaluation | CC BY-NC-ND 4.0 | No. Downloaded locally by `data_sources/ead_baseline/ead_baseline.py`; only derived metrics and a map are committed |
| EAD GroundwaterSalinity2016, Abu Dhabi SDI open-data MapServer, layer 165 | Not used | "For use by Abu Dhabi government entities only" | No, and not queried |
| Toloka Water Meters (Kaggle) | Meter-reader evaluation | CC BY-NC-ND 4.0 | No (download script) |
| Word-wheel water meter dataset, Hangzhou (Dryad) | Meter-reader evaluation (not run yet) | CC0 1.0 | No (download script) |
| Open-Meteo forecast and archive APIs | ET0 for the engine and the satellite check | CC BY 4.0 | Only one saved test response (`tests/fixtures/`) |
| FAO WaPOR v3, L2-AETI-D and L1-RET-D (public Cloud-Optimised GeoTIFFs, FAO) | Satellite water-use check | CC BY-NC-SA 3.0 IGO | No raw data. Derived aggregates in `eval/results/et_validation.*` carry the attribution and the same licence |
| The National, Gulf News, Abu Dhabi DoE, WAM (news reports) | Facts in "The problem in Al Dhafra" | News reports | Facts cited only |
| FAO-56, FAO-29 | Engine constants and formulas | FAO publications, cited | Values only, with sources |
| EAD Groundwater Atlas (via Khaleej Times, 2019) | Well counts, groundwater decline | News report | Facts cited only |

More detail on the meter-reader datasets and the FAO references:

- **Toloka Water Meters dataset.** 1,244 photos of household water meters, with the
  reading in the file name. Published on Kaggle as
  [`tapakah68/yandextoloka-water-meters-dataset`](https://www.kaggle.com/datasets/tapakah68/yandextoloka-water-meters-dataset).
  Licence: CC BY-NC-ND 4.0. It is not redistributed here. `eval/datasets/download_toloka.py`
  downloads it.
- **Word-wheel water meter dataset (Hangzhou).** Zhao, S., Gao, Y., Liu, F., Zhang, Y. and
  Li, J. *A comprehensive dataset for word-wheel water meter reading under challenging
  conditions.* Dryad, [doi:10.5061/dryad.7d7wm3860](https://doi.org/10.5061/dryad.7d7wm3860).
  Primary article: [doi:10.1038/s41597-026-06809-z](https://doi.org/10.1038/s41597-026-06809-z).
  Licence on Dryad: CC0 1.0. It is not copied here, and only the official 5-digit
  recognition test split is used.
- **Open-Meteo.** Forecast API, reference evapotranspiration `et0_fao_evapotranspiration`
  ([open-meteo.com](https://open-meteo.com/), CC BY 4.0 data). No API key needed.
- **FAO-56.** Allen, R.G., Pereira, L.S., Raes, D. and Smith, M. (1998). *Crop
  evapotranspiration.* FAO Irrigation and Drainage Paper 56.
- **FAO-29.** Ayers, R.S. and Westcot, D.W. (1985). *Water quality for agriculture.* FAO
  Irrigation and Drainage Paper 29 Rev. 1.

The code in this repository is MIT-licensed (`LICENSE`). The datasets keep their own
licences.

## AI tools

AI tools were used to build this project and are declared in [`AI_TOOLS.md`](AI_TOOLS.md).

## Author

Md Aman Khan (solo project).
