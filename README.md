# Saqi (ساقي)

Saqi is a WhatsApp assistant for farms in Liwa and the rest of Al Dhafra. A farm worker
sends a photo of the well's water meter each day. Saqi reads the number and subtracts
yesterday's reading to get the water pumped. It then compares that with what the crop needed
that day, worked out with the FAO-56 method and live weather. The reply says how long to run
the pump tomorrow. Once a week the worker also photographs a cheap EC meter dipped in the
well water. Saqi uses that salinity reading to add the extra water needed to flush salt below
the roots (FAO-29). Replies will come as text and voice in Arabic, Hindi, Urdu, Bengali or
Malayalam, and the owner gets a weekly summary.

The language model never makes up a number. It reads digits off photos and writes the
replies. Every figure in a reply comes from a deterministic engine, and every constant in
that engine has a source.

This repo is my entry for Tatweer Hackathon Edition 2, Track 1: Environment. It holds the
water-need engine, the meter-photo reader, the chat bot, and the tests I've run so far,
including some on real Liwa data.

## The problem in Al Dhafra

Groundwater under the Liwa Crescent fell by up to 14 m in 12 years
([EAD Groundwater Atlas, reported by Khaleej Times, 2019](https://www.khaleejtimes.com/nation/abu-dhabi/groundwater-atlas-to-help-conservation-in-abu-dhabi)).
The same atlas counts 118,183 water wells in the emirate, 38,507 of them in Al Dhafra
([Khaleej Times, 2019](https://www.khaleejtimes.com/nation/abu-dhabi/groundwater-atlas-to-help-conservation-in-abu-dhabi)).
The Environment Agency – Abu Dhabi (EAD) says saline groundwater and flood irrigation in
Al Dhafra are making the soil saltier
([Gulf News](https://gulfnews.com/uae/environment/abu-dhabi-turns-to-artificial-intelligence-to-tackle-soil-salinity-crisis-1.500278606)).
Its soil monitoring puts about 60 % of Al Dhafra's surface-soil samples in the "very high
salinity" class, above 40 dS/m (same source).
Sap-flow studies on UAE date palms found farmers using nearly three times the water the trees
need
([The National, 25 Feb 2022](https://www.thenationalnews.com/uae/environment/2022/02/25/software-could-help-to-save-up-to-80-per-cent-of-water-used-on-uae-farms/)).
The AI smart meters that exist cover about 80 farms in Al Wathba, and each farm needs new
hardware
([Abu Dhabi Department of Energy](https://www.doe.gov.ae/en/Media-Centre/News/Abu-Dhabi-Department-of-Energy-and-Abu-Dhabi-Agriculture-and-Food-Safety-Authority-Launch)).
ADAFSA's Ghars platform has AI chatbots and irrigation calculators, but they give general
answers, not advice for a particular farm
([WAM, 21 Oct 2025](https://www.wam.ae/en/article/bmbeo36-adafsa-launches-ghars-educational-platform%E2%80%9D-global)).

On most farms, nobody compares what the well pumped with what the crop needed. Saqi is
built to make that comparison every day.

## How Saqi works

Green boxes exist in this repo. Grey dashed boxes are planned. The bot also runs on Telegram,
which is where it was tested with people.

```mermaid
flowchart LR
    W["WhatsApp message<br/>text, meter photo, EC photo<br/>(built; voice planned)"] --> H["Twilio webhook<br/>+ conversation state<br/>(built)"]
    H --> MR["Meter reader<br/>Claude vision + validation rules<br/>(built)"]
    H --> ER["EC meter reader<br/>(built)"]
    OM["Open-Meteo ET0<br/>(built)"] --> E
    MR --> E["Water-need engine<br/>FAO-56 + FAO-29<br/>(built)"]
    ER --> E
    E --> A["Reply writer<br/>language model + number-grounding guard<br/>(built)"]
    A --> R["Reply: text in English, Arabic, Hindi<br/>(built; voice, Urdu, Bengali,<br/>Malayalam planned)"]
    ER -. "anonymised readings" .-> M["Groundwater salinity map<br/>Gaussian process + uncertainty<br/>(method built and tested on 2018 wells;<br/>live data planned)"]

    classDef built fill:#d4f4dd,stroke:#2e7d32,color:#000
    classDef planned fill:#eeeeee,stroke:#9e9e9e,stroke-dasharray:4 3,color:#000
    class W,H,MR,ER,E,OM,A,R built
    class M planned
```

## What's in the repo

| Part | Files | Status |
|---|---|---|
| Water-need engine | `saqi/water_need.py`, `saqi/salinity.py`, `saqi/et0.py`, `saqi/units.py`, `saqi/data/*.yaml` | Built, unit-tested |
| Command-line demo | `saqi/demo.py` | Built |
| Meter reader | `saqi/meter_reader.py`, `saqi/image_prep.py`, `saqi/validation.py` | Built, evaluated |
| Farm meter state | `saqi/farm_state.py` (first-reading confirmation, digit-count rule) | Built, tested |
| Synthetic meter photos | `eval/synthetic/generate.py` | Built, deterministic |
| Dataset adapters | `eval/datasets/` | Toloka and synthetic |
| Meter-reader evaluation | `eval/meter_reader_eval.py`, `eval/metrics.py` | Built, results below |
| Salinity map | `saqi/salinity_map.py`, `eval/salinity_map_eval.py` | Built, tested on real Al Dhafra wells |
| Liwa well data | `data_sources/liwa_wells/` (committed, CC BY), `data_sources/ead_baseline/` (parser only) | Built |
| Satellite water-use check | `eval/et_validation/wapor_cog.py` | Built and run, results below |
| Constants and their sources | `docs/assumptions.md` | Every number has a source |
| Chat bot (WhatsApp, Telegram) | `saqi/bot/` (channels, conversation, storage, grounding guard), `saqi/bot/strings/*.yaml` | Built; automated tests, and two Telegram sessions with people ([reports](docs/testing/TESTING.md)) |
| Live chat on the website | `saqi/bot/web.py`, `site/live.html` | Built, tested locally; hosting steps in [docs/web_chat.md](docs/web_chat.md) |
| EC meter reader | `saqi/ec_reader.py` | Built, unit-tested (not yet evaluated on real EC meter photos) |
| Bot scripts | `scripts/run_bot.sh`, `scripts/fake_whatsapp.py`, `scripts/session_stats.py`, `scripts/export_transcripts.py`, `scripts/i18n_review.py` | Built |

### Setup

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/) (pip works too).

```bash
uv sync --extra kaggle          # or: pip install -e ".[kaggle]" pytest ruff
cp .env.example .env            # add ANTHROPIC_API_KEY (only the meter reader needs it)
uv run pytest                   # all tests, no network needed
node site/tests/parity.test.mjs # JS engine matches the Python engine
uv run ruff check .
```

### Run the water-need engine

```bash
uv run python -m saqi.demo --palms 200 --spacing 8 --crop date_palm --ecw 6 \
    --irrigation drip --pumped 41 --pump-flow 15
# offline: add --et0 4.2 to skip the Open-Meteo call
```

The demo prints every step of the calculation. On 7 Dec 2026, Open-Meteo gave an ET0 of
3.42 mm/day at Mezaira'a. For 200 mature palms on 8 m spacing, drip-irrigated with 6 dS/m
well water, the engine asks for 51.0 m³. If the meter showed 41 m³, the farm under-watered
by 20 %, and the pump should run 3 h 24 min at 15 m³/h. The crops so far are `date_palm`,
`tomato`, `cucumber` and `rhodes_grass`. The Rhodes grass numbers are stand-ins; see
`docs/assumptions.md`.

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

The default model is `claude-opus-5-5`. You can change it with `SAQI_READER_MODEL`, and the
effort with `SAQI_READER_EFFORT`. The model only copies down the digits it sees. Code turns
them into a number, and `saqi/validation.py` checks it:

- A reading can't be lower than the last one, because meters only count up.
- It can't rise faster than the pump can deliver.
- The model's confidence has to be at least 0.80.
- A farm's first reading is held back until someone on the farm confirms it ("I read
  48,312 m³. Is that correct? Reply YES or send a new photo").
- After that, Saqi knows how many whole and decimal digits the meter has. A reading with a
  different count is sent back for a retake (`digit_count_mismatch`).

### Run the evaluations

```bash
uv run python eval/synthetic/generate.py                     # 300 images -> data/synthetic/
uv run python eval/datasets/download_toloka.py               # needs Kaggle credentials
uv run python eval/meter_reader_eval.py --dataset all --n 200 --seed 42
uv run python eval/meter_reader_eval.py --dataset synthetic --n 300 --seed 42   # incl. farm_bulk

# salinity map on real wells
uv run python data_sources/ead_baseline/ead_baseline.py download                # CC BY-NC-ND, stays local
uv run python eval/salinity_map_eval.py

# satellite water-use check (public WaPOR v3 files, windowed reads)
uv sync --extra wapor
uv run python eval/et_validation/wapor_cog.py --start-year 2023 --end-year 2025
```

API responses are cached in `.cache/saqi/`, so running the same sample again costs nothing.

## The chat bot

A farm worker talks to Saqi in a chat app. On WhatsApp, the bot runs on a laptop (FastAPI + uvicorn) behind a
temporary public tunnel and uses the Twilio WhatsApp Sandbox. The same bot also answers in the
chat on the [website](https://aman2712.github.io/saqi/live.html), hosted separately on Vercel.

```mermaid
sequenceDiagram
    participant U as Farm worker (WhatsApp)
    participant T as Twilio
    participant B as Saqi bot (FastAPI)
    participant R as Meter / EC reader (Claude vision)
    participant E as Engine (FAO-56 / FAO-29 + Open-Meteo)
    participant L as Language model
    U->>T: photo of the meter
    T->>B: POST /twilio/whatsapp (signed)
    B-->>T: 200, empty TwiML (at once)
    B->>T: download photo (Basic auth), strip EXIF
    B->>R: read digits
    R-->>B: digits + confidence
    B->>B: convert to m³, validation rules (never down, pump capacity, digit count, first YES)
    B->>E: pumped m³, farm profile, today's ET0
    E-->>B: need, over/under %, pump time, salt water
    B->>L: reference reply with {placeholders}, no numbers
    L-->>B: friendly text with {placeholders}
    B->>B: fill placeholders, check every number (guard)
    B->>T: reply (REST Messages API)
    T->>U: reply
```

- **Answer fast, work in the background.** The webhook checks Twilio's signature, answers
  with an empty TwiML 200 at once, and handles the message in a background task (in order, one
  message at a time per sender). Replies go out through Twilio's REST API, so a slow vision
  call never hits Twilio's 15-second timeout. Duplicate deliveries (same `MessageSid`) are
  ignored.
- **Same reader, same rules.** Photos go through `saqi/meter_reader.py` and
  `saqi/validation.py`, the code the evaluations measure.
- **Meter units.** Readings in US gallons or litres are converted to m³ before any rule or
  calculation, and the confirmation shows both numbers. If the unit can't be read, the bot
  asks. The original value and unit are stored too.
- **Checks.** The first reading is held until the farm replies YES.
  Later readings must not go down, must not exceed what the pump can deliver in the time
  since the last reading, and must have the confirmed number of digits. Each failure gets one
  concrete retake tip.
- **The language model does two small jobs.** It works out what free text means when the
  deterministic parsers find nothing ("my pump does about 15 cubic metres an hour"), and it
  rewrites the engine's result as a short, friendly message in English, Arabic or Hindi.
  Any number it extracts must be one the user typed. It never sees the numbers it writes about.
- **Never silent.** If the vision model, Open-Meteo or Twilio's media download fails, the
  user gets a short apology and what to do next. A crash still produces an apology.

### Number-grounding guard

No number reaches a farmer unless the engine or the reader produced it
(`saqi/bot/grounding.py`).

1. Code turns the engine's output into named facts: `pumped = 41 m³`, `need = 51.0 m³`,
   `diff_pct = 20 %`, `run_time = 3 h 24 min`, and so on.
2. The language model gets a reference reply with a `{placeholder}` for every number, the
   placeholder names and their meanings, but **not the values**. It must write
   `{run_time}`, never "3 h 24 min".
3. Code fills in each placeholder with the formatted value, in bold.
4. A final check pulls every number out of the finished text (ASCII, Arabic-Indic and
   Devanagari digits, thousands separators, decimal commas, even the "3" in "m3"). Each one
   must equal a fact, allowing for the rounding shown ("51" passes for 51.04; "52" fails).
5. If anything fails (an invented number, an unknown or missing placeholder, more than five
   lines), the bot sends the YAML template instead and logs a `guard_failure` event. The
   templates pass the same check, and the tests prove it for every language and case.

For example, if the model adds "ideally before 9 am", the guard finds the `9`, which is not a
fact, and the farmer gets the template. The tests feed the guard invented numbers in English,
Arabic-Indic and Devanagari digits, and every one is caught
(`tests/test_bot_grounding.py`).

### Run the bot

```bash
uv sync
cp .env.example .env           # fill in ANTHROPIC_API_KEY, TWILIO_*, SAQI_PHONE_SALT
uv run python -m saqi.bot.settings --check   # preflight
scripts/run_bot.sh             # starts a tunnel + the server, prints the webhook URL
```

Rehearse without a phone (replies stay in memory, nothing goes to Twilio):

```bash
SAQI_SEND_MODE=log TUNNEL=none scripts/run_bot.sh
uv run python scripts/fake_whatsapp.py --script demo              # or --lang ar / --lang hi
uv run python scripts/fake_whatsapp.py                            # interactive
```

Testing evidence (export before a tester sends DELETE):

```bash
uv run python scripts/session_stats.py                            # find farm ids
uv run python scripts/session_stats.py --farms 3 5 --out docs/testing/session_stats.md
uv run python scripts/export_transcripts.py --farms 3 5           # docs/testing/transcripts/
uv run python scripts/i18n_review.py                              # docs/i18n_review.md
```

### Telegram

The same bot also runs on Telegram: same conversation, reader, engine, guard and storage, with
long polling instead of a webhook, so no tunnel is needed and there is no message cap. Create a
bot with @BotFather (`/newbot`), put the token in `.env` as `TELEGRAM_BOT_TOKEN`, then:

```bash
uv run python -m saqi.bot.telegram --check   # verifies the token and prints the bot's link
uv run python -m saqi.bot.telegram           # run it while people use it
```

WhatsApp remains the target channel. The Twilio trial account could not be upgraded, so the
sessions with people ran on Telegram.

### Test it yourself

1. Ask me for the bot's Telegram link, open it and press **Start**.
2. Pick a language and type **DEMO**. This loads a simulated farm (200 date palms at
   Mezaira'a, Liwa) that uses real Liwa weather.
3. Send a photo of any water meter. No meter? Type **SAMPLE** and forward the photo back.
4. Reply **YES**, then type **SIMULATE 41** to add a simulated day of pumping.
5. Try **EC 7.2**, **STATUS** and **HELP**. Type **DELETE** to erase everything Saqi stored.

The bot only answers while the computer running it is on.

## Demo website

A static site in `site/` lets judges try Saqi in a browser, with nothing to install:

- a water-need calculator that fetches today's ET0 from Open-Meteo and shows every step;
- a replay of one farm's week on WhatsApp, built from the meter reader's real outputs on our
  synthetic meter photos;
- the results on this page, generated from `eval/results/*.json`.

The calculator runs a JavaScript port of the engine (`site/js/engine.js`). A parity test
(`node site/tests/parity.test.mjs`) checks it against 67 cases exported from the Python
engine; they match exactly. To try it locally:

```bash
uv run python scripts/build_site.py      # regenerate the site's data from the repo
cd site && python -m http.server 8000    # then open http://localhost:8000
```

`.github/workflows/pages.yml` builds and deploys the site on every push to `main`, at
https://aman2712.github.io/saqi/ once Pages is switched on (Settings → Pages → Source:
GitHub Actions). The demo images and recorded reader outputs come from
`scripts/make_demo_assets.py`, which needs the API, so they're committed rather than rebuilt
in CI.

## Meter reader results

All runs use `claude-opus-5-5` at effort `low`, prompt `v1` and seed 42. Toloka is a seeded
sample of 200 images. The synthetic set is all 300 images. The full tables, results per
condition and the worst failures are in
[`eval/results/meter_reader_results.md`](eval/results/meter_reader_results.md).

| Dataset | Images | Exact match | Exact or ±1 in last digit | Accuracy of accepted numbers | Accepted (coverage) | Confidently wrong | …beyond ±1 last digit | Retake precision / recall | Cost per image |
|---|---|---|---|---|---|---|---|---|---|
| Synthetic, all conditions | 300 | 93.3 % | 93.3 % | 98.5 % | 94.8 % | 3 (1.0 %) | 3 (1.0 %) | 89.1 % / 100 % | $0.0094 |
| ↳ of which `farm_bulk` (Woltman bulk meter, dust / sun / sand) | 30 | 90.0 % | 90.0 % | 93.1 % | 96.7 % | 2 (6.7 %) | 2 (6.7 %) | n/a | $0.0093 |
| Synthetic + digit-count rule (meters of known layout) | 270 | 93.3 % | 93.3 % | 99.5 % | 93.8 % | 1 (0.4 %) | 1 (0.4 %) | 82.2 % / 100 % | $0.0095 |
| ↳ of which `farm_bulk` + digit-count rule | 30 | 90.0 % | 90.0 % | 100 % | 90.0 % | 0 | 0 | n/a | $0.0093 |
| Toloka (household meters) | 200 | 56.0 % | 62.5 % | 86.8 % | 64.5 % | 17 (8.5 %) | 4 (2.0 %) | n/a | $0.0157 |

"Confidently wrong" is the failure I worry about most. It means Saqi accepted a number that
was wrong, or accepted a number from a photo it should have rejected.

On the synthetic images, the reader got 29 of 30 rolling digits right. It flagged all 90
photos that needed a retake: occluded counters, cropped counters, and things that aren't
meters at all. Clocks and pressure gauges were all rejected. Most of the retakes it didn't
need to ask for came from blurred photos.

The `farm_bulk` style imitates what's actually on a Liwa well. It's a large Woltman-type
meter with 6–8 black wheels and red pointer dials that the model should ignore, photographed
outdoors with dust, harsh sun or sand on the glass. The reader got 27 of 30 exactly right. The
two errors it accepted had the same cause: on an 8-wheel counter with sand on the glass, it
added a digit, for example reading 02296570 as 022965670. That makes the number roughly ten
times too large, and the pump-capacity rule can't catch it on a farm's first reading.

So I added two safeguards. A farm's first reading always has to be confirmed by the farm.
After that, Saqi knows the meter's digit count and rejects readings that don't match it. I
re-scored the same model replies with each synthetic meter's true layout, as if its first
reading had been confirmed. Both bulk-meter errors became retake requests, and coverage fell
from 96.7 % to 90 %. Across the whole synthetic set, confidently wrong answers went from 3 to
1. The one left is a red 3 read as a 9, which has the right number of digits, so this rule
can't help. Retake precision drops from 89 % to 82 %, but only because those caught misreads
now count as retakes the test didn't expect. The not-a-meter photos have no digit layout, so
they're left out of that row.

Toloka is harder: real phone photos of household meters, often dark, dirty or scratched.
Saqi accepted 64.5 % of them and asked for a retake on the rest. 86.8 % of the accepted
numbers matched the label exactly. Of the 17 wrong ones, 13 differ by one in the last red
digit, which on these meters is a single litre. That's a labelling convention, not a misread.
When a wheel is caught between two digits, Saqi reports the lower one, and the Toloka
annotators often wrote the upper one (I checked sample images by eye). The other 4 are real
misreads, off by up to 1 m³.

Each photo costs about 1 to 1.6 US cents and takes 2.5 to 3.2 seconds.

All evaluation runs so far cost an estimated $5.98 in API calls.

## Tested on real Liwa data

> The wells below were sampled in 2017–18. They don't show today's salinity. This section
> tests a method, and in the pilot Saqi's own weekly EC readings will replace these wells.

I wanted to know whether public well data could tell a single farm how salty its well is. It
can't. I built a salinity map from the best public data I could find: a Gaussian-process
model over the 67 Al Dhafra wells in EAD's 2017–18 baseline survey. Then I asked it to
predict each well from all the others. The typical error was about 9.3 dS/m. Date palms start
losing yield at a soil salinity of 4 dS/m (the threshold in `saqi/data/crops.yaml`), so the
map's error is more than twice the level that matters. Even within the Liwa Crescent, wells
range from fresh to very saline.

A regional map can't stand in for a measurement on the farm, so Saqi asks every farm for a
cheap weekly EC reading. The map isn't accurate today. It gets better as farm-level readings
get denser.

The test is leave-one-out: each well is predicted from all the others, with a Gaussian process
on log EC and a Matérn plus white-noise kernel. Full results are in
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

The map clearly beats copying the nearest well. Against a single regional average it barely
wins across Al Dhafra and doesn't win at all inside the Liwa Crescent. Its 90 % intervals
cover 79–84 % of wells, so they're close to the target but a bit too narrow.

I also tried choosing the next well to sample where the map is least certain, rather than at
random. It made no difference beyond the noise, so I don't count it as an advantage. Either
way, the error fell as wells were added: RMSE of log EC went from 0.86 with 5 wells to 0.65
with 52 (`eval/results/salinity_active_learning_ead_al_dhafra.png`). That trend is the
reason to collect dense farm-level readings.

EAD's data is licensed CC BY-NC-ND. I read it from a local copy, and the repo holds only
aggregate metrics, with no per-well values, coordinates or maps.

![Liwa well sampling locations](eval/results/liwa_wells_barbulescu2020.png)

*Sampling locations of 40 Liwa wells from Bărbulescu, Nazzal & Howari (2020), Water
12(10):2816, Table 1 (CC BY 3.0). Well B13 is left out: its published longitude is about
100 km from its neighbours and is probably a typo. The article doesn't publish salinity for
individual wells.*

### Satellite check of the water-need engine

I compared the engine's water-need estimate with FAO's WaPOR v3 satellite maps for 2023–2025,
on 7 palm-dominated farm blocks in Liwa (`docs/et_validation_farms.md`). The script reads small
windows of FAO's public files, so no Earth Engine account is needed. Full results are in
[`eval/results/et_validation.md`](eval/results/et_validation.md).

| Check | Result |
|---|---|
| Open-Meteo ET0 (the engine's weather input) vs WaPOR reference ET | bias +0.13 mm/day, r = 0.99 over 756 farm-dekads |
| WaPOR actual ET over the 7 palm farms | 0.14–0.63 mm/day on average, effective Kc 0.02–0.09 (FAO-56: 0.95) |
| Same code on Nile Delta cropland (control) | effective Kc 0.55 (monthly 0.39–0.72) |

The weather input holds up well. WaPOR's actual ET for the Liwa palms, though, is far too
low. Irrigated palms in this climate can't survive on a few percent of reference ET, and the
Nile Delta control shows the files are being read and scaled correctly. WaPOR v3 just doesn't
resolve farms this small, so it can't check or recalibrate the crop factor. I didn't add a
Liwa-calibrated Kc, and the engine keeps the FAO-56 value. Even a good satellite product would
only measure the water the crop used, not the water pumped, so it could check Saqi's need
estimate but never the over-irrigation.

### EAD's regional salinity layer

I didn't use EAD's GroundwaterSalinity2016 layer. Its metadata on the Abu Dhabi SDI server
says "For use by Abu Dhabi government entities only", so Saqi neither queries nor stores it.

## Limitations

- The meter reader has been tested on household meters from Russia (Toloka) and on synthetic
  images, including synthetic farm bulk meters, but not on photos of real bulk meters on UAE
  farm wells.
- The salinity map was tested on 2017–18 wells, not current readings, and its intervals are a
  bit too narrow (79–84 % coverage where 90 % is the target). Public well data can't predict
  one farm's salinity. The map only becomes useful once farm readings build up.
- The crop-need estimate hasn't been checked against measured water use. WaPOR confirms the
  weather input but can't see Liwa's farms, so the crop factor still comes from FAO-56. The
  pilot's metered pumping will be the real test.
- The digit-count rule only works once a farm has confirmed its first reading.
- Real Al Dhafra farm meters will be tested during the pilot (13–19 Dec 2026).
- Constants marked `verified: false` in `saqi/data/crops.yaml` still need checking, and so
  does the source of the drip leaching formula (see `docs/assumptions.md`).
- The crop factors (Kc) come from FAO-56 Table 12, which assumes a sub-humid climate. I haven't
  adjusted them for Liwa's dry, windy conditions yet. The engine also assumes full ground cover,
  no rain and default irrigation efficiencies.
- I made the synthetic images myself. Good scores on them show the pipeline works, not that it
  will work in the field.
- The WhatsApp and Telegram bots run on a laptop and only answer while it is on. The chat on
  the website runs on Vercel's free plan and is always available, within its usage limits
  ([docs/web_chat.md](docs/web_chat.md)). Voice notes get a "please type" reply. The EC-meter photo reader hasn't been evaluated on real EC meters, so every
  photo-read EC value is confirmed by the farm before it is used.
- A farm that skips the pump-flow question gets no pump times and no pump-capacity check.
- Meter units other than m³, litres and US gallons aren't supported. Unit conversion has been
  checked on one real gallon-meter photo, not across a set of meters.
- The Arabic and Hindi strings haven't been checked by native speakers yet
  (`docs/i18n_review.md`).

## Roadmap

- Fix the open tester findings (photo retakes, the salt warnings) and check the salt-flush
  allowance for bubblers.
- Decide how to treat partly wetted, partly covered ground in the crop-need estimate.
- 16–19 Dec 2026: pilot on 3–5 farms, first salinity map, video.
- Later: voice replies, more languages, an owner's weekly summary.

## Privacy

Each farm's data stays with that farm. Only anonymised readings (salinity and a rough
location) are pooled for the salinity map. Photos are stripped of all metadata, including GPS,
before they go to the vision model (`saqi/image_prep.py`).

The bot never stores a phone number or Telegram user id: each farm is keyed by a salted
SHA-256 hash of it, with the salt in `.env`. (Telegram bot chats are not end-to-end encrypted.) Photos are downloaded to a temporary file, re-encoded from pixels only
(no EXIF or GPS), read, then deleted, and the bot asks Twilio to delete its copy too. Only the
reading is kept. Location pins are rounded to about 1 km. WhatsApp profile names are never
read. `DELETE` erases the farm and every reading, message and event linked to it. The first
message tells every user this, in their language.

The repo holds no personal data: no photos of people, names, addresses or GPS metadata.
Third-party datasets and generated images stay out of git (`.gitignore`), and secrets live in
`.env`, which is never committed.

## Data sources and licences

| Source | Used for | Licence | In this repo? |
|---|---|---|---|
| Bărbulescu, Nazzal & Howari (2020), *Water* 12(10):2816, [doi:10.3390/w12102816](https://doi.org/10.3390/w12102816) | 41 Liwa well locations (Table 1) | CC BY 3.0 | Yes: `data_sources/liwa_wells/`, with `SOURCE.md` (attribution, flags) |
| EAD Groundwater Quality Baseline Study 2017–18, via Batarseh et al. (2021), *Data in Brief*, [PMC8455979](https://pmc.ncbi.nlm.nih.gov/articles/PMC8455979/) | 145 wells with EC; salinity-map test | CC BY-NC-ND 4.0 | No. `data_sources/ead_baseline/ead_baseline.py` downloads it locally; only aggregate metrics are committed |
| EAD GroundwaterSalinity2016, Abu Dhabi SDI open-data MapServer, layer 165 | Not used | "For use by Abu Dhabi government entities only" | No, and never queried |
| [Izsu sayacı.jpg](https://commons.wikimedia.org/wiki/File:Izsu_sayac%C4%B1.jpg) by Satirdan kahraman, Wikimedia Commons | Sample meter photo in the live chat | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | Yes, cropped and resized: `site/assets/demo/sample_meter.jpg` (same licence) |
| Toloka Water Meters (Kaggle) | Meter-reader evaluation | CC BY-NC-ND 4.0 | No (download script) |
| Open-Meteo forecast and archive APIs | ET0 for the engine and the satellite check | CC BY 4.0 | One saved test response (`tests/fixtures/`) |
| FAO WaPOR v3, L2-AETI-D and L1-RET-D (public Cloud-Optimised GeoTIFFs) | Satellite water-use check | CC BY-NC-SA 3.0 IGO | No raw data. Aggregates in `eval/results/et_validation.*` carry the attribution and the same licence |
| The National, Gulf News, Abu Dhabi DoE, WAM | Facts in "The problem in Al Dhafra" | News reports | Cited only |
| FAO-56, FAO-29 | Engine constants and formulas | FAO publications | Values only, with sources |
| EAD Groundwater Atlas (via Khaleej Times, 2019) | Well counts, groundwater decline | News report | Cited only |

The meter-reader datasets and FAO references in full:

- Toloka Water Meters: 1,244 photos of household water meters, with the reading in each file
  name. On Kaggle as
  [`tapakah68/yandextoloka-water-meters-dataset`](https://www.kaggle.com/datasets/tapakah68/yandextoloka-water-meters-dataset),
  CC BY-NC-ND 4.0. Not redistributed here; `eval/datasets/download_toloka.py` fetches it.
- Open-Meteo forecast API, `et0_fao_evapotranspiration`
  ([open-meteo.com](https://open-meteo.com/), CC BY 4.0). No API key needed.
- Allen, R.G., Pereira, L.S., Raes, D. and Smith, M. (1998). *Crop evapotranspiration.* FAO
  Irrigation and Drainage Paper 56.
- Ayers, R.S. and Westcot, D.W. (1985). *Water quality for agriculture.* FAO Irrigation and
  Drainage Paper 29 Rev. 1.

My code is MIT-licensed (`LICENSE`). The datasets keep their own licences.

## AI tools

I used AI tools to build this project. They're declared in [`AI_TOOLS.md`](AI_TOOLS.md).

## Author

Md Aman Khan (solo project).
