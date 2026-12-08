import { countUp, el, fmt, keepUnits, loadJson, siteConfig, wireRepoLinks } from "./common.js";
import { EngineError, computeWaterNeed, hoursMinutes, indexCrops } from "./engine.js";

const $ = (id) => document.getElementById(id);
const [cropsJson, defaults, vectors, cfg] = await Promise.all([
  loadJson("data/crops.json"), loadJson("data/defaults.json"), loadJson("test-vectors.json"), siteConfig(),
]);
const crops = indexCrops(cropsJson);
$("n-vectors").textContent = `all ${vectors.vectors.length} cases`;
const hm = (h) => hoursMinutes(h).replace(/ /g, "\u00a0");

const doc = (anchor) => `${cfg.blob_base}docs/assumptions.md${anchor}`;
const ANCHOR = {
  formulas: "#formulas",
  kc: "#crop-factors-kc-fao-56-table-12",
  salt: "#salt-tolerance-fao-29-table-4",
  defaults: "#defaults-assumptions-override-them-per-farm",
};
const IRR_LABEL = { drip: "Drip", bubbler: "Bubbler", flood: "Flood or basin" };

// --- form setup -------------------------------------------------------------------------------
for (const c of Object.values(crops)) {
  $("crop").append(el("option", { value: c.key }, c.name + (c.kc.verified ? "" : " (stand-in values)")));
}
for (const k of Object.keys(defaults.irrigation_methods)) $("irrigation").append(el("option", { value: k }, IRR_LABEL[k] || k));
defaults.locations.forEach((loc, i) => $("location").append(el("option", { value: String(i) }, loc.name)));

const palmsMode = () => document.querySelector('input[name="area_mode"]:checked').value === "palms";
document.querySelectorAll('input[name="area_mode"]').forEach((r) => r.addEventListener("change", () => {
  $("palm-inputs").hidden = !palmsMode();
  $("area-input").hidden = palmsMode();
  render();
}));
$("toggle-manual").addEventListener("click", () => {
  const box = $("manual-box");
  box.hidden = !box.hidden;
  $("toggle-manual").textContent = box.hidden ? "Enter ET0 by hand" : "Use the fetched ET0";
  if (!box.hidden) $("et0-manual").focus();
  render();
});
$("form").addEventListener("input", () => render());
$("location").addEventListener("change", fetchEt0);

// --- ET0 from Open-Meteo (same request as saqi/et0.py) ----------------------------------------
let fetched = null;
const dubai = (opts) => new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Dubai", ...opts });

async function fetchEt0() {
  const loc = defaults.locations[Number($("location").value)];
  const status = $("et0-status");
  status.className = "et0-status";
  status.textContent = `Fetching today's ET0 for ${loc.name}…`;
  fetched = null;
  render();
  const params = new URLSearchParams({ latitude: loc.latitude, longitude: loc.longitude,
    daily: "et0_fao_evapotranspiration", timezone: defaults.location.timezone });
  try {
    if (new URLSearchParams(location.search).has("offline")) throw new Error("offline test mode");
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 10000);
    const r = await fetch(`${defaults.open_meteo_base_url}?${params}`, { signal: ctrl.signal });
    clearTimeout(timer);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const data = await r.json();
    const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Dubai" }).format(new Date());
    const i = data.daily.time.indexOf(today);
    if (i < 0 || data.daily.et0_fao_evapotranspiration[i] === null) throw new Error(`no value for ${today}`);
    fetched = { today, value: data.daily.et0_fao_evapotranspiration[i], location: loc.name,
      at: dubai({ hour: "2-digit", minute: "2-digit" }).format(new Date()),
      days: data.daily.time.map((t, k) => [t, data.daily.et0_fao_evapotranspiration[k]]) };
    status.textContent = `Open-Meteo, ${loc.name}, ${dubai({ day: "numeric", month: "long" }).format(new Date())}, fetched at ${fetched.at} UAE time.`;
  } catch (e) {
    status.className = "et0-status problem";
    status.textContent = `Open-Meteo didn't answer (${e.message}). Enter today's ET0 by hand below to continue.`;
    $("manual-box").hidden = false;
    $("toggle-manual").textContent = "Use the fetched ET0";
  }
  render();
}

// --- rendering ------------------------------------------------------------------------------------
const num = (id) => { const v = $(id).value.trim(); return v === "" ? null : Number(v); };
const link = (text, anchor) => el("a", { href: doc(anchor) }, text);
let counted = false; // numbers count up once, on the first full result
let howId = 0;

function value(n, format, cls) {
  const node = el("span", { class: `val ${cls || ""}` });
  if (!counted) countUp(node, n, format); else node.textContent = format(n);
  return node;
}

/** One chain step: label, value, optional sub-line, and a "How" toggle with the formula. */
function step(label, val, sub, how, extra) {
  const id = `how-${howId++}`;
  const btn = el("button", { type: "button", class: "how-btn", "aria-expanded": "false", "aria-controls": id }, "How");
  const body = el("div", { class: "how-body", id, hidden: true }, ...how);
  btn.addEventListener("click", () => {
    const open = btn.getAttribute("aria-expanded") === "true";
    btn.setAttribute("aria-expanded", String(!open));
    body.hidden = open;
  });
  return el("li", {},
    el("div", { class: "row" }, el("span", { class: "label" }, label), val),
    sub ? el("p", { class: "sub" }, ...[].concat(sub)) : null,
    extra || null,
    el("div", { class: "how" }, btn, body));
}

/** Place a label at `pct` along a gauge, anchored so it stays inside the track. */
function lab(text, pct, where) {
  const anchor = pct < 15 ? "from-start" : pct > 85 ? "from-end" : "mid";
  return el("span", { class: `lab ${where} ${anchor}`, style: `inset-inline-start:${pct}%` }, text);
}

function waterGauge(pumped, need) {
  const max = Math.max(need * 2, pumped * 1.1);
  const p = (x) => Math.min(100, (100 * x) / max);
  return el("div", { class: "gauge water withlabels", role: "img",
    "aria-label": `Gauge: pumped ${fmt.num(pumped)} cubic metres against a need of ${fmt.num(need)}.` },
  el("div", { class: "track" },
    el("div", { class: "fill", style: `inline-size:${p(pumped)}%` }),
    el("div", { class: "tick", style: `inset-inline-start:${p(need)}%` }),
    lab(`need ${fmt.num(need)} m³`, p(need), "above"),
    lab(`pumped ${fmt.num(pumped)} m³`, p(pumped), "below")));
}

function saltGauge(ece, tol) {
  const max = tol.ece_max;
  const p = (x) => Math.min(100, (100 * x) / max);
  return el("div", { class: "gauge salt withlabels", role: "img",
    "aria-label": `Gauge: estimated soil salinity ${ece.toFixed(1)} dS/m. Yield losses start at ${tol.threshold_ece} and yield reaches zero at ${max}.` },
  el("div", { class: "track" },
    el("div", { class: "zone", style: `inset-inline-start:${p(tol.threshold_ece)}%; inset-inline-end:0` }),
    el("div", { class: "tick", style: `inset-inline-start:${p(tol.threshold_ece)}%` }),
    el("div", { class: "pin", style: `inset-inline-start:${p(ece)}%` }),
    el("span", { class: "lab above from-start", style: `inset-inline-start:${p(tol.threshold_ece)}%` }, `losses start at ${tol.threshold_ece}`),
    el("span", { class: "lab above from-end", style: "inset-inline-start:100%" }, `no yield at ${max}`),
    lab(`this soil ≈ ${ece.toFixed(1)} dS/m`, p(ece), "below")));
}

function render() {
  const chain = $("chain");
  const big = $("verdict-big");
  const sub = $("verdict-sub");
  const verdict = $("verdict");
  chain.innerHTML = "";
  $("warnings").innerHTML = "";
  verdict.classList.remove("too-saline");
  const manual = !$("manual-box").hidden && num("et0-manual") !== null;
  const et0 = manual ? num("et0-manual") : fetched ? fetched.value : null;
  if (et0 === null) {
    big.textContent = $("manual-box").hidden ? "Waiting for the weather…" : "Enter ET0 to see the result.";
    sub.textContent = "";
    return;
  }
  const crop = crops[$("crop").value];
  const input = { crop, et0, irrigation: $("irrigation").value, stage: $("stage").value, ecw: num("ecw"),
    area: palmsMode() ? null : num("area"), palms: palmsMode() ? num("palms") : null,
    spacing: palmsMode() ? num("spacing") : null, pumped: num("pumped"), pumpFlow: num("flow") };
  let r;
  try {
    r = computeWaterNeed(input, defaults);
  } catch (e) {
    if (!(e instanceof EngineError)) throw e;
    big.textContent = "Check the inputs";
    sub.textContent = `The engine stopped: ${e.message}.`;
    return;
  }
  const tooSaline = r.leaching && r.leaching.status === "too_saline";

  // verdict
  if (tooSaline) {
    verdict.classList.add("too-saline");
    big.className = "big salt";
    big.textContent = "Too saline for this crop";
    sub.textContent = `At ${input.ecw} dS/m, no amount of extra water can flush the salt below ${crop.name.toLowerCase()} roots.`;
  } else {
    big.className = "big";
    big.textContent = "";
    big.append(r.run_time_hours !== null ? `Run the pump ${hm(r.run_time_hours)}` : `Need ${fmt.num(r.gross_m3)} m³ today`);
    const parts = [`Today's need is ${fmt.num(r.gross_m3)} m³.`];
    if (r.over_irrigation !== null) {
      parts.push(`Yesterday's ${fmt.num(input.pumped)} m³ was ${Math.abs(r.over_irrigation * 100).toFixed(0)} % ${r.over_irrigation > 0 ? "more" : "less"} than that.`);
    }
    sub.textContent = parts.join(" ");
  }

  // 1. ET0
  const source = manual ? "entered by hand" : `Open-Meteo, ${fetched.location}, ${fetched.today}, fetched ${fetched.at}`;
  chain.append(step("Reference evapotranspiration, ET0", value(et0, (x) => `${x.toFixed(2)} mm/day`, "water"),
    `Source: ${source}.`,
    [el("p", {}, "How much water a reference grass surface would lose today, from the FAO-56 Penman-Monteith method, computed by Open-Meteo."),
      fetched && !manual ? el("p", { class: "small" }, "7-day forecast (mm/day): " +
        fetched.days.map(([d, v]) => `${d.slice(5)} ${v === null ? "–" : v.toFixed(2)}`).join(", ")) : null]));

  // 2. crop need
  const areaText = palmsMode() ? `${input.palms} palms at ${input.spacing} m spacing, ${fmt.int(r.area_m2)} m²` : `${fmt.int(r.area_m2)} m²`;
  chain.append(step("Crop water use, ETc", value(r.etc_mm, (x) => `${x.toFixed(2)} mm/day`, "water"),
    [`Over ${areaText}: `, el("span", { class: "water num" }, `${fmt.num(r.net_litres / 1000)} m³`), "."],
    [el("p", {}, el("code", {}, `ETc = Kc × ET0 = ${r.kc.toFixed(2)} × ${et0.toFixed(2)} = ${r.etc_mm.toFixed(2)} mm`)),
      el("p", {}, `Kc ${r.kc.toFixed(2)} for ${crop.name.toLowerCase()}, ${r.stage} stage, `,
        r.kc_verified ? "from " : "stand-in values, see ", link("FAO-56 Table 12", ANCHOR.kc), ". ",
        "1 mm of water over 1 m² is 1 litre. ", link("FAO-56 eq. 56", ANCHOR.formulas), "."),
      r.kc_note ? el("p", { class: "small" }, r.kc_note) : null]));

  // 3. salt
  const tol = crop.salt_tolerance;
  if (!r.leaching) {
    chain.append(step("Extra water to flush salt", el("span", { class: "val" }, "none"),
      "No well salinity given, so nothing is added.", [el("p", {}, "Enter the well's EC to include salt flushing.")]));
  } else if (r.leaching.status === "unknown_tolerance") {
    chain.append(step("Extra water to flush salt", el("span", { class: "val" }, "not known"),
      "There is no salt-tolerance data for this crop yet, so nothing is added.", [el("p", {}, link("Why", ANCHOR.salt), ".")]));
  } else {
    const ok = r.leaching.status === "ok";
    chain.append(step("Extra water to flush salt",
      ok ? value(r.leaching.lr * 100, (x) => `${x.toFixed(1)} %`, "salt") : el("span", { class: "val salt" }, "impossible"),
      ok ? [`Of the water applied, this share must drain below the roots. Expected yield at this salinity: `,
        el("span", { class: "salt num" }, `${r.expected_yield_percent.toFixed(0)} %`), "."]
        : "This water is too saline for the crop at any leaching rate.",
      [el("p", {}, el("code", {}, r.leaching.formula)),
        el("p", {}, `Soil salinity is estimated as ${defaults.ece_from_ecw_factor} × ECw = ${r.ece_estimated.toFixed(1)} dS/m. `,
          "Salt tolerance from ", link("FAO-29 Table 4", ANCHOR.salt), ". ",
          r.leaching.method === "high_frequency" ? "The drip form's source is still being confirmed." : "FAO-29 eq. 9.")],
      saltGauge(r.ece_estimated, tol)));
  }

  if (!tooSaline) {
    // 4. gross
    chain.append(step("Water to pump, gross need", value(r.gross_m3, (x) => `${fmt.num(x)} m³`, "water"),
      `Crop use plus salt flushing, divided by ${IRR_LABEL[r.irrigation].toLowerCase()} efficiency ${r.efficiency.toFixed(2)}.`,
      [el("p", {}, el("code", {}, `${fmt.int(r.net_litres)} L ÷ ((1 − ${r.lr_applied.toFixed(3)}) × ${r.efficiency.toFixed(2)}) = ${fmt.int(r.gross_litres)} L`)),
        el("p", {}, "The efficiency is an assumption until it's measured on pilot farms. ", link("Defaults", ANCHOR.defaults), ".")]));

    // 5. over / under
    if (r.over_irrigation !== null) {
      const word = r.over_irrigation > 0 ? "over" : "under";
      chain.append(step(`Yesterday: ${word}-irrigation`,
        value(Math.abs(r.over_irrigation * 100), (x) => `${x.toFixed(0)} %`, "water"),
        [el("span", { class: "water num" }, `${fmt.num(input.pumped)} m³`), " pumped against a need of ",
          el("span", { class: "water num" }, `${fmt.num(r.gross_m3)} m³`), "."],
        [el("p", {}, el("code", {}, `(${fmt.num(input.pumped)} − ${fmt.num(r.gross_m3)}) ÷ ${fmt.num(r.gross_m3)} = ${r.over_irrigation.toFixed(3)}`))],
        waterGauge(input.pumped, r.gross_m3)));
    }

    // 6. pump time
    if (r.run_time_hours !== null) {
      chain.append(step("Pump time for today", value(r.run_time_hours, (x) => hoursMinutes(x)),
        r.pumped_run_time_hours !== null ? `Yesterday's water took ${hoursMinutes(r.pumped_run_time_hours)}.` : null,
        [el("p", {}, el("code", {}, `${fmt.num(r.gross_m3)} m³ ÷ ${input.pumpFlow} m³/h = ${r.run_time_hours.toFixed(2)} h`))]));
    }
  }
  counted = true;
  for (const w of r.warnings) $("warnings").append(el("p", {}, w));
  keepUnits($("verdict"));
  keepUnits(chain);
}

wireRepoLinks();
fetchEt0();
