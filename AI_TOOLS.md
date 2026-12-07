# AI tools used

The hackathon rules allow AI tools if they are declared. This project uses two.

## Claude Code (Anthropic), as a coding assistant

Used during development to:

- write the first versions of the Python modules, tests, evaluation scripts, synthetic image
  generator and documentation in this repository, under the author's direction;
- check engine constants against the FAO-56 and FAO-29 web pages, and inspect the public
  datasets' file and label formats;
- run the tests, linter and evaluation;
- extract the Liwa well coordinates from Barbulescu et al. (2020) and the EAD baseline table,
  identify the EAD coordinate system, and build the salinity-map evaluation;
- choose the date-palm farm polygons for the satellite ET check by viewing Esri World Imagery
  (viewed only, not stored), and draft the Earth Engine script;
- find sources for facts quoted in the README (web search), and check that the source links
  resolve;
- find the FAO WaPOR v3 files through FAO's catalogue API and write the satellite
  water-use check;
- add the first-reading confirmation and digit-count safeguards.

The author reviews every change, and makes every commit.

## Claude API (Anthropic), inside the product

- `saqi/meter_reader.py` sends a meter photo to a vision-capable Claude model (default
  `claude-opus-5-5`) and asks for the counter's digits as strict JSON. Images are stripped of
  all metadata first.
- The model only transcribes digits. The reading's value, the water-need figures and all
  advice numbers are computed by deterministic code (`saqi/water_need.py`, `saqi/salinity.py`,
  `saqi/validation.py`), not by the model.
- Planned: the advisor agent (replies, farm memory, translation, voice) will also use the
  Claude API, under the same rule that every number comes from the engine.

The evaluation in `eval/` measures how well the meter reader works. Its results, including
failures, are in `eval/results/`.
