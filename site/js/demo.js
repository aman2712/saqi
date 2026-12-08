// Demo chat replay. Readings and validation outcomes come from data/demo_readings.json (the
// real meter reader and validation rules). Every water figure is computed here, at render
// time, by the engine. No number in a reply is typed by hand.

import { el, icon, loadJson, reducedMotion, wireRepoLinks } from "./common.js";
import { computeWaterNeed, hoursMinutes, indexCrops } from "./engine.js";
import { T } from "./i18n.js";

const [demo, cropsJson, defaults] = await Promise.all([
  loadJson("data/demo_readings.json"), loadJson("data/crops.json"), loadJson("data/defaults.json"),
]);
const crops = indexCrops(cropsJson);
const farm = demo.farm;
document.getElementById("model").textContent = `${demo.reader.model}, effort ${demo.reader.effort}`;

// --- helpers --------------------------------------------------------------------------------
const DAY0 = new Date(`${demo.et0.days[0].date}T12:00:00Z`);
const dateOf = (d) => new Date(DAY0.getTime() + d * 86400000);
const longDate = (d) => dateOf(d).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
const shortDate = (d) => dateOf(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const arDate = (d) => dateOf(d).toLocaleDateString("ar-u-nu-latn", { day: "numeric", month: "long", timeZone: "UTC" });
const et0For = (d) => (demo.et0.days[d] ? demo.et0.days[d].et0_mm : null);
const m3 = (x) => x.toLocaleString("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const int = (x) => Math.round(x).toLocaleString("en-US");
const pct = (x) => Math.abs(Math.round(x * 100));
const web = (file) => `assets/demo/web/${file.replace(/\.png$/, ".webp")}`;

// EC is unknown until the pen photo, which arrives on day 1 after that morning's reply.
const ECW_FROM_DAY = 1;
function engine(day, { pumped = null, withEc = day >= ECW_FROM_DAY } = {}) {
  return computeWaterNeed({
    crop: crops[farm.crop], et0: et0For(day), irrigation: farm.irrigation,
    palms: farm.palms, spacing: farm.spacing, pumped, pumpFlow: farm.pump_flow,
    ecw: withEc ? farm.ec_pen_value_dsm : null,
  }, defaults);
}
const photo = (d) => demo.photos[d];
const readerSays = (p) => {
  const r = p.reader;
  const issues = r.issues.length ? `, flagged ${r.issues.join(", ")}` : "";
  return `The reader returned ${r.raw_digits ?? "no number"} with confidence ${r.confidence.toFixed(2)}${issues}.`;
};
const imgAlt = (p) => `Photo of the farm's bulk water meter (synthetic image). The counter shows ${p.true_reading}.`;

// Parts of Saqi, for the side panel.
const PART = {
  worker: { label: "Farm worker", icon: "camera" },
  reader: { label: "Vision reader + validation", icon: "scan-text" },
  engine: { label: "Water-need engine", icon: "droplets" },
  agent: { label: "Advisor agent (planned)", icon: "circle-dashed", planned: true },
};

// --- the script -------------------------------------------------------------------------------
const M = [];
const add = (m) => M.push(m);
const saqi = (text, part, title, note, extra = {}) => add({ from: "saqi", text, part, title, note, ...extra });
const worker = (text, title, note, extra = {}) => add({ from: "farm", who: "Farm worker", text, part: "worker", title, note, ...extra });
const day = (d) => add({ day: longDate(d) });

function dailyReply(d) {
  const p = photo(d);
  const pumped = p.validation.pumped_m3;
  const r = engine(d - 1, { pumped });
  const word = r.over_irrigation > 0 ? "more" : "less";
  let text = `Meter: ${int(p.reader.value)} m³.\nYesterday (${shortDate(d - 1)}) the pump delivered ${m3(pumped)} m³. ` +
    `The palms needed ${m3(r.gross_m3)} m³, so that's ${pct(r.over_irrigation)} % ${word} than needed.`;
  let today = null;
  if (et0For(d) !== null) {
    today = engine(d, { withEc: d > ECW_FROM_DAY });
    text += `\nToday, run the pump for ${hoursMinutes(today.run_time_hours)}.`;
  }
  const note = `${readerSays(p)} Validation accepted it: ${p.reader.raw_digits.length} digits like the confirmed meter, ` +
    `and a rise of ${m3(pumped)} m³ is within what a ${farm.pump_flow} m³/h pump can deliver in a day. ` +
    `The engine then compared it with yesterday's need (ET0 ${et0For(d - 1).toFixed(2)} mm)` +
    (today ? ` and worked out today's pump time (ET0 forecast ${et0For(d).toFixed(2)} mm).` : ".");
  return { text, r, pumped, note };
}

// Day 0: onboarding and the first reading
day(0);
saqi("Welcome to Saqi. I'll help you give your palms the water they need, and no more. A few quick questions first.",
  "agent", "Sign-up", "In the pilot an agent asks these questions on WhatsApp. Here they are scripted.");
saqi("What do you grow, and how many trees?", "agent", "Farm profile", "The answers become the engine's inputs.");
worker(`Date palms. ${farm.palms} trees.`, "Farm profile", "Number of palms: one of the engine's inputs.");
saqi("How far apart are the palms?", "agent", "Farm profile", "Spacing gives the planted area: palms × spacing².");
worker(`${farm.spacing} metres.`, "Farm profile", `${farm.palms} palms × ${farm.spacing} m × ${farm.spacing} m gives the planted area.`);
saqi("How do you water them: drip, bubbler or flooding the basins?", "agent", "Farm profile", "Irrigation type sets the efficiency and the salt-flushing formula.");
worker(farm.irrigation === "drip" ? "Drip." : farm.irrigation, "Farm profile", "Drip irrigation: efficiency and leaching formula from the defaults.");
saqi("How much does the pump deliver in an hour? It's usually written on the pump's plate.", "agent", "Farm profile", "Pump flow turns cubic metres into pump time, and caps how fast the meter can rise.");
worker(`${farm.pump_flow} m³ an hour.`, "Farm profile", "Pump flow: the last input.");
saqi("Thank you. Every morning, send me a photo of the well's water meter. Once a week, send a photo of the EC pen standing in a cup of well water.",
  "agent", "Setup done", "From here on, the farm only sends photos.");
const p0 = photo(0);
worker("", "First meter photo", "A synthetic photo of a farm bulk meter, sent on the first morning.", { img: p0.file, alt: imgAlt(p0) });
saqi(p0.validation.confirmation_message, "reader", "First reading: ask before trusting it",
  `${readerSays(p0)} It's the first reading of this meter, so there's nothing to check it against yet. The rules hold it back until someone on the farm confirms it.`);
worker("YES", "Confirmed", `The farm confirms. Saqi now knows this meter has ${p0.reader.raw_digits.length} digits and will reject readings with a different count.`);
saqi("Saved. Tomorrow's photo will show how much water was pumped today.", "agent", "Confirmed", "The confirmed reading becomes the starting point.");

// Day 1: first daily reply, then the EC pen
day(1);
const p1 = photo(1);
worker("", "Day 2 photo", "The next morning's photo.", { img: p1.file, alt: imgAlt(p1) });
const d1 = dailyReply(1);
saqi(`${d1.text}\nI don't know your well's salinity yet, so this doesn't include water to flush salt. Please send a photo of the EC pen.`,
  "engine", "Pumped against needed", d1.note);
worker("", "EC pen photo", "A synthetic photo of a pocket EC tester in well water.",
  { img: demo.ec_pen_photo.file, alt: `EC pen (synthetic image) in a cup of well water. Its display shows ${demo.ec_pen_photo.value_dsm.toFixed(2)} mS/cm.` });
const rEc = engine(1);
saqi(`Your well water is ${farm.ec_pen_value_dsm.toFixed(1)} dS/m, which is salty for palms. ` +
  `To keep salt below the roots, ${(rEc.leaching.lr * 100).toFixed(1)} % of the water you give has to drain through, so I've added that to the daily need. ` +
  `At this salinity, expect about ${rEc.expected_yield_percent.toFixed(0)} % of full yield over time.\nUpdated pump time for today: ${hoursMinutes(rEc.run_time_hours)}.`,
  "engine", "Salt flushing added",
  `${demo.ec_pen_photo.note} The engine adds the leaching requirement (FAO-29) and estimates yield at this salinity, then recomputes today's pump time.`);

// Day 2: glare, retake, reply
day(2);
const g = demo.glare_photo;
worker("", "A bad photo", "Strong sun glare across the counter.", { img: g.file, alt: "Photo of the same meter with strong sun glare across the counter; most digits are washed out." });
saqi("I can't read the meter in this photo: sun glare covers the numbers. Please shade the meter with your hand or body and send another photo.",
  "reader", "Refusing to guess",
  `${readerSays(g)} The reader marks digits it can't see with "?" instead of guessing, and the rules turn that into a retake request (${g.validation.reason_codes.join(", ")}).`);
const p2 = photo(2);
worker("", "Retake", "The same meter, shaded.", { img: p2.file, alt: imgAlt(p2) });
const d2 = dailyReply(2);
saqi(d2.text, "engine", "Pumped against needed", d2.note);

// Days 3-6, with the Hindi voice note on day 4
for (let d = 3; d <= 6; d++) {
  day(d);
  const p = photo(d);
  worker("", `Day ${d + 1} photo`, "The morning photo.", { img: p.file, alt: imgAlt(p) });
  const rep = dailyReply(d);
  saqi(rep.text, "engine", "Pumped against needed", rep.note);
  if (d === 4) {
    worker("", "Voice note in Hindi", "Voice notes are planned. The replay shows the transcript.",
      { voice: true, lang: "hi", local: T.hi.voiceQuestion(), en: T.en.voiceQuestion() });
    const today = engine(d);
    const mins = Math.round(today.run_time_hours * 60);
    const vals = { hours: Math.floor(mins / 60), minutes: mins % 60, pumped: m3(rep.pumped),
      need: m3(rep.r.gross_m3), pct: pct(rep.r.over_irrigation), over: rep.r.over_irrigation > 0 };
    saqi("", "agent", "Reply in Hindi",
      "The agent will write replies in the worker's language. The numbers come from the engine; the Hindi has been checked by a native speaker.",
      { lang: "hi", local: T.hi.voiceReply(vals), en: T.en.voiceReply(vals) });
  }
}

// Day 7: last reading and the owner's weekly summary
day(7);
const p7 = photo(7);
worker("", "Day 8 photo", "The last photo of the week.", { img: p7.file, alt: imgAlt(p7) });
const d7 = dailyReply(7);
saqi(d7.text, "engine", "Pumped against needed", d7.note);
let pumpedWeek = 0;
let needWeek = 0;
for (let d = 1; d <= 7; d++) {
  pumpedWeek += photo(d).validation.pumped_m3;
  needWeek += engine(d - 1).gross_m3;
}
const over = (pumpedWeek - needWeek) / needWeek;
const sum = {
  start: shortDate(0), end: shortDate(6), pumped: int(pumpedWeek), need: int(needWeek),
  pct: pct(over), over: over > 0, extra: int(Math.abs(pumpedWeek - needWeek)),
  ec: farm.ec_pen_value_dsm.toFixed(1),
  days: [1, 2, 3, 4, 5, 6, 7].filter((d) => photo(d).validation.passed).length,
  retakes: [demo.glare_photo, ...demo.photos].filter((p) => p.validation.needs_retake).length,
};
saqi("", "agent", "Weekly summary for the owner, in Arabic",
  "Totals are the sums of the daily figures above. The Arabic has been checked by a native speaker.",
  { to: "owner", lang: "ar", dir: "rtl", local: T.ar.weekly({ ...sum, start: arDate(0), end: arDate(6) }), en: T.en.weekly(sum) });

// --- player ---------------------------------------------------------------------------------
const box = document.getElementById("messages");
const pos = document.getElementById("pos");
const playBtn = document.getElementById("play");
const speedBtn = document.getElementById("speed");
const nowPart = document.getElementById("now-part");
const nowTitle = document.getElementById("now-title");
const nowText = document.getElementById("now-text");
let shown = 0;
let timer = null;
let fast = false;

function node(m) {
  if (m.day) return el("div", { class: "daymark", role: "separator" }, m.day);
  const b = el("div", { class: `msg ${m.from}` });
  b.append(el("span", { class: "from" }, m.from === "saqi" ? (m.to === "owner" ? "Saqi to the owner" : "Saqi") : m.who));
  if (m.img) b.append(el("img", { src: web(m.img), alt: m.alt, width: 480, height: 360, loading: "lazy", decoding: "async" }));
  if (m.voice) b.append(el("span", { class: "voice" }, icon("message-square-text"), "Voice note, transcribed"));
  if (m.local) {
    b.append(el("span", { lang: m.lang, dir: m.dir || "ltr", style: "display:block" }, m.local));
    b.append(el("span", { class: "tr", lang: "en", dir: "ltr" }, m.en));
  }
  if (m.text) b.append(document.createTextNode(m.text));
  return b;
}

function explain(m) {
  if (!m || m.day) return;
  const p = PART[m.part];
  nowPart.className = `part${p.planned ? " planned" : ""}`;
  nowPart.replaceChildren(icon(p.icon), p.label);
  nowTitle.textContent = m.title;
  nowText.textContent = m.note;
}

function update() {
  pos.textContent = `${shown} of ${M.length}`;
  document.getElementById("prev").disabled = shown === 0;
  document.getElementById("next").disabled = shown === M.length;
  box.querySelectorAll(".msg.current").forEach((n) => n.classList.remove("current"));
  const last = [...box.children].reverse().find((n) => n.classList.contains("msg"));
  if (last) last.classList.add("current");
  const lastMsg = M.slice(0, shown).reverse().find((m) => !m.day);
  explain(lastMsg);
  box.scrollTop = box.scrollHeight;
}

function next(animate = true) {
  if (shown >= M.length) { stop(); return; }
  const n = node(M[shown]);
  if (animate && !reducedMotion()) n.classList.add("arrive");
  box.append(n);
  shown += 1;
  update();
}
function prev() {
  if (shown === 0) return;
  box.lastElementChild.remove();
  shown -= 1;
  update();
}
function setPlayLabel(playing) {
  playBtn.setAttribute("aria-pressed", String(playing));
  playBtn.replaceChildren(icon(playing ? "pause" : "play"), el("span", {}, playing ? "Pause" : shown >= M.length ? "Replay" : "Play"));
}
function stop() { clearInterval(timer); timer = null; setPlayLabel(false); }
function interval() { return fast ? 750 : 1700; }
function play() {
  if (timer) { stop(); return; }
  if (shown >= M.length) restart();
  setPlayLabel(true);
  next();
  timer = setInterval(next, interval());
}
function restart() { stop(); box.innerHTML = ""; shown = 0; update(); }

playBtn.addEventListener("click", play);
document.getElementById("next").addEventListener("click", () => { stop(); next(); });
document.getElementById("prev").addEventListener("click", () => { stop(); prev(); });
document.getElementById("restart").addEventListener("click", restart);
speedBtn.addEventListener("click", () => {
  fast = !fast;
  speedBtn.textContent = fast ? "2×" : "1×";
  speedBtn.setAttribute("aria-label", `Playback speed: ${fast ? "fast" : "normal"}`);
  if (timer) { clearInterval(timer); timer = setInterval(next, interval()); }
});
for (const target of [box, document.getElementById("controls")]) {
  target.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") { e.preventDefault(); stop(); next(); }
    if (e.key === "ArrowLeft") { e.preventDefault(); stop(); prev(); }
  });
}

const showAll = new URLSearchParams(location.search).get("show") === "all";
for (let i = 0; i < (showAll ? M.length : 6); i++) next(false);
wireRepoLinks();
