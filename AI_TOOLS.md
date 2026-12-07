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
- added the first-reading confirmation and the digit-count rule.

I review every change and make every commit myself.

## Claude API (Anthropic), inside Saqi

`saqi/meter_reader.py` sends each meter photo, with its metadata stripped, to a
vision-capable Claude model (`claude-opus-5-5` by default). It asks for the counter's digits
as strict JSON. That's all the model does. The reading's value, the water-need figures and
every number in the advice come from ordinary code (`saqi/water_need.py`,
`saqi/salinity.py`, `saqi/validation.py`).

The planned advisor agent will also use the Claude API for replies, farm memory, translation
and voice, under the same rule: every number comes from the engine.

How well the meter reader works, failures included, is measured in `eval/` and reported in
`eval/results/`.
