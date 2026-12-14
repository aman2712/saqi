// Home page: a well you scroll down. Every number is computed in the browser by the same engine
// as the bot (js/engine.js, checked against the Python engine), or read from the results files.
import { el, keepUnits, loadJson, reducedMotion, siteConfig, wireRepoLinks } from "./common.js";
import { EngineError, computeWaterNeed, indexCrops } from "./engine.js";

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, reducedMotion() ? 0 : ms));
const fmt1 = (x) => x.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const fmt0 = (x) => Math.round(x).toLocaleString("en-US");
const hm = (h) => {
  const t = Math.round(h * 60), H = Math.floor(t / 60), M = t % 60;
  return H && M ? `${H} h ${M} min` : H ? `${H} h` : `${M} min`;
};

const [facts, res, demo, cropsJson, defaults, cfg] = await Promise.all([
  loadJson("data/facts.json"), loadJson("data/results.json"), loadJson("data/demo_readings.json"),
  loadJson("data/crops.json"), loadJson("data/defaults.json"), siteConfig(),
]);
const crops = indexCrops(cropsJson);
const farm = demo.farm;
const run = (et0, extra = {}) => computeWaterNeed({
  crop: crops[farm.crop], et0, irrigation: farm.irrigation, ecw: farm.ec_pen_value_dsm,
  palms: farm.palms, spacing: farm.spacing, pumpFlow: farm.pump_flow, ...extra }, defaults);

// ---------------------------------------------------------------- odometer
function odometer(box, length) {
  box.replaceChildren();
  const wheels = [];
  for (let i = 0; i < length; i++) {
    const strip = el("div", { class: "strip" }, ...[..."0123456789"].map((d) => el("span", {}, d)));
    const wheel = el("div", { class: "wheel" }, strip);
    box.append(wheel);
    wheels.push({ wheel, strip });
  }
  return (digits) => wheels.forEach(({ wheel, strip }, i) => {
    const ch = digits[i] ?? "0";
    wheel.classList.toggle("unknown", ch === "?");
    const n = ch === "?" ? 0 : Number(ch);
    strip.style.transitionDelay = reducedMotion() ? "0s" : `${i * 90}ms`;
    strip.style.transform = `translateY(${-n * 10}%)`;
  });
}

// ---------------------------------------------------------------- hero
const day1 = demo.photos.find((p) => p.day === 1);
const todayEt0 = demo.et0.days[1].et0_mm;
const today = run(todayEt0);
$("hero-answer").textContent = `Run the pump ${hm(today.run_time_hours)}`;
const heroOdo = odometer($("hero-odo"), day1.reader.raw_digits.length);
heroOdo("0000000");
requestAnimationFrame(() => setTimeout(() => heroOdo(day1.reader.raw_digits), 350));

// ---------------------------------------------------------------- the problem
const factList = $("facts");
for (const f of facts.problem) {
  factList.append(el("li", {},
    el("span", { class: "fig" }, f.figure, f.unit ? (f.unit === "%" ? f.unit : ` ${f.unit}`) : ""),
    el("div", {}, el("p", {}, f.text),
      el("span", { class: "src" }, el("a", { href: f.url }, f.source.split(";")[0])))));
}
const drop = facts.water_table_drop;
$("drop-src").href = drop.url;

const cut = { water: $("cut-water"), line: $("cut-dim-line"), drop: $("cut-drop"), year: $("cut-year") };
const SHIFT = 150; // px in the drawing for the 14 m drop (illustrative scale)
const problem = $("problem");
function onProblemScroll() {
  const r = problem.getBoundingClientRect();
  const span = r.height - innerHeight;
  const p = span > 0 ? Math.min(1, Math.max(0, -r.top / span)) : 1;
  const k = reducedMotion() ? 1 : p;
  cut.water.style.transform = `translateY(${k * SHIFT}px)`;
  cut.line.setAttribute("y2", String(200 + k * SHIFT));
  cut.drop.textContent = String(Math.round(k * drop.metres));
  cut.year.textContent = String(Math.round(k * drop.years));
}

// ---------------------------------------------------------------- borehole rail
const links = [...document.querySelectorAll(".bore a")];
const sections = links.map((a) => document.querySelector(a.getAttribute("href")));
const darkFrom = sections.indexOf($("try"));
function onScroll() {
  const max = document.documentElement.scrollHeight - innerHeight;
  document.documentElement.style.setProperty("--depth", String(max > 0 ? scrollY / max : 0));
  let current = 0;
  sections.forEach((s, i) => { if (s.getBoundingClientRect().top < innerHeight * 0.45) current = i; });
  links.forEach((a, i) => a.setAttribute("aria-current", String(i === current)));
  document.body.classList.toggle("dark-rail", current >= darkFrom);
  onProblemScroll();
}
addEventListener("scroll", onScroll, { passive: true });
addEventListener("resize", onScroll);
onScroll();

// ---------------------------------------------------------------- try it: chat simulation
const chat = $("chat"), actions = $("chat-actions"), lab = $("lab");
const labOdo = odometer($("lab-odo"), 7);
const shots = [...document.querySelectorAll(".shot")];
const PHOTOS = {
  day0: demo.photos.find((p) => p.day === 0),
  day1,
  glare: demo.glare_photo,
};
let baseline = null; // { value, raw } once confirmed

function bubble(cls, content) {
  const b = el("div", { class: `bubble ${cls}` });
  if (typeof content === "string") b.innerHTML = content; else b.append(content);
  chat.append(b);
  chat.scrollTop = chat.scrollHeight;
  return b;
}
function setActions(...buttons) { actions.replaceChildren(...buttons); }
function stepOn(name, on = true) { lab.querySelector(`[data-step="${name}"]`).classList.toggle("on", on); }
function check(ok, text) { return el("li", { class: ok ? "ok" : "no" }, text); }
async function showChecks(items) {
  const ul = $("lab-checks");
  ul.replaceChildren(...items);
  for (const li of items) { await sleep(380); li.classList.add("show"); }
}
const B = (x) => `<b>${String(x).replace(/ /g, "\u00a0")}</b>`;

async function send(key) {
  const photo = PHOTOS[key];
  const r = photo.reader;
  shots.forEach((s) => { s.disabled = true; });
  setActions();
  ["read", "check", "calc"].forEach((s) => stepOn(s, false));
  $("lab-read").textContent = "";
  $("lab-calc").textContent = "";
  $("lab-checks").replaceChildren();
  labOdo("0000000");

  $("lab-img").src = `assets/demo/web/${photo.file.replace(".png", ".webp")}`;
  lab.classList.add("active", "scanning");
  bubble("out photo", el("img", { src: `assets/demo/web/${photo.file.replace(".png", ".webp")}`, alt: "Meter photo", width: 170, height: 128 }));
  const typing = bubble("in typing", "Reading the meter");

  await sleep(2300);
  lab.classList.remove("scanning");
  stepOn("read");
  labOdo(r.raw_digits || "???????");
  $("lab-read").textContent = r.value === null
    ? `Some wheels can't be read. The model is only ${Math.round(r.confidence * 100)} % sure.`
    : `It reads ${fmt0(r.value)} m³, and is ${Math.round(r.confidence * 100)} % sure.`;
  await sleep(1500);
  stepOn("check");

  let reply;
  if (r.value === null) {
    await showChecks([check(false, "Some wheels are hidden by glare"),
      check(false, `Only ${Math.round(r.confidence * 100)} % sure; Saqi needs 80 %`)]);
    $("lab-calc").textContent = "Nothing to calculate. Saqi asks for a better photo instead of guessing.";
    reply = "📷 I couldn't read the digits clearly. Tip: step back and tilt the phone so the light doesn't reflect on the glass, then send a new photo.";
  } else if (!baseline) {
    await showChecks([check(true, `${Math.round(r.confidence * 100)} % sure (needs 80 %)`),
      check(true, "First reading for this farm: ask the farm to confirm it")]);
    $("lab-calc").textContent = "Nothing yet. Saqi needs two readings a day apart to know how much was pumped.";
    reply = `I read ${B(`${fmt0(r.value)} m³`)}. Correct? Reply YES or send a new photo.`;
  } else if (r.value <= baseline.value) {
    await showChecks([check(false, `${fmt0(r.value)} is not higher than the last reading, ${fmt0(baseline.value)}`)]);
    $("lab-calc").textContent = "Meters only count up, so Saqi asks for a new photo.";
    reply = `📷 I read ${B(`${fmt0(r.value)} m³`)}, which is not higher than your last reading, ${B(`${fmt0(baseline.value)} m³`)}. Meters only count up, so please send a new photo.`;
  } else {
    const pumped = r.value - baseline.value;
    const cap = farm.pump_flow * 24;
    await showChecks([
      check(true, `Higher than yesterday (${fmt0(baseline.value)})`),
      check(true, `${fmt0(pumped)} m³ is possible for this pump in a day (up to ${fmt0(cap)})`),
      check(true, "Same number of wheels as the confirmed meter"),
      check(true, `${Math.round(r.confidence * 100)} % sure (needs 80 %)`),
    ]);
    const y = run(demo.et0.days[0].et0_mm, { pumped });
    const diff = Math.abs(y.over_irrigation) * 100;
    const word = y.over_irrigation > 0.1 ? "more" : y.over_irrigation < -0.1 ? "less" : null;
    $("lab-calc").textContent =
      `Pumped ${fmt0(pumped)} m³ since yesterday. Yesterday's weather (${demo.et0.days[0].et0_mm} mm of evaporation) means the palms needed ${fmt1(y.gross_m3)} m³, ` +
      `including ${fmt1(y.gross_m3 * y.lr_applied)} m³ to wash out salt. Today's forecast (${todayEt0} mm) needs ${fmt1(today.gross_m3)} m³, so ${hm(today.run_time_hours)} at ${farm.pump_flow} m³/h.`;
    reply = `📊 Yesterday you pumped ${B(`${fmt0(pumped)} m³`)}; the date palms needed ${B(`${fmt1(y.gross_m3)} m³`)}.\n` +
      (word ? `That is ${B(`${Math.round(diff)}%`)} ${word} than needed.\n` : "That is close to what the palms needed.\n") +
      `⏱ Run the pump today for ${B(hm(today.run_time_hours))}.`;
  }
  await sleep(900);
  stepOn("calc");
  typing.remove();
  bubble("in", reply);

  if (r.value !== null && !baseline) {
    const yes = el("button", { type: "button" }, "YES");
    yes.addEventListener("click", async () => {
      setActions();
      bubble("out", "YES");
      await sleep(600);
      baseline = { value: r.value };
      bubble("in", `✅ Saved ${B(`${fmt0(r.value)} m³`)} as your starting reading.\nTomorrow, send a new photo.`);
      shots.forEach((s) => { s.disabled = false; });
      const next = shots.find((s) => s.dataset.photo === "day1");
      if (key === "day0") next.focus();
    });
    setActions(yes);
    shots.forEach((s) => { s.disabled = false; });
    return;
  }
  const again = el("button", { type: "button" }, "Start over");
  again.addEventListener("click", () => {
    baseline = null;
    chat.replaceChildren(chat.firstElementChild ?? el("div"));
    chat.replaceChildren(el("div", { class: "bubble in" }, "👋 Hello! I'm Saqi. Send me a photo of your water meter each day and I'll tell you how long to run the pump."));
    lab.classList.remove("active");
    ["read", "check", "calc"].forEach((s) => stepOn(s, false));
    setActions();
    shots.forEach((s) => s.classList.remove("sent"));
  });
  setActions(again);
  shots.forEach((s) => { s.disabled = false; });
}
shots.forEach((s) => s.addEventListener("click", () => { s.classList.add("sent"); send(s.dataset.photo); }));

// ---------------------------------------------------------------- your farm
const loc = defaults.location;
let liveEt0 = demo.et0.days[0].et0_mm;
let et0Live = false;
const grove = $("grove");
for (let i = 0; i < 200; i++) grove.append(el("i"));
const inputs = ["palms", "ecw", "pumped"].map($);

function paint() {
  inputs.forEach((i) => i.style.setProperty("--p", `${((i.value - i.min) / (i.max - i.min)) * 100}%`));
  const palms = Number($("palms").value), ecw = Number($("ecw").value), pumped = Number($("pumped").value);
  const irrigation = document.querySelector('input[name="irr"]:checked').value;
  $("o-palms").textContent = fmt0(palms);
  $("o-ecw").textContent = `${ecw} dS/m`;
  $("o-pumped").textContent = `${fmt0(pumped)} m³`;

  const per = palms > 200 ? Math.ceil(palms / 200) : 1;
  const dots = Math.round(palms / per);
  [...grove.children].forEach((d, i) => d.classList.toggle("on", i < dots));

  let r;
  try {
    r = computeWaterNeed({ crop: crops.date_palm, et0: liveEt0, irrigation, ecw: ecw > 0 ? ecw : null,
      palms, spacing: farm.spacing, pumped, pumpFlow: farm.pump_flow }, defaults);
  } catch (e) {
    if (!(e instanceof EngineError)) throw e;
    return;
  }
  const y = r.expected_yield_percent;
  grove.classList.toggle("salty", y !== null && y < 90 && y >= 50);
  grove.classList.toggle("too-salty", r.gross_m3 === null || (y !== null && y < 50));

  if (r.gross_m3 === null) {
    $("r-need").textContent = "–";
    $("r-pumped").textContent = `${fmt0(pumped)} m³`;
    $("t-need").style.height = "0";
    $("t-pumped").style.height = "40%";
    $("r-verdict").textContent = "This water is too salty for date palms. Extra water can't wash the salt out.";
    $("r-verdict").className = "verdict-line over";
    $("r-run").textContent = "–";
    $("r-salt").textContent = "";
    return;
  }
  const top = Math.max(r.gross_m3, pumped, 1) * 1.12;
  $("t-need").style.height = `${(r.gross_m3 / top) * 100}%`;
  $("t-pumped").style.height = `${(pumped / top) * 100}%`;
  $("r-need").textContent = `${fmt1(r.gross_m3)} m³`;
  $("r-pumped").textContent = `${fmt0(pumped)} m³`;
  const o = r.over_irrigation;
  const v = $("r-verdict");
  if (Math.abs(o) <= 0.1) { v.textContent = "That's about what the palms need."; v.className = "verdict-line"; }
  else if (o > 0) { v.textContent = `That's ${Math.round(o * 100)} % more water than the palms need.`; v.className = "verdict-line over"; }
  else { v.textContent = `That's ${Math.round(-o * 100)} % less water than the palms need.`; v.className = "verdict-line"; }
  $("r-run").textContent = hm(r.run_time_hours);
  $("r-salt").textContent = ecw > 0
    ? `Includes ${fmt1(r.gross_m3 * r.lr_applied)} m³ to wash salt below the roots. Expected harvest: ${Math.round(y)} % of full.`
    : "No salt in the water: no extra water for flushing.";
  keepUnits($("farm"));
}
$("farm-form").addEventListener("input", paint);
paint();

(async () => {
  try {
    const q = new URLSearchParams({ latitude: loc.latitude, longitude: loc.longitude,
      daily: "et0_fao_evapotranspiration", timezone: loc.timezone, forecast_days: "1" });
    const resp = await fetch(`https://api.open-meteo.com/v1/forecast?${q}`);
    const v = (await resp.json()).daily.et0_fao_evapotranspiration[0];
    if (!(v > 0)) throw new Error("no ET0");
    liveEt0 = v;
    et0Live = true;
  } catch { /* keep the saved forecast */ }
  $("et0-status").textContent = et0Live
    ? `Live weather for Mezaira'a from Open-Meteo: ${liveEt0.toFixed(2)} mm of water evaporates today.`
    : `Live weather unavailable, using a saved forecast for Mezaira'a (${liveEt0} mm, ${demo.et0.days[0].date}).`;
  $("et0-text").textContent = et0Live ? "today's live weather at Mezaira'a" : "a saved weather forecast for Mezaira'a";
  paint();
})();

// ---------------------------------------------------------------- trust: the guard
const DRAFTS = {
  honest: "⏱ Good morning! Please run the pump for {run_time} today. That gives your palms {need}.",
  liar: "⏱ Good morning! Please run the pump for {run_time} today, ideally before 9 am. That gives your palms {need}.",
};
const FACTS = { run_time: hm(today.run_time_hours), need: `${fmt1(today.gross_m3)} m³` };
const TEMPLATE = `⏱ Recommended pump time today: ${FACTS.run_time}.`;
const allowed = new Set(Object.values(FACTS).flatMap((v) => v.match(/\d+(?:[.,]\d+)*/g)));
let draft = "honest";
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
const guardSteps = [...$("guard").children];

function resetGuard() {
  guardSteps.forEach((li) => li.classList.remove("on", "bad"));
  $("g-draft").innerHTML = esc(DRAFTS[draft]).replace(/\{(\w+)\}/g, '<span class="blank">{$1}</span>');
  ["g-filled", "g-check", "g-final"].forEach((id) => { $(id).textContent = ""; });
  guardSteps[0].classList.add("on");
}
document.querySelectorAll(".pill").forEach((b) => b.addEventListener("click", () => {
  draft = b.dataset.draft;
  document.querySelectorAll(".pill").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  resetGuard();
}));
$("g-run").addEventListener("click", async () => {
  resetGuard();
  const btn = $("g-run");
  btn.disabled = true;
  const filled = DRAFTS[draft].replace(/\{(\w+)\}/g, (_, k) => FACTS[k]);
  await sleep(500);
  guardSteps[1].classList.add("on");
  $("g-filled").textContent = filled;
  await sleep(900);
  guardSteps[2].classList.add("on");
  let bad = false;
  $("g-check").innerHTML = esc(filled).replace(/\d+(?:[.,]\d+)*/g, (n) => {
    const ok = allowed.has(n);
    bad ||= !ok;
    return `<span class="num ${ok ? "ok" : "bad"}">${n}</span>`;
  });
  if (bad) guardSteps[2].classList.add("bad");
  await sleep(1100);
  guardSteps[3].classList.add("on");
  $("g-final").textContent = bad ? TEMPLATE : filled;
  if (bad) $("g-final").append(el("span", { class: "muted small", style: "display:block;margin-top:.5rem;font-weight:400" },
    "The AI's message was thrown away. This is the fixed, checked message."));
  btn.disabled = false;
  btn.textContent = "Run it again";
});
resetGuard();

// ---------------------------------------------------------------- proof
const blob = (p) => `${cfg.blob_base}${p}`;
const rows = res.meter_reader.rows;
const bulkRule = rows.find((r) => r.dataset_key === "synthetic_digit_rule" && r.tag === "farm_bulk");
const toloka = rows.find((r) => r.dataset_key === "toloka");
const et = res.et_validation;
function proof(value, small, text, linkText, href) {
  return el("li", {}, el("div", { class: "v" }, value, small ? el("small", {}, small) : null),
    el("p", {}, text), el("a", { href }, linkText));
}
const list = $("proof-list");
list.append(
  proof("2", "people", "outside the team used the live bot on 14 Dec 2026: one on their own phone, and a farmer in a session where a helper typed for them. The problems they found were fixed the same day.",
    "Read the testing reports", blob("docs/testing/TESTING.md")),
  proof(String(bulkRule.confidently_wrong_n), `of ${bulkRule.n}`, "farm-meter photos (dust, sun, sand) were accepted with a wrong number, once the meter's digit count was confirmed.",
    "Meter-reader results", "results.html#meter"),
  proof(`${(toloka.accuracy_when_accepted * 100).toFixed(1)}`, "%", `of the readings Saqi accepted from ${toloka.n} real, messy household-meter photos were exactly right. The rest it asked to retake.`,
    "Real-photo results", "results.html#real"),
  proof("4.7", "s", "median time for Saqi to answer a meter photo in a live tester session.",
    "Session numbers", blob("docs/testing/demos/tester2/session_stats.md")),
);
if (et) list.append(proof(et.openmeteo_et0_vs_wapor_ret.pearson_r.toFixed(2), "",
  "is how closely the weather data Saqi uses tracks FAO's satellite data for Liwa farms (1.00 would be a perfect match).", "Satellite check", "results.html#satellite"));

const parity = proof("…", "", "calculator cases match the tested Python engine, checked in your browser just now.", "Parity test", blob("site/tests/parity.test.mjs"));
list.append(parity);
try {
  const vec = await loadJson("test-vectors.json");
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
  const val = parity.querySelector(".v");
  val.replaceChildren(String(ok), el("small", {}, `of ${vec.vectors.length}`));
} catch {
  parity.querySelector(".v").textContent = "–";
}

keepUnits(document.querySelector("main"));
wireRepoLinks();
