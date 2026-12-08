# Saqi site: design notes

## Direction

Saqi should feel like a field instrument for desert farms: a well-made survey notebook
crossed with a calm, modern tool. The page is mostly quiet paper and ink. Colour only
appears when it means something, so a reader learns within seconds that blue is always
water, ochre is always salt, and green is always Saqi itself. The one loud thing is the
home page's aquifer cross-section, where the water table visibly drops 14 m. That drop is
the problem, and everything else on the site exists to measure it.

This is a student hackathon project. It must never look like a government service, so it
shares no colours, typefaces or layout patterns with the UAE Design System. From that
system I take only its bilingual and accessibility practice: `lang` and `dir` on every
Arabic or Hindi fragment, logical CSS properties, fonts with real Arabic glyphs, 16 px
minimum body text with line-height 1.5 or more, 44 px touch targets, no hover-only
interactions, 3:1 for focus rings and input borders, and reflow at 320 px.

## Colour tokens

Colours have meanings. A colour is never used decoratively.

| Token | Hex | Meaning | Text contrast |
|---|---|---|---|
| `--paper` | `#F7F4EC` | Page background, the notebook | – |
| `--card` | `#FFFDF8` | Raised surfaces: forms, the readout, chat bubbles | – |
| `--sand` | `#ECE3CF` | Ground: the hero's sand strata, quiet bands | – |
| `--ink` | `#1C2620` | Text | 14.2:1 on paper, 15.3:1 on card |
| `--ink-2` | `#4B524A` | Secondary text, captions | 7.3:1 on paper, 6.3:1 on sand |
| `--palm` | `#1E5B3A` | Saqi itself: brand, links, buttons, "built" | 7.3:1 on paper; card on palm 7.9:1 |
| `--water` | `#17659F` | Water quantities only: m³, mm, ET, water table | 5.6:1 on paper, 5.1:1 on its tint |
| `--salt` | `#86560A` | Salinity only: EC, ECe, leaching, salt tolerance | 5.7:1 on paper, 5.1:1 on its tint |
| `--line` | `#D9CFB8` | Hairlines between groups (decorative, never the only cue) | – |
| `--rule` | `#8C7F62` | Input borders, gauge axes, planned-step outlines | 3.6:1 on paper (UI ≥ 3:1) |

Each of `--palm`, `--water` and `--salt` has a pale tint (`#E2EBDF`, `#DDEAF4`, `#F4E6CB`)
for backgrounds; ink on any tint is above 12.6:1. The focus ring is a 3 px `--ink` outline
with a 2 px paper-coloured gap, so it reads on every surface, including the green buttons. There is no red:
the worst state in the product ("too saline for this crop") is a salinity state, so it is
ochre.

## Type

One type system, IBM Plex, chosen because it was drawn as a family across scripts: Plex
Sans Arabic shares Plex Sans's proportions and stroke logic, so Latin and Arabic sit
together without one looking borrowed. Its engineering origin also suits an instrument.

- Headlines: **IBM Plex Serif** 600. A sturdy, low-contrast slab-ish serif: it reads as a
  research note, not as a fashion headline.
- Body: **IBM Plex Sans** 400/600, 17 px, line-height 1.6, lines kept under about 70
  characters.
- Meter readings: **IBM Plex Mono** 500, only where a number is shown as a meter shows it
  (the counter digits). All other numbers use Plex Sans with `font-variant-numeric:
  tabular-nums` so columns and count-ups don't jitter.
- Arabic: **IBM Plex Sans Arabic** 400/600, set 10 % larger than Latin with line-height 1.9.
- Hindi: **Noto Sans Devanagari** 400, loaded only on the demo page.

Scale (major third, 1.25, from 17 px): 14 · 17 · 21 · 26.5 · 33 · 41.5. Headlines use
sentence case. No all-caps labels and no eyebrows above headings.

Fonts come from Google Fonts with `display=swap`, split by script with `unicode-range`, so
a page downloads only the scripts it shows. Metric-matched fallbacks (`size-adjust`,
`ascent-override`) keep the swap from shifting the layout.

## Layout

```
Home, desktop                                  Home, phone
+------------------------------------------+   +----------------+
| mark Saqi ساقي        nav                |   | mark Saqi  nav |
+------------------------------------------+   +----------------+
| H1 pitch (serif)                         |   | H1 pitch       |
| one-line explanation   [See it work]     |   | [See it work]  |
|                        [Try calculator]  |   | [Calculator]   |
| ======== aquifer cross-section ========= |   | == aquifer ==  |
|  palms  well  sand strata  water table   |   |  (cropped to   |
|  then ------  now ------  [14 m bracket] |   |   the well)    |
| caption + source                         |   | caption        |
+------------------------------------------+   +----------------+
| The problem: 3 ruled notebook entries    |   | stacked        |
| How it works: 1 → 2 → 3 → 4 (sequence)   |   | vertical flow  |
| Proof: 4 instrument readouts + evidence  |   | 2 × 2 → 1 col  |
+------------------------------------------+   +----------------+
```

Everything is left-aligned on a 1120 px grid, with text columns capped at about 68
characters. The calculator is two columns (inputs, then a sticky readout) and stacks on
phones. The demo puts the phone frame in the centre, with a side panel explaining the
current message. Results reads like a short research note, one result after another, each
as number → meaning → small chart → source.

## The one risk

The hero is an animated geological cross-section instead of a screenshot or a slogan. The
sand strata, palms and a well are drawn in SVG. On load the water table sinks once, from
the dashed "then" line to "now", and a 14 m dimension bracket appears. It is labelled
"Liwa Crescent: −14 m in 12 years", with its source. It shows no absolute depths or years,
because the source gives neither. With `prefers-reduced-motion` the final state is drawn
at once. The risk is that a judge reads a drawing as decoration. The caption and the
dimension bracket are there to make it read as a measurement.

## Plan reviewed against the generic defaults

Before building, I checked the plan against the patterns that make generated pages look
interchangeable, and changed these parts:

- The brief asks for sand and paper plus a serif headline, which is close to the common
  "cream paper + high-contrast serif + terracotta accent" look. I kept the brief, but moved
  away from that look in three ways: no terracotta at all (the accent colours are meaning
  colours), a low-contrast engineered serif (Plex Serif) instead of a high-contrast display
  face, and a slightly green-grey paper instead of the usual cream.
- My first proof strip was "big number, small label, gradient", the default hero stat
  treatment. It's now an instrument readout: each number carries its unit and a one-line
  meaning, and links to the file it came from. One of the four (JS ↔ Python parity) is
  computed live in the reader's browser.
- I had numbered markers on the problem facts. They aren't a sequence, so they're a ruled
  list instead. Numbers appear only on "How it works" (a real sequence) and on the
  calculator chain (a real calculation order).
- Monospace is limited to meter counter digits, not used for every small label.
- No "→" after links or buttons, no middle-dot meta strings, no all-caps.
- Cards are kept for things that are objects (the form, the readout, a chat bubble), not
  used to chop prose into tiles.

## Critique log

Screenshots at 360, 390, 768 and 1440 px were reviewed after each build.

**Round 1** (issues found and fixed):
the hero figure was indented by the browser's default `figure` margin; the water below the
table looked murky grey; the stepped irrigation pipe read as a bracket; units after the
problem figures floated like superscripts; one "figure" was a word ("Saltier"), now replaced
by a sourced number (60 % of Al Dhafra surface-soil samples very highly saline); stray dashes
between the "How it works" steps; the hero headline sat low against the lede; unequal button
widths on phones; a `main section` rule leaked padding into the demo's phone frame (now a
`.band` class); banner text inherited the intro size; the demo's left column was empty (now
"What's real here"); a duplicated word in the parity note; colliding salinity-gauge labels
and an unlabelled soil marker; no "pumped" label on the water gauge; units wrapping away from
numbers; 32 px "How" buttons (now 44 px); uneven fieldset legend spacing; chart axis titles
colliding with tick labels; a blank half next to the parity result; the Limitations box used
the salinity tint; a correlation coloured as water; chart text shrinking to 8 px on phones.

**Round 2** (issues found and fixed):
no divider between hero and first section; an orphaned "(2019)" in the hero caption; the
"translations pending" line too large with a misaligned icon; uneven chart ticks (0.82, 0.75,
0.68) replaced by round steps; "FAO-56" breaking at its hyphen; the footer's "Saqi" heading
repeating the brand (now "About"); an empty-looking phone on load (now opens on the first six
messages); an uneven input pair in the calculator; source links that didn't name their file.

**Lighthouse** (mobile and desktop): the first run gave Performance 81–89 on three pages
because the Google Fonts stylesheet blocked first paint and the results page shifted when its
findings were drawn. The font stylesheet now loads without blocking (the metric-matched
fallbacks prevent a shift), and the findings area reserves space until it is filled.
