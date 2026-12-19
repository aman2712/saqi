# Saqi (ساقي): guide for the judges

Saqi is a chat assistant for farms in Al Dhafra. A farm worker sends a photo of the well's water meter. Saqi reads it, works out how much water the crop actually needed today from live weather and the well's salinity, and replies with how long to run the pump.

Solo entry by Md Aman Khan, Tatweer Hackathon Edition 2, Track 1: Environment.

## Try it in two minutes

1. Open the live chat: **https://aman2712.github.io/saqi/live.html** (no sign-up).
2. Pick a language (English, Arabic or Hindi) and the demo farm, or set up your own farm in 4 questions.
3. Send a photo of any water meter, or tap the sample meter photo if none is nearby.
4. Confirm the reading. Saqi replies with today's water need and a pump time.
5. Type `EC 6` to give the well's salinity and get the salt-flushing advice.

Other ways in:

| What                                                          | Link                                               |
| ------------------------------------------------------------- | -------------------------------------------------- |
| Project site: problem, calculator, number-guard demo, results | https://aman2712.github.io/saqi/                   |
| Video of the bot on a phone                                   | https://youtube.com/shorts/2I-cRTJ548A             |
| Full calculator, every step shown                             | https://aman2712.github.io/saqi/calculator.html    |
| Testing with real people                                      | [docs/testing/TESTING.md](docs/testing/TESTING.md) |

## What is real, and what is sample or simulated

| Part                                | Status                                                                                                                        |
| ----------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- | --- |
| Live web chat                       | **Live.** Real meter reader (Claude vision), real engine, live Open-Meteo weather. Hosted on Vercel, always on                |
| Telegram bot                        | **Live while a laptop runs it.** Same code as the web chat. Used by the two testers on 14 Dec                                 |
| WhatsApp bot                        | **Built and tested on a Twilio trial number** (one verified tester at a time). WhatsApp is the target channel                 |
| Weather (ET0)                       | **Live**, from Open-Meteo, for the farm's location                                                                            |
| Crop water use and salt tolerance   | **Published values** from FAO-56 and FAO-29, each with its source in `docs/assumptions.md`                                    |     |
| A day of pumping                    | **Simulated** with the `SIMULATE` command, because a real second reading needs a real day of pumping on the same meter        |
| Sample meter photo in the live chat | **Real photo** of a real meter (Wikimedia Commons, CC BY-SA 4.0)meter                                                         |     |
| Meter-reader evaluation             | **Real public photos** (200 household meters, Toloka dataset) plus synthetic images                                           |
| Salinity test                       | **Real public data**: 67 wells in Al Dhafra from EAD's 2017–18 baseline study (aggregates only in this repo, per its licence) |
| Satellite check                     | **Real public data**: FAO WaPOR v3 over Liwa farms                                                                            |
| Testers                             | **Two real people** outside my team (see below). No real farm pilot has run yet                                               |

## How it works

```mermaid
flowchart LR
    W[Farm worker] -->|meter photo / text| C[Channel: web chat, Telegram or WhatsApp]
    C --> V[Conversation state machine<br/>saqi/bot/conversation.py]
    V -->|photo| R[Meter reader: Claude vision<br/>saqi/meter_reader.py]
    R --> U[Unit conversion: m³, litres, gallons<br/>saqi/units.py]
    U --> K[Validation: never down, within pump capacity,<br/>first reading confirmed, digit count<br/>saqi/validation.py]
    K --> E[Water-need engine: FAO-56 + FAO-29<br/>saqi/water_need.py, saqi/salinity.py]
    M[Open-Meteo ET0<br/>saqi/et0.py] --> E
    E -->|numbers| A[Reply builder<br/>saqi/bot/advice.py]
    L[Language model writes wording<br/>with blanks, never numbers<br/>saqi/bot/llm.py] --> A
    A --> G[Number-grounding guard<br/>saqi/bot/grounding.py]
    G -->|every number traced to the engine| C
    G -.->|any invented number| T[Fixed, checked template reply]
    T --> C
```

**Data the bot keeps** (`saqi/bot/store.py`): farms (hashed user ID, language, farm profile), readings (type, value, unit, confidence, confirmed, simulated), messages and events. No phone numbers, names or images are stored, and `DELETE` erases a farm's data. The web chat keeps its conversation only in the visitor's browser.

## The calculation

$$ET_c = K_c \cdot ET_0 \qquad W_{\text{need}} = \frac{ET_c \cdot A}{(1 - LR)\,\eta}$$

- $ET_0$: reference evaporation for today at the farm (Open-Meteo, FAO method).
- $K_c$: crop factor from FAO-56 Table 12. $A$: planted area. $\eta$: irrigation efficiency.
- $LR$: extra water to flush salt below the roots, from the well's EC (FAO-29).
- Over- or under-irrigation $= (W_{\text{pumped}} - W_{\text{need}}) / W_{\text{need}}$, and pump time $= W_{\text{need}} / Q_{\text{pump}}$.

Every constant and its source: `docs/assumptions.md` and `saqi/data/crops.yaml`.

## What is new, and where to see it in the code

1. **The language model never writes a number.** It writes the reply with blanks like `{run_time}`. The engine fills them in, and a guard extracts every number from the final message and checks it against the engine's output. Any unknown number means the reply is thrown away and a fixed template goes out. Code: `saqi/bot/grounding.py`. Interactive demo: the "AI never makes up a number" section of the site.
2. **A software smart meter with no new hardware.** Abu Dhabi's AI smart meters need new hardware and cover about 80 farms in Al Wathba. Saqi uses the meter a farm already has and a phone. Code: `saqi/meter_reader.py`, `saqi/validation.py`, `saqi/units.py`.
3. **A reader built to refuse rather than guess.** Confidence checks, physical checks (a reading can't go down or exceed the pump's capacity), first-reading confirmation and a digit-count rule. The goal is never to be confidently wrong. Code: `saqi/validation.py`, `saqi/farm_state.py`.
4. **Advice for the worker at the pump, in their language.** Existing tools, such as ADAFSA's Ghars platform, give general calculators to owners. Saqi gives farm-specific advice from the farm's own readings. Strings: `saqi/bot/strings/{en,ar,hi}.yaml`.
5. **Evidence that each farm must measure its own salinity.** A Gaussian-process test on 67 public Al Dhafra wells could not predict one farm's salinity (leave-one-out RMSE 9.33 dS/m, R² 0.06), more than twice the salinity at which date palms start losing yield. Code: `saqi/salinity_map.py`, `eval/`.

## Evidence

| Claim                                                  | Result                                                                                                                                                                                       | Where                                  |
| ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------- |
| Meter reader on 200 real household-meter photos        | 86.8 % of accepted readings exactly right; 56 % of all photos read exactly; it asked for a retake on about a third; 17 accepted readings were wrong, 13 of them off by one in the last digit | `eval/results/meter_reader_results.md` |
| Meter reader on synthetic farm meters                  | With the digit-count rule, 0 of 30 accepted with a wrong number                                                                                                                              | `eval/results/meter_reader_results.md` |
| Weather input vs FAO satellite reference data for Liwa | r = 0.99                                                                                                                                                                                     | `eval/results/et_validation.md`        |
| Web calculator vs the Python engine                    | 67 of 67 cases match (`node site/tests/parity.test.mjs`)                                                                                                                                     | `site/tests/`                          |
| Engine numbers in tester sessions                      | Every figure recomputed by hand from the logs; all match                                                                                                                                     | `docs/testing/demos/`                  |
| Real people                                            | Two testers outside my team, 14 Dec 2026                                                                                                                                                     | `docs/testing/TESTING.md`              |

**The testers.** Tester 2 used the bot on their own phone: set up a tomato farm, sent four meter photos, got water and salinity advice, and said they would trust the pump time. SR1, a farmer who doesn't use a smartphone, gave his farm details and meter photo while I typed. They found three problems, all fixed the same day and covered by tests:

- a gallon meter read as m³
- natural answers like "tomato in 4000m2" rejected
- no way past an unknown pump flow

Still open: photos often need a retake, and replies should be simpler for less-educated users.

## Run it yourself

```bash
uv sync                          # Python 3.11+
cp .env.example .env             # add ANTHROPIC_API_KEY for the meter reader and bot
uv run pytest                    # all tests, no network needed
node site/tests/parity.test.mjs  # JS calculator matches the Python engine

# the water-need engine, every step printed
uv run python -m saqi.demo --palms 200 --spacing 8 --crop date_palm --ecw 6 \
    --irrigation drip --pumped 41 --pump-flow 15

# the Telegram bot (needs TELEGRAM_BOT_TOKEN)
uv run python -m saqi.bot.telegram
```

More commands, including the evaluations and the WhatsApp bot, are in the README. Hosting the web chat: `docs/web_chat.md`.
