import { el, fmt, loadJson, siteConfig, wireRepoLinks } from "./common.js";
import { EngineError, computeWaterNeed, hoursMinutes, indexCrops } from "./engine.js";

const $ = (id) => document.getElementById(id);
const [cropsJson, defaults, vectors, cfg] = await Promise.all([
  loadJson("data/crops.json"), loadJson("data/defaults.json"), loadJson("test-vectors.json"),
  siteConfig(),
]);
const crops = indexCrops(cropsJson);
$("n-vectors").textContent = String(vectors.vectors.length);

const doc = (anchor) => `${cfg.blob_base}docs/assumptions.md${anchor}`;
const ANCHOR = {
  formulas: "#formulas",
  kc: "#crop-factors-kc-fao-56-table-12",
  salt: "#salt-tolerance-fao-29-table-4",
  defaults: "#defaults-assumptions-override-them-per-farm",
};

// --- form setup ---------------------------------------------------------------------------
for (const c of Object.values(crops)) {
  $("crop").append(el("option", { value: c.key }, c.name + (c.kc.verified ? "" : " (stand-in values)")));
}
const IRR_LABEL = { drip: "Drip", bubbler: "Bubbler", flood: "Flood / basin" };
for (const k of Object.keys(defaults.irrigation_methods)) {
  $("irrigation").append(el("option", { value: k }, IRR_LABEL[k] || k));
}
defaults.locations.forEach((loc, i) => {
  $("location").append(el("option", { value: String(i) }, loc.name));
});

document.querySelectorAll('input[name="area_mode"]').forEach((r) =>
  r.addEventListener("change", () => {
    const palms = document.querySelector('input[name="area_mode"]:checked').value === "palms";
    $("palm-inputs").hidden = !palms;
    $("area-input").hidden = palms;
    render();
  }));
$("toggle-manual").addEventListener("click", () => {
  const box = $("manual-box");
  box.hidden = !box.hidden;
  $("toggle-manual").textContent = box.hidden ? "Enter ET0 by hand" : "Use the fetched ET0";
  if (!box.hidden) $("et0-manual").focus();
  render();
});
$("form").addEventListener("input", render);
$("location").addEventListener("change", fetchEt0);

// --- ET0 from Open-Meteo (same request as saqi/et0.py) --------------------------------------
let fetched = null; // {today, value, days, location}

function todayInDubai() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Dubai" }).format(new Date());
}

async function fetchEt0() {
  const loc = defaults.locations[Number($("location").value)];
  $("et0-status").textContent = `Fetching today's ET0 for ${loc.name}…`;
  fetched = null;
  render();
  const params = new URLSearchParams({
    latitude: loc.latitude, longitude: loc.longitude,
    daily: "et0_fao_evapotranspiration", timezone: defaults.location.timezone,
  });
  try {
    if (new URLSearchParams(location.search).has("offline")) throw new Error("offline mode (test)");
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 10000);
    const r = await fetch(`${defaults.open_meteo_base_url}?${params}`, { signal: ctrl.signal });
    clearTimeout(timer);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const data = await r.json();
    const today = todayInDubai();
    const idx = data.daily.time.indexOf(today);
    if (idx < 0 || data.daily.et0_fao_evapotranspiration[idx] === null) throw new Error(`no value for ${today}`);
    fetched = {
      today, value: data.daily.et0_fao_evapotranspiration[idx], location: loc.name,
      days: data.daily.time.map((t, i) => [t, data.daily.et0_fao_evapotranspiration[i]]),
    };
    $("et0-status").textContent = `Open-Meteo ET0 for ${loc.name}, ${today}: ${fetched.value.toFixed(2)} mm/day.`;
  } catch (e) {
    $("et0-status").innerHTML = "";
    $("et0-status").append(el("span", { class: "notice", style: "display:block" },
      `Couldn't fetch ET0 from Open-Meteo (${e.message}). Enter ET0 by hand below.`));
    $("manual-box").hidden = false;
    $("toggle-manual").textContent = "Use the fetched ET0";
  }
  render();
}

// --- calculation and rendering -----------------------------------------------------------------
const num = (id) => {
  const v = $(id).value.trim();
  return v === "" ? null : Number(v);
};

function link(text, anchor) {
  return el("a", { href: doc(anchor) }, text);
}

function step(title, value, ...rest) {
  return el("li", {}, el("h3", {}, title), value ? el("div", { class: "value" }, value) : null, ...rest);
}

function render() {
  const steps = $("steps");
  const head = $("headline");
  steps.innerHTML = "";
  const manual = !$("manual-box").hidden && num("et0-manual") !== null;
  const et0 = manual ? num("et0-manual") : fetched ? fetched.value : null;
  if (et0 === null) {
    head.textContent = fetched === null && $("manual-box").hidden ? "Waiting for ET0…" : "Enter ET0 to see the result.";
    return;
  }
  const palmsMode = document.querySelector('input[name="area_mode"]:checked').value === "palms";
  const crop = crops[$("crop").value];
  const input = {
    crop, et0, irrigation: $("irrigation").value, stage: $("stage").value, ecw: num("ecw"),
    area: palmsMode ? null : num("area"), palms: palmsMode ? num("palms") : null,
    spacing: palmsMode ? num("spacing") : null, pumped: num("pumped"), pumpFlow: num("flow"),
  };
  let r;
  try {
    r = computeWaterNeed(input, defaults);
  } catch (e) {
    if (!(e instanceof EngineError)) throw e;
    head.className = "headline notice";
    head.textContent = `Check the inputs: ${e.message}.`;
    return;
  }
  const source = manual ? "entered by hand" : `Open-Meteo, ${fetched.location}, ${fetched.today}`;

  // headline
  head.className = "headline";
  if (r.leaching && r.leaching.status === "too_saline") {
    head.className = "headline notice bad";
    head.textContent = `This well water (${input.ecw} dS/m) is too saline for ${crop.name.toLowerCase()}: no amount of extra water can flush the salt.`;
  } else {
    const parts = [`Today's need: ${fmt.num(r.gross_m3)} m³.`];
    if (r.run_time_hours !== null) parts.push(`Run the pump ${hoursMinutes(r.run_time_hours)}.`);
    if (r.over_irrigation !== null) {
      const word = r.over_irrigation > 0 ? "more" : "less";
      parts.push(`Yesterday's ${fmt.num(input.pumped)} m³ was ${Math.abs(r.over_irrigation * 100).toFixed(0)} % ${word} than this.`);
    }
    head.textContent = parts.join(" ");
  }

  // 1 ET0
  const s1 = step("Reference evapotranspiration (ET0)", `${et0.toFixed(2)} mm/day`,
    el("p", { class: "muted" }, `Source: ${source}. FAO-56 Penman-Monteith, as computed by Open-Meteo.`));
  if (fetched && !manual) {
    s1.append(el("p", { class: "muted small" }, "7-day forecast (mm/day): " +
      fetched.days.map(([d, v]) => `${d.slice(5)}: ${v === null ? "–" : v.toFixed(2)}`).join(", ")));
  }
  steps.append(s1);

  // 2 Kc
  steps.append(step("Crop coefficient (Kc)", r.kc.toFixed(2),
    el("p", { class: "muted" }, `${crop.name}, ${r.stage} stage. `,
      r.kc_verified ? "Checked against " : "Not verified: stand-in values. See ",
      link("FAO-56 Table 12", ANCHOR.kc), "."),
    r.kc_note ? el("p", { class: "muted small" }, r.kc_note) : null));

  // 3 crop need
  steps.append(step("Crop water need (ETc = Kc × ET0)", `${r.etc_mm.toFixed(2)} mm/day`,
    el("p", { class: "formula" }, `${r.kc.toFixed(2)} × ${et0.toFixed(2)} = ${r.etc_mm.toFixed(2)} mm`),
    el("p", { class: "muted" }, `Over ${fmt.int(r.area_m2)} m² ${palmsMode ? `(${input.palms} palms × ${input.spacing} m × ${input.spacing} m)` : ""}: `,
      `${fmt.int(r.net_litres)} litres = ${fmt.num(r.net_litres / 1000)} m³ (1 mm on 1 m² is 1 litre). `,
      link("FAO-56 eq. 56", ANCHOR.formulas), ".")));

  // 4 salt
  const salt = step("Extra water to flush salt (leaching requirement)", null);
  if (!r.leaching) {
    salt.append(el("p", {}, "No well salinity given, so no extra water is added."));
  } else if (r.leaching.status === "ok") {
    salt.append(el("div", { class: "value" }, `LR = ${r.leaching.lr.toFixed(3)}`),
      el("p", { class: "formula" }, r.leaching.formula),
      el("p", { class: "muted" }, `${(r.leaching.lr * 100).toFixed(1)} % of the water applied has to drain below the roots to carry the salt away. Formula: `,
        link("FAO-29", ANCHOR.formulas),
        r.leaching.method === "high_frequency" ? " (the drip form's source is still being confirmed)." : " eq. 9."));
  } else if (r.leaching.status === "too_saline") {
    salt.append(el("p", { class: "notice bad" }, r.leaching.message));
  } else {
    salt.append(el("p", { class: "notice" }, "No salt-tolerance data for this crop yet, so no extra water is added. ",
      link("Why", ANCHOR.salt), "."));
  }
  steps.append(salt);

  // 5 yield
  if (r.expected_yield_percent !== null) {
    steps.append(step("Expected yield at this salinity", `${r.expected_yield_percent.toFixed(0)} % of full yield`,
      el("p", { class: "formula" }, `Soil ECe ≈ ${defaults.ece_from_ecw_factor} × ECw = ${r.ece_estimated.toFixed(1)} dS/m; Y = 100 − b(ECe − a)`),
      el("p", { class: "muted" }, "Salt tolerance a and b from ", link("FAO-29 Table 4", ANCHOR.salt), ".")));
  }

  // 6 gross
  if (r.gross_m3 !== null) {
    steps.append(step("Water to pump (gross need)", `${fmt.num(r.gross_m3)} m³/day`,
      el("p", { class: "formula" }, `${fmt.int(r.net_litres)} L ÷ ((1 − ${r.lr_applied.toFixed(3)}) × ${r.efficiency.toFixed(2)}) = ${fmt.int(r.gross_litres)} L`),
      el("p", { class: "muted" }, `Irrigation efficiency ${r.efficiency.toFixed(2)} is an assumption for ${IRR_LABEL[r.irrigation].toLowerCase()}. `,
        link("Defaults", ANCHOR.defaults), ".")));
  }

  // 7 compare
  if (r.over_irrigation !== null) {
    const pct = (r.over_irrigation * 100).toFixed(0);
    steps.append(step("Compared with what was pumped",
      `${r.over_irrigation > 0 ? "Over" : "Under"}-irrigation: ${Math.abs(pct)} %`,
      el("p", { class: "formula" }, `(${fmt.num(input.pumped)} − ${fmt.num(r.gross_m3)}) ÷ ${fmt.num(r.gross_m3)} = ${(r.over_irrigation).toFixed(3)}`)));
  }

  // 8 pump time
  if (r.run_time_hours !== null) {
    steps.append(step("Recommended pump time", hoursMinutes(r.run_time_hours),
      el("p", { class: "formula" }, `${fmt.num(r.gross_m3)} m³ ÷ ${input.pumpFlow} m³/h = ${r.run_time_hours.toFixed(2)} h`),
      r.pumped_run_time_hours !== null
        ? el("p", { class: "muted" }, `Yesterday's ${fmt.num(input.pumped)} m³ was ${hoursMinutes(r.pumped_run_time_hours)} of pumping.`)
        : null));
  }

  if (r.warnings.length) {
    steps.append(el("li", {}, el("h3", {}, "Notes"), ...r.warnings.map((w) => el("p", { class: "muted" }, w))));
  }
}

wireRepoLinks();
fetchEt0();
