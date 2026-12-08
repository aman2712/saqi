// Home page: hero caption from facts.json, the problem facts, and the proof readouts
// (from results.json, plus a JS <-> Python parity check run live in the browser).
import { el, keepUnits, loadJson, siteConfig, wireRepoLinks } from "./common.js";
import { EngineError, computeWaterNeed, indexCrops } from "./engine.js";

const [facts, res, cfg] = await Promise.all([
  loadJson("data/facts.json"), loadJson("data/results.json"), siteConfig(),
]);

// --- hero ---------------------------------------------------------------------------------
const d = facts.water_table_drop;
document.getElementById("aq-drop").textContent = `−${d.metres} m`;
document.getElementById("aq-years").textContent = `in ${d.years} years`;
document.getElementById("aq-caption").textContent =
  `${d.place}: the water table fell by up to ${d.metres} m in ${d.years} years. ` +
  "Only the drop is a measured value; the other depths in the drawing are illustrative.";
const src = document.getElementById("aq-source");
src.href = d.url;
src.textContent = `Source: ${d.source}`.replace(/ \(/g, "\u00a0(");
document.getElementById("aquifer").classList.add("play");
keepUnits(document.getElementById("aquifer"));

// --- the problem ------------------------------------------------------------------------------
const factList = document.getElementById("facts");
for (const f of facts.problem) {
  const cls = f.kind === "water" ? "water" : f.kind === "salt" ? "salt" : null;
  factList.append(el("li", {},
    el("span", { class: `figure ${cls || ""}` }, f.figure, f.unit ? el("span", { class: "unit" }, f.unit) : null),
    el("p", {}, f.text),
    el("span", { class: "src" }, "Source: ", el("a", { href: f.url }, f.source.split(";")[0]),
      f.url2 ? ["; ", el("a", { href: f.url2 }, f.source.split(";")[1].trim())] : null)));
}

// --- proof readouts ----------------------------------------------------------------------------
const blob = (p) => `${cfg.blob_base}${p}`;
const rows = res.meter_reader.rows;
const bulkRule = rows.find((r) => r.dataset_key === "synthetic_digit_rule" && r.tag === "farm_bulk");
const toloka = rows.find((r) => r.dataset_key === "toloka");
const et = res.et_validation;

function readout(value, unit, text, linkText, href, cls) {
  return el("li", {},
    el("span", { class: `value ${cls || ""}` }, value, unit ? el("span", { class: "unit" }, ` ${unit}`) : null),
    el("p", {}, text),
    el("a", { href }, linkText));
}

const list = document.getElementById("readouts");
list.append(readout(String(bulkRule.confidently_wrong_n), `of ${bulkRule.n}`,
  "farm-meter photos accepted with a wrong number, once the meter's digit count is confirmed.",
  "Meter-reader results", "results.html#meter"));
list.append(readout((toloka.accuracy_when_accepted * 100).toFixed(1), "%",
  `of readings Saqi accepted from ${toloka.n} real household-meter photos were exactly right.`,
  "Real-photo results", "results.html#real"));
if (et) {
  list.append(readout(`r = ${et.openmeteo_et0_vs_wapor_ret.pearson_r.toFixed(2)}`, "",
    "between the weather input Saqi uses and FAO's satellite reference ET for Liwa farms.",
    "Satellite check", "results.html#satellite"));
}

// Live parity: run the JS engine on every vector exported from the Python engine.
const parityItem = readout("…", "", "engine cases checked against the Python engine.", "Parity test",
  blob("site/tests/parity.test.mjs"));
list.append(parityItem);
try {
  const [vec, cropsJson, defaults] = await Promise.all([
    loadJson("test-vectors.json"), loadJson("data/crops.json"), loadJson("data/defaults.json"),
  ]);
  const crops = indexCrops(cropsJson);
  const close = (a, b) => (a === null || b === null ? a === b : Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b)));
  let ok = 0;
  for (const v of vec.vectors) {
    const c = v.input;
    try {
      const r = computeWaterNeed({ crop: crops[c.crop], et0: c.et0, irrigation: c.irrigation, ecw: c.ecw ?? null,
        area: c.area ?? null, palms: c.palms ?? null, spacing: c.spacing ?? null, stage: c.stage ?? "mid",
        pumped: c.pumped ?? null, pumpFlow: c.pump_flow ?? null }, defaults);
      if (!v.expected.error && ["gross_m3", "over_irrigation", "run_time_hours", "lr_applied", "expected_yield_percent"]
        .every((k) => close(r[k], v.expected[k]))) ok++;
    } catch (e) {
      if (e instanceof EngineError && v.expected.error === e.message) ok++;
    }
  }
  const value = parityItem.querySelector(".value");
  value.textContent = String(ok);
  value.append(el("span", { class: "unit" }, ` of ${vec.vectors.length}`));
  parityItem.querySelector("p").textContent =
    "calculator cases match the tested Python engine. Checked in your browser just now.";
} catch {
  parityItem.querySelector(".value").textContent = "–";
}

keepUnits(document.getElementById("content"));
wireRepoLinks();
