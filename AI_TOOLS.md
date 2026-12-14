# AI tools used

The hackathon allows AI tools as long as they're declared. I used two.

## Claude Code (Anthropic), as a coding assistant

I worked with Claude Code throughout development. Under my direction it:

- wrote first drafts of the Python modules, tests, evaluation scripts, synthetic image
  generator and documentation;
- checked engine constants against the FAO-56 and FAO-29 web pages, and inspected the
  public datasets' file and label formats;
- ran the tests, the linter and the evaluations;
- pulled the Liwa well coordinates out of Bărbulescu et al. (2020) and the EAD baseline
  table, worked out the EAD coordinate system, and built the salinity-map test;
- picked the date-palm farm polygons for the satellite check by looking at Esri World
  Imagery (viewed, never saved) and drafted the Earth Engine script;
- found sources for the facts in the README with web search, and checked that the links work;
- found the FAO WaPOR v3 files through FAO's catalogue API and wrote the satellite
  water-use check;
- added the first-reading confirmation and the digit-count rule;
- wrote the chat bot for WhatsApp and Telegram (`saqi/bot/`), the EC-meter reader, the bot's tests and scripts,
  and drafted the Arabic and Hindi message strings (listed for native-speaker review in
  `docs/i18n_review.md`).

I direct the work, review the changes and decide what gets committed.

## Claude API (Anthropic), inside Saqi

`saqi/meter_reader.py` sends each meter photo, with its metadata stripped, to a
vision-capable Claude model (`claude-opus-5-5` by default). It asks for the counter's digits
as strict JSON. That's all the model does. The reading's value, the water-need figures and
every number in the advice come from ordinary code (`saqi/water_need.py`,
`saqi/salinity.py`, `saqi/validation.py`).

`saqi/ec_reader.py` does the same for an EC meter's display: the model copies the characters
and the unit; code builds and checks the value, and the farm confirms it.

The WhatsApp bot (`saqi/bot/llm.py`) uses a Claude model for two jobs only: working out what a
free-text message means (any number it extracts must be one the user typed), and rewriting
the engine's result as a short reply in English, Arabic or Hindi. For the second job the model
writes `{placeholders}` and never sees the values. Code fills them in, and a guard
(`saqi/bot/grounding.py`) checks every number in the outgoing message against the engine's
output, falling back to a fixed template if any number doesn't match.

How well the meter reader works, failures included, is measured in `eval/` and reported in
`eval/results/`.
