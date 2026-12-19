# Saqi site: design notes

## Direction

The whole site is one place: a well in the desert. Pages start in the sky above the dunes and end
in the aquifer. The look is hot sand and dark water with large condensed lettering, like the
stencilled plates on pumps and meters. It shares no colours, typefaces or layout patterns with
the UAE Design System, so it can't be mistaken for a government service.

Each page has one loud thing:

- **Home** (`home.css`): scrolling takes you down the well, and the water table drops 14 m.
- **Live chat** (`home.css` + `live.css`): the chat is a glass shaft in a cross-section of the well. Every
  step of the chat brings the water up one rung. The answer brings it near the surface.
- **Calculator, week replay, results** (`style.css`): the heading sits in the sky, the content on
  sand, the footer in the aquifer. Everything else is quiet.

## The live chat's messages

This is Saqi's own chat, not a copy of WhatsApp: no phone frame, no green header, no tailed
bubbles. Saqi's answers are open text with the key figures in cyan, the visitor's messages are
light pills, and photos run the full width. The emoji that opens a line in the bot's text is left
out here, because the layout already does its job; every other character is shown as sent. The home
page's simulation and the week replay still look like a phone, because they show a farm worker's
WhatsApp.

## The live chat's instruments

The meter wheels, the two tanks and the pump time show only what the bot returned with its reply
(`reading` and `advice` from `saqi/bot/web.py`). They never read numbers out of the chat text and
never show an example value. Before there is an answer they show a dash.

The desktop grid has two rows that meet at the dune line (`--ground`): dark text above it, light
text below. If you move `--ground`, check that the intro text still ends above the dunes.

## Colour

| Colour | Home and live chat | Inner pages | Meaning |
|---|---|---|---|
| Cyan | `#39C2D7`, `#B9F1FA` | `#0B6F86` (darker, for text on white) | Water, and nothing else |
| Ochre | `#8E4F22` | `#8E4F22` | Ground on home; salinity on the inner pages |
| Palm | `#2E6B45` | `#1E5B3A` | Saqi: chat header, buttons, links |
| Sky | `#F8E9CB` to `#F4DDB2` | same | Page headings |
| Aquifer | `#0B3442`, `#072631` | `#072631` | Deep ground, footers |
| Ink | `#1F150E` | `#1F150E` | Text |

There is no red. The worst state in the product, "too saline for this crop", is a salinity state,
so it is ochre.

## Type

- Headlines and large numbers: **Big Shoulders Display** 800 and 900.
- Text: **Schibsted Grotesk** 400, 500 and 700. Don't set `tabular-nums` on body text: this font
  then widens full stops and commas. Use it only on large numbers.
- Arabic: **Noto Kufi Arabic** for the wordmark, **Noto Sans Arabic** for messages.
- Hindi: **Noto Sans Devanagari**.

Headlines use sentence case. No all-caps labels, and no small labels above headings.

## Rules kept on every page

- `lang` and `dir` on Arabic and Hindi text; Arabic chat messages run right to left.
- Touch targets of 44 px, visible focus rings, nothing that works only on hover.
- No sideways scrolling at 320 px. On phones the page links are one row that scrolls.
- `prefers-reduced-motion` turns off the waves, the scan and the rolling wheels.
- `scripts/build_site.py` versions every stylesheet and script, so run it after a change.
