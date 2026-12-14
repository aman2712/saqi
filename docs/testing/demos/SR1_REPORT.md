# SR1 test report: assisted session with a farmer, palms at Mezaira'a

**Result: stopped at the confirmation step because of a real bug. The farm setup and salinity advice worked. The meter reader then read the digits of a meter that counts in US gallons correctly (201,860), but reported them as 201,860 m³. That is about 4.5 times too much water (201,860 gallons is about 764 m³). If confirmed, every later pumping figure for this farm would be wrong by the same factor. The farmer's opinion has not been collected yet.**

| | |
|---|---|
| Participant | **SR1**, a farmer. SR1 cannot yet use a smartphone, so this was an **assisted session**: SR1 gave the farm details and the meter photo, and a helper entered them into Telegram |
| Date and time | 14 Dec 2026, 04:36 to 04:37 (UAE time) |
| Channel | Real Telegram, messaging the real bot **@saqidemo_bot** |
| Bot | `python -m saqi.bot.telegram` (long polling), from the current working tree of this repo |
| Services | Telegram Bot API, Anthropic API (`claude-opus-5-5`, effort `low`; a fresh vision call, with no cached answer), Open-Meteo for ET0 |
| Evidence | `sr1/transcript.md`, `sr1/session_stats.md`. Photos and screenshots are not published: we don't have permission to share them |

## Farm details as given by SR1

| Input | Value | Note |
|---|---|---|
| Crop | 220 date palms | From SR1 |
| Irrigation | Bubbler | From SR1 |
| Location | Mezaira'a, Liwa | From SR1 |
| Well water salinity | 5.3 dS/m | From SR1 |
| Pump flow | 15 m³/h | **Assumed.** SR1 does not know the pump flow, and the bot has no way to skip the question, so the app's usual example value was entered |
| Meter photo | A Badger Recordall Model 25 register (photo not published), reading **0201860 gallons** | Supplied for the session. Whether this is SR1's own meter is not confirmed |

## Steps

| # | Entered (on SR1's behalf) | What the bot did | Expected | Result |
|---|---|---|---|---|
| 1 | `/start`, `1`, `SETUP` | Welcome, English, question 1/4 | Setup starts | PASS |
| 2 | `220 palm trees` | "Got it: **220** date palms (I assume 8 m spacing)" | 220 palms | PASS ("palm trees" was understood as date palms) |
| 3 | `bubbler` | "Got it: bubblers" | Bubbler | PASS |
| 4 | `I don't know` (SR1's real answer about the pump) | "Please send the pump flow in m³ per hour, for example 15." It repeated the question with no way forward | A farmer who doesn't know should be able to skip, or get help measuring | **FAIL (usability)** |
| 5 | `15` (assumed, see above) | "Got it: pump 15 m³/h", then 4/4 | Accepted | PASS |
| 6 | `Mezaira'a` | "Farm saved: Mezaira'a, Liwa" | Saved | PASS |
| 7 | `EC 5.3` | Soil salt ~**7.9 dS/m**, yield ~**86 %**, **36 %** extra water = **29.8 m³**, run pump **5 h 31 min** | Salinity advice | PASS (numbers checked below) |
| 8 | Photo of a gallon meter showing 0201860 gallons | "I read **201,860 m³**. Correct?" (digits `0201860`, confidence 0.80, issue `rolling_digit`) | Read the digits **and** notice the unit is gallons, then convert or warn | **FAIL: wrong unit** |
| 9 | (not sent) | The session was stopped here, before YES, so the wrong value was never confirmed or used | | |

## Checking the numbers independently

- **Area:** 220 × 8 m × 8 m = 14,080 m². ET0 3.16 mm (Open-Meteo, Mezaira'a; an independent query that day also gave 3.16 mm) × Kc 0.95 × 14,080 m² = 42.3 m³ crop water use.
- **Need:** 42.3 m³ divided by bubbler efficiency, then by (1 − LR 0.361) = **82.6 m³**, of which **29.8 m³** is salt flushing. 82.6 / 15 = 5.51 h = **5 h 31 min**. Matches the reply.
- **Salinity:** ECe = 1.5 × 5.3 = **7.95 dS/m**. Yield = 100 − 3.57 × (7.95 − 4.0) = **85.9 %**. Matches.
- **Meter:** 201,860 US gallons × 0.003785 m³ per gallon = **764 m³**, not 201,860 m³.
- **Grounding guard:** 1 phrased reply, 0 rejected.

## Findings

1. **The meter's unit is ignored (bug, high priority).** The vision model is asked for the "unit printed on the meter" (`saqi/meter_reader.py`, schema line 139, field `unit` at line 166), but the value is never used. Every reading is treated as m³. A gallon meter, or a litre counter, gives figures that are wrong by a fixed factor that no later check will catch, because the digit count stays consistent from day to day. The fix: read `unit`, convert gallons or litres to m³, and say so in the confirmation message ("I read 201,860 gallons = 764 m³").
2. **No way through the setup for a farmer who doesn't know the pump flow (usability).** "I don't know" just repeats the question. The bot already has a tip for measuring it (read the meter, run the pump for an hour, read again). It should let the farmer skip for now, and later work the flow out from two readings or ask again.
3. **A 36 % salt-flush allowance on bubblers is large (worth checking).** For bubblers the engine uses FAO-29's surface-irrigation leaching formula, which `docs/assumptions.md` already calls the conservative choice and marks as untested. It adds 29.8 m³ a day (36 %) for this farm. It should be checked before advice for bubbler farms is trusted.

## Still to do

- **SR1's opinion.** After seeing the replies: would SR1 trust the pump time, what was confusing, and would SR1 use the app? This has not been collected yet.
- **Confirm whether the photo is SR1's own meter.**
- Rerun the photo step once the unit bug is fixed.
