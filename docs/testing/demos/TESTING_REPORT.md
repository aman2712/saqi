# Saqi on Telegram: testing report, two testers

On 14 Dec 2026 two people used the real Saqi bot (**@saqidemo_bot**) on Telegram. The bot, Claude (meter reading and phrasing), Open-Meteo (weather) and the water engine were all live, with nothing mocked.

| Session | Participant | Farm | Report | Result |
|---|---|---|---|---|
| 1 | Tester 2: a second person, using their own Telegram account | Tomatoes on 4,000 m², drip, Madinat Zayed, EC 6 | [TESTER_2_REPORT.md](TESTER_2_REPORT.md) | PASS overall; the crop question rejected 3 natural answers |
| 2 | SR1: a farmer, in an assisted session (SR1 gave the answers, a helper typed them) | 220 date palms, bubbler, Mezaira'a, EC 5.3 | [SR1_REPORT.md](SR1_REPORT.md) | Stopped at confirmation: gallon meter read as m³ |

## Numbers

| | Tester 2 | SR1 |
|---|---|---|
| Messages in / out | 18 / 20 | 10 / 12 |
| Photos sent / read | 4 / 1 | 1 / 1 (wrong unit) |
| Retakes requested | 3 (glare ×2, blur) | 0 |
| Grounding-guard failures | 0 | 0 |
| Errors | 0 | 0 |
| Median reply / median photo reply | 1.4 s / 4.7 s | 0.6 s / 6.5 s |

Every number in every advice reply was recomputed by hand from the engine's logged values, and all of them match. ET0 matched a direct Open-Meteo query (3.16 mm at Mezaira'a, 3.17 mm at Madinat Zayed).

## What needs fixing, by priority

1. **The meter's unit is ignored.** SR1's gallon meter (201,860 gallons, about 764 m³) was reported as 201,860 m³. The reader asks the model for the unit but never uses it (`saqi/meter_reader.py`).
2. **The crop question rejects natural answers.** Tester 2's `tomato in 4000m2`, `400 tomatoes` and `400 tomato` were all rejected without saying that vegetables need an area.
3. **No way past the pump-flow question for someone who doesn't know it.** SR1's "I don't know" just repeated the question.
4. **Photo retakes.** 3 of Tester 2's 4 photos were refused for glare, darkness or blur. The refusals were safe, but they cause friction.
5. **Worth checking:** the 36 % salt-flush allowance for bubbler farms (SR1), and the flat 38 % yield warning for tomatoes on EC 6 water (Tester 2).

## Changed after these sessions

Made on 14 Dec 2026 and covered by automated tests. **Not yet retested with people.** The
findings above and the session reports describe the bot as the testers used it.

- Finding 1: gallon and litre meters are converted to m³ and the confirmation shows both
  numbers. If the reader can't tell the unit, the bot asks instead of assuming m³.
- Finding 2: an area typed as `4000m2` is now read, and a vegetable count gets a reply that
  asks for the area.
- Finding 3: "I don't know" or "skip" moves on without a pump flow. Until one is set, there
  are no pump times and no pump-capacity check on readings.
- The "Send EC and your well's salinity" wording was rewritten.

Findings 4 and 5 are open.

## Limits

- Two participants, two short sessions. This is not a field trial.
- The bot does not store photos. What Tester 2's photos showed is known only from the reader's output, and their accepted reading equals a public dataset photo, so it may show that same image. SR1's photo was supplied for the session, and whether it is SR1's own meter is not confirmed.
- Tester 2's pumping day was simulated with the app's `SIMULATE` command. SR1's pump flow (15 m³/h) is assumed.
- SR1's opinion of the app has not been collected yet.
