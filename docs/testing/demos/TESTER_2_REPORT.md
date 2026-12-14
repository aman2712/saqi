# Test report: Tester 2, English, own tomato farm

**Result: PASS overall. The tester completed the whole flow: setup, a meter reading, advice and salinity advice. There was one real usability failure: the bot rejected three natural ways of writing the crop before accepting the fourth. The reader also asked for three retakes before it read the fourth photo.**

| | |
|---|---|
| Tester | Tester 2: a second person, using their own Telegram account |
| Date and time | 14 Dec 2026, 04:24 to 04:29 (UAE time), about 5 minutes |
| Channel | Real Telegram, messaging the real bot **@saqidemo_bot** |
| Bot | `python -m saqi.bot.telegram` (long polling), from the current working tree of this repo |
| Services | Telegram Bot API, Anthropic API (`claude-opus-5-5`, effort `low`) for meter reading, free-text understanding and reply phrasing, Open-Meteo for ET0 |
| How it was recorded | The tester's session was observed without interfering: no messages were sent to the tester or to the bot on their behalf. The conversation was read from the bot's own database after each message |
| Evidence | `tester2/transcript.md` (full conversation, readings, engine numbers and photo checks), `tester2/session_stats.md` |

## What is real and what is not

- **Real:** the tester, their Telegram account, the bot, the four photos they sent, the four Claude vision calls (each photo was a new image with no cached answer), the engine and every reply.
- **Entered by the tester:** the farm: tomatoes on 4,000 m², drip, a 20 m³/h pump, Madinat Zayed, well water EC 6. Whether this describes a real farm is not recorded.
- **Simulated by design:** the day of pumping (`SIMULATE 41`). A real second reading needs a real day of pumping on the same meter.
- **Not available:** the photos themselves. The bot never stores images (privacy by design), so there are no screenshots of this session. What the reader saw is known only from its output: three refusals, then `00035.062` read with confidence 0.88. That value and confidence are identical to the bot's earlier reading of a public dataset photo (Toloka WaterMeters, `id_442_value_35_062.jpg`, label 35.062). So the fourth photo may have shown that same dataset image rather than of the tester's own meter. This cannot be confirmed either way.

## Steps

| # | Tester sent | What the bot did | Expected | Result |
|---|---|---|---|---|
| 1 | `hello`, then `1` | Welcome and consent note, then English set and the DEMO / SETUP menu | Language set | PASS |
| 2 | `SETUP` | Question 1/4 with the example "tomato 5000 m²" | Setup starts | PASS |
| 3 | `tomato in 4000m2` | "Sorry, I didn't get that…" | Should be understood: crop and area are both there | **FAIL** |
| 4 | `400 tomatoes` | "Sorry, I didn't get that…" | Tomatoes are set up by area, not by count, so a prompt for the area would help | **FAIL (no guidance)** |
| 5 | `400 tomato` | "Sorry, I didn't get that…" | Same | **FAIL (no guidance)** |
| 6 | `Tomato 4000 m².` | "Got it: tomatoes on **4,000 m²**", then 2/4 | Accepted | PASS |
| 7 | `1`, `20`, `2` | Drip, pump **20 m³/h**, Madinat Zayed. "Farm saved" | Setup finished | PASS |
| 8 | Photo 1 | "I couldn't read the digits clearly", with a glare tip. Checks: `no_value`, `low_confidence`, issues `glare`, `dark`, `rolling_digit` | Refuse rather than guess | PASS (safe refusal) |
| 9 | Photo 2 | Same refusal. Issues `glare`, `rolling_digit` | Same | PASS (safe refusal) |
| 10 | Photo 3 | "The photo is blurry", with a tip to hold still. Issue `blur` | Same | PASS (safe refusal) |
| 11 | Photo 4 | "I read **35.062 m³**. Correct?" (confidence 0.88) | A plausible reading to confirm | PASS (see the caveat above about what this photo showed) |
| 12 | `YES` | "Saved 35.062 m³ as your starting reading" | Confirmed | PASS |
| 13 | `SIMULATE 41` | Pumped 41 m³, tomatoes needed only **16.2 m³**, **153 % more** than needed, run pump **49 min** | Over-irrigation flagged | PASS (numbers checked below) |
| 14 | `STATUS` | Tomatoes on 4,000 m², drip, 20 m³/h. Last confirmed 35.062, simulated **76.062** (= 35.062 + 41), salinity not set | Correct state | PASS |
| 15 | `EC 6` | Soil salt ~**9.0 dS/m**, tomato yield ~**38 %**, **23 %** extra water = **4.9 m³**, run pump **1 h 3 min** | Salinity advice | PASS (numbers checked below) |

The tester did not send DELETE, so their data is still in the bot's database.

## Checking the numbers independently

- **Need:** ET0 3.17 mm (Open-Meteo for Madinat Zayed; an independent query that day also returned 3.17 mm) × Kc 1.15 (FAO-56 tomato, mid-season) × 4,000 m² = 14.6 m³. Divided by 0.9 drip efficiency = **16.2 m³**. Matches.
- **Over-irrigation:** (41 − 16.2) / 16.2 = **+153 %**. Matches.
- **Run time:** 16.2 / 20 = 0.81 h = **49 min**. Matches.
- **Salinity:** ECe = 1.5 × 6 = **9.0 dS/m**. Tomato yield (FAO-29, threshold 2.5, slope 9.52 %) = 100 − 9.52 × 6.5 = **38.1 %**. With LR 0.231, need = 16.2 / (1 − 0.231) = 21.1 m³, of which **4.9 m³** is flushing. 21.1 / 20 = 1.05 h = **1 h 3 min**. All match.
- **Grounding guard:** 2 replies were phrased by the language model, and the guard rejected none.

## Timing (`session_stats.md`)

18 messages in, 20 out. Median reply 1.4 s. Median photo reply 4.7 s, slowest 7.3 s. 3 retakes, then 1 corrected. 0 errors.

## Findings

1. **The crop question rejects natural answers (usability bug, the main finding).** `tomato in 4000m2` holds everything the bot needs but was rejected. So were `400 tomatoes` and `400 tomato`, and the reply never explained that vegetables need an area rather than a count. The tester only got through by copying the example's exact format. The rule-based parser seems to miss `4000m2` with no space and the word "in", and the language-model fallback didn't rescue it either. A real farm worker could give up here.
2. **Three photo retakes in a row (reader recall).** Two photos were refused for glare and darkness and one for blur. The refusals were safe and the tips were relevant, but three retakes is a lot of friction. Photo conditions look like the biggest practical hurdle for real users.
3. **A 38 % yield for tomatoes on EC 6 water is a strong warning delivered flatly.** The number is correct for FAO-29, but tomatoes are salt-sensitive, and this is effectively saying the crop is unsuitable for this water. The reply could say so more clearly, or suggest a more salt-tolerant crop.
4. **Awkward wording.** "Send EC and your well's salinity" reads as two separate things.
