// Demo chat replay. Readings and validation outcomes come from data/demo_readings.json (the
// real meter reader and validation rules). Every water figure is computed here, at render
// time, by the engine. No number in a reply is typed by hand.

import { el, loadJson, wireRepoLinks } from "./common.js";
import { computeWaterNeed, hoursMinutes, indexCrops } from "./engine.js";
import { T } from "./i18n.js";

const [demo, cropsJson, defaults] = await Promise.all([
  loadJson("data/demo_readings.json"), loadJson("data/crops.json"), loadJson("data/defaults.json"),
]);
const crops = indexCrops(cropsJson);
const farm = demo.farm;
document.getElementById("model").textContent =
  `${demo.reader.model}, effort ${demo.reader.effort}, prompt ${demo.reader.prompt_version}`;

// --- helpers --------------------------------------------------------------------------------
const DAY0 = new Date(`${demo.et0.days[0].date}T12:00:00Z`);
const dateOf = (d) => new Date(DAY0.getTime() + d * 86400000);
const longDate = (d) => dateOf(d).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
const shortDate = (d) => dateOf(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const et0For = (d) => (demo.et0.days[d] ? demo.et0.days[d].et0_mm : null);
const m3 = (x) => x.toLocaleString("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const int = (x) => Math.round(x).toLocaleString("en-US");
const pct = (x) => Math.abs(Math.round(x * 100));

// EC is unknown until the pen photo on day 1 (after that morning's meter reply).
const ECW_FROM_DAY = 1;
function engine(day, { pumped = null, withEc = day >= ECW_FROM_DAY } = {}) {
  return computeWaterNeed({
    crop: crops[farm.crop], et0: et0For(day), irrigation: farm.irrigation,
    palms: farm.palms, spacing: farm.spacing, pumped, pumpFlow: farm.pump_flow,
    ecw: withEc ? farm.ec_pen_value_dsm : null,
  }, defaults);
}

const photo = (d) => demo.photos[d];
const readerMeta = (p) => {
  const r = p.reader;
  const issues = r.issues.length ? `, issues: ${r.issues.join(", ")}` : "";
  return `Meter reader output: ${r.raw_digits ?? "no number"} (confidence ${r.confidence.toFixed(2)}${issues}).`;
};
const imgAlt = (p) => `Photo of the farm's bulk water meter (synthetic image). The counter shows ${p.true_reading}.`;

// --- the script -------------------------------------------------------------------------------
const M = [];
const saqi = (text, extra = {}) => M.push({ from: "saqi", text, ...extra });
const worker = (text, extra = {}) => M.push({ from: "farm", who: "Farm worker", text, ...extra });
const owner = (text, extra = {}) => M.push({ from: "farm", who: "Farm owner", text, ...extra });
const day = (d) => M.push({ day: longDate(d) });

function dailyReply(d) {
  // Photo of morning d: water pumped on day d-1, compared with day d-1's need.
  const p = photo(d);
  const pumped = p.validation.pumped_m3;
  const r = engine(d - 1, { pumped });
  const word = r.over_irrigation > 0 ? "more" : "less";
  let text = `Meter: ${int(p.reader.value)} m³.\n` +
    `Yesterday (${shortDate(d - 1)}) the pump delivered ${m3(pumped)} m³. The palms needed ${m3(r.gross_m3)} m³, ` +
    `so that's ${pct(r.over_irrigation)} % ${word} than needed.`;
  if (et0For(d) !== null) {
    // The morning reply on day 1 comes before the EC photo, so EC is only known from day 2.
    const today = engine(d, { withEc: d > ECW_FROM_DAY });
    text += `\nToday, run the pump for ${hoursMinutes(today.run_time_hours)}.`;
  }
  return { text, r, pumped };
}

// Day 0: onboarding and first reading
day(0);
saqi("Welcome to Saqi. I'll help you give your palms the water they need, and no more. A few quick questions first.");
saqi("What do you grow, and how many trees?");
worker(`Date palms. ${farm.palms} trees.`);
saqi("How far apart are the palms?");
worker(`${farm.spacing} metres.`);
saqi("How do you water them: drip, bubbler or flooding the basins?");
worker(farm.irrigation === "drip" ? "Drip." : farm.irrigation);
saqi("How much does the pump deliver in an hour? It's usually written on the pump's plate.");
worker(`${farm.pump_flow} m³ an hour.`);
saqi("Thank you. Every morning, send me a photo of the well's water meter. Once a week, send a photo of the EC pen standing in a cup of well water.");
const p0 = photo(0);
worker("", { img: p0.file, alt: imgAlt(p0) });
saqi(p0.validation.confirmation_message, { meta: `${readerMeta(p0)} First reading of this meter, so Saqi asks before using it.` });
worker("YES");
saqi("Saved. Tomorrow's photo will show how much water was pumped today.");

// Day 1: first daily reply, then the EC pen
day(1);
const p1 = photo(1);
worker("", { img: p1.file, alt: imgAlt(p1) });
const d1 = dailyReply(1);
saqi(`${d1.text}\nI don't know your well's salinity yet, so this doesn't include extra water to flush salt. Please send a photo of the EC pen.`,
  { meta: `${readerMeta(p1)} Checked against the confirmed ${p0.reader.raw_digits.length}-digit meter and the pump's capacity.` });
worker("", { img: demo.ec_pen_photo.file, alt: `EC pen (synthetic image) standing in a cup of well water. Its display shows ${demo.ec_pen_photo.value_dsm.toFixed(2)} mS/cm.` });
const rEc = engine(1);
saqi(`Your well water is ${farm.ec_pen_value_dsm.toFixed(1)} dS/m, which is salty for palms. ` +
  `To keep salt below the roots, ${(rEc.leaching.lr * 100).toFixed(1)} % of the water you give has to drain through, so I've added that to the daily need. ` +
  `At this salinity, expect about ${rEc.expected_yield_percent.toFixed(0)} % of full yield over time.\n` +
  `Updated pump time for today: ${hoursMinutes(rEc.run_time_hours)}.`,
  { meta: demo.ec_pen_photo.note });

// Day 2: glare, retake, reply
day(2);
const g = demo.glare_photo;
worker("", { img: g.file, alt: "Photo of the same meter with strong sun glare across the counter; most digits are washed out." });
saqi("I can't read the meter in this photo: sun glare covers the numbers. Please shade the meter with your hand or body and send another photo.",
  { meta: `${readerMeta(g)} Validation: ${g.validation.reason_codes.join(", ")} → ask for a retake.` });
const p2 = photo(2);
worker("", { img: p2.file, alt: imgAlt(p2) });
saqi(dailyReply(2).text, { meta: readerMeta(p2) });

// Days 3-6, with the Hindi voice note on day 4
for (let d = 3; d <= 6; d++) {
  day(d);
  const p = photo(d);
  worker("", { img: p.file, alt: imgAlt(p) });
  const rep = dailyReply(d);
  saqi(rep.text, { meta: readerMeta(p) });
  if (d === 4) {
    worker("", { voice: true, lang: "hi", local: T.hi.voiceQuestion(), en: T.en.voiceQuestion() });
    const today = engine(d);
    const vals = {
      hours: Math.floor(Math.round(today.run_time_hours * 60) / 60),
      minutes: Math.round(today.run_time_hours * 60) % 60,
      pumped: m3(rep.pumped), need: m3(rep.r.gross_m3), pct: pct(rep.r.over_irrigation),
      over: rep.r.over_irrigation > 0,
    };
    saqi("", { lang: "hi", local: T.hi.voiceReply(vals), en: T.en.voiceReply(vals),
      meta: "Voice notes are planned; the replay shows them as text." });
  }
}

// Day 7: last reading and the owner's weekly summary
day(7);
const p7 = photo(7);
worker("", { img: p7.file, alt: imgAlt(p7) });
saqi(dailyReply(7).text, { meta: readerMeta(p7) });
let pumpedWeek = 0;
let needWeek = 0;
for (let d = 1; d <= 7; d++) {
  pumpedWeek += photo(d).validation.pumped_m3;
  needWeek += engine(d - 1, { pumped: null }).gross_m3;
}
const over = (pumpedWeek - needWeek) / needWeek;
const arDate = (d) => dateOf(d).toLocaleDateString("ar-u-nu-latn", { day: "numeric", month: "long", timeZone: "UTC" });
const daysWithReading = [1, 2, 3, 4, 5, 6, 7].filter((d) => photo(d).validation.passed).length;
const retakes = [demo.glare_photo, ...demo.photos].filter((p) => p.validation.needs_retake).length;
const sum = {
  start: shortDate(0), end: shortDate(6), pumped: int(pumpedWeek), need: int(needWeek),
  pct: pct(over), over: over > 0, extra: int(Math.abs(pumpedWeek - needWeek)),
  ec: farm.ec_pen_value_dsm.toFixed(1), days: daysWithReading, retakes,
};
const sumAr = { ...sum, start: arDate(0), end: arDate(6) };
saqi("", { to: "owner", lang: "ar", dir: "rtl", local: T.ar.weekly(sumAr), en: T.en.weekly(sum),
  meta: "Weekly summary sent to the owner. Totals: sum of the daily figures above." });

// --- player ---------------------------------------------------------------------------------
const box = document.getElementById("messages");
const pos = document.getElementById("pos");
const playBtn = document.getElementById("play");
let shown = 0;
let timer = null;
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function node(m) {
  if (m.day) return el("div", { class: "day", role: "separator" }, m.day);
  const bubble = el("div", { class: `msg ${m.from}` });
  bubble.append(el("span", { class: "who" }, m.from === "saqi" ? (m.to === "owner" ? "Saqi → owner" : "Saqi") : m.who));
  if (m.img) bubble.append(el("img", { src: `assets/demo/${m.img}`, alt: m.alt, loading: "lazy", width: 640, height: 480 }));
  if (m.voice) bubble.append(el("span", { class: "meta" }, "Voice note (Hindi), transcribed:"));
  if (m.local) {
    bubble.append(el("span", { lang: m.lang, dir: m.dir || "ltr", style: "display:block" }, m.local));
    bubble.append(el("span", { class: "tr", lang: "en" }, `English: ${m.en}`));
  }
  if (m.text) bubble.append(document.createTextNode(m.text));
  if (m.meta) bubble.append(el("span", { class: "meta" }, m.meta));
  return bubble;
}

function update() {
  pos.textContent = `${shown} / ${M.length}`;
  document.getElementById("prev").disabled = shown === 0;
  document.getElementById("next").disabled = shown === M.length;
  box.scrollTo({ top: box.scrollHeight, behavior: reduceMotion ? "auto" : "smooth" });
}

function next() {
  if (shown >= M.length) return stop();
  box.append(node(M[shown]));
  shown += 1;
  update();
}
function prev() {
  if (shown === 0) return;
  box.lastElementChild.remove();
  shown -= 1;
  update();
}
function stop() {
  clearInterval(timer);
  timer = null;
  playBtn.textContent = shown >= M.length ? "Play again" : "Play";
  playBtn.setAttribute("aria-pressed", "false");
}
function play() {
  if (timer) return stop();
  if (shown >= M.length) restart();
  playBtn.textContent = "Pause";
  playBtn.setAttribute("aria-pressed", "true");
  next();
  timer = setInterval(next, 1600);
}
function restart() {
  stop();
  box.innerHTML = "";
  shown = 0;
  update();
}

playBtn.addEventListener("click", play);
document.getElementById("next").addEventListener("click", () => { stop(); next(); });
document.getElementById("prev").addEventListener("click", () => { stop(); prev(); });
document.getElementById("restart").addEventListener("click", restart);
document.getElementById("all").addEventListener("click", () => { stop(); while (shown < M.length) next(); });
for (const target of [box, document.getElementById("controls")]) {
  target.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") { e.preventDefault(); stop(); next(); }
    if (e.key === "ArrowLeft") { e.preventDefault(); stop(); prev(); }
  });
}
// Start with the first few messages visible. ?show=all opens the whole week (used for review).
const showAll = new URLSearchParams(location.search).get("show") === "all";
for (let i = 0; i < (showAll ? M.length : 3); i++) next();
wireRepoLinks();
