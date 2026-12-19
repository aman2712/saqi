// Live chat with the real bot (saqi/bot/web.py). The server keeps nothing: it returns a signed
// `state` token, and this page stores it and sends it back with the next message.

import { el, fmt, odometer, reducedMotion, siteConfig } from "./common.js";

const KEY = "saqi-live-chat";
const TIMEOUT_MS = 90_000;
const SCAN_MS = 1500; // a repeated photo is answered from cache: let the scan finish one pass
const MAX_SIDE = 2000; // px; keeps uploads far below the server's limit
const SAMPLES = {
  meter: { file: "assets/demo/sample_meter.jpg", alt: "Sample photo of a brass water meter showing 00027 cubic metres" },
  ec: { file: "assets/demo/ec_pen.png", alt: "Sample EC pen photo (synthetic image)" },
};

const $ = (id) => document.getElementById(id);
const [messages, chips, form, input, send, attach, file, status, clear] =
  ["messages", "chips", "composer", "text", "send", "attach", "file", "status", "clear"].map($);

const fresh = () => ({ state: "", stage: null, expects: null, choices: [], log: [], reading: null, advice: null });
let chat = fresh();
let api = "";
let busy = false;

// --- storage (the chat still works if the browser blocks it) -----------------------------------
function load() {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY));
    if (saved && Array.isArray(saved.log)) chat = { ...fresh(), ...saved };
  } catch { /* start empty */ }
}
function save() {
  try { localStorage.setItem(KEY, JSON.stringify({ ...chat, log: chat.log.slice(-60) })); } catch { /* ignore */ }
}

// --- rendering -----------------------------------------------------------------------------------
/** Keep Arabic words from reordering the numbers around them in a left-to-right message. */
const isolateArabic = (text) =>
  text.replace(/[\u0600-\u06ff]+(?: [\u0600-\u06ff]+)*/g, "\u2068$&\u2069");

/** One paragraph per line, *bold* as <strong>. The emoji that opens a line is left out: it marks
 *  the line in WhatsApp, where there is no other styling. */
function rich(text) {
  return text.split("\n").filter((line) => line.trim()).map((line) => el("p", {},
    ...line.replace(/^([\u200e\u200f]*)\p{Extended_Pictographic}\ufe0f?\s*/u, "$1")
      .split(/(\*[^*\n]+\*)/).map((part) =>
        (/^\*[^*\n]+\*$/.test(part) ? el("strong", { text: part.slice(1, -1) }) : part))));
}

function bubble({ from, text, lang, img, alt }) {
  const mine = from === "me";
  $("empty").hidden = true;
  const node = el("div", { class: `msg${mine ? " mine" : ""}${img && !text ? " photo" : ""}`, dir: mine ? "auto" : lang === "ar" ? "rtl" : "ltr", lang: mine ? null : lang },
    el("span", { class: "sr", lang: "en", text: mine ? "You: " : "Saqi: " }),
    img ? el("img", { src: img, alt: alt || "Your photo" }) : null,
    ...rich(lang === "ar" ? text || "" : isolateArabic(text || "")));
  messages.append(node);
  messages.scrollTop = messages.scrollHeight;
  node.querySelector("img")?.addEventListener("load", () => { messages.scrollTop = messages.scrollHeight; });
  return node;
}

function emptyChat() {
  messages.replaceChildren($("empty"));
  $("empty").hidden = false;
}

function add(message, stored = message) {
  const node = bubble(message);
  chat.log.push(stored);
  return node;
}

function say(text) { status.textContent = text; }

function quickReplies() {
  if (!chat.state) return [["Start the chat", () => post("hello")]];
  const text = (t) => [t, () => post(t)];
  const sample = (kind, label) => [label, () => postSample(kind)];
  if (chat.choices.length) return chat.choices.map(text);
  if (chat.expects === "ec_photo") return [sample("ec", "Send a sample EC photo")];
  if (chat.expects === "yes") return [text("YES")];
  switch (chat.stage) {
    case "lang": return ["English", "العربية", "हिन्दी"].map(text);
    case "farm": return ["DEMO", "SETUP"].map(text);
    case "meter_first": return [sample("meter", "Send a sample meter photo")];
    case "ready": return ["SIMULATE 41", "EC 7.2", "STATUS"].map(text);
    default: return [];
  }
}

function refresh() {
  const off = busy || !api;
  chips.replaceChildren(...quickReplies().map(([label, run]) => {
    const b = el("button", { type: "button", text: label, dir: "auto", disabled: off });
    b.addEventListener("click", run);
    return b;
  }));
  for (const node of [send, attach]) node.disabled = off;
  input.disabled = !api;
  clear.disabled = busy || !chat.log.length;
  if (chat.log.length) messages.scrollTop = messages.scrollHeight; // the buttons changed the height
}

// --- the instruments: they show only what the bot returned -----------------------------------------
const setOdo = {};
function wheels(digits) {
  const whole = digits.replace(".", "");
  const decimals = digits.includes(".") ? digits.length - digits.indexOf(".") - 1 : 0;
  const shown = whole.padStart(7, "0");
  if (setOdo.key !== `${shown.length}/${decimals}`) {
    setOdo.key = `${shown.length}/${decimals}`;
    setOdo.run = odometer($("odo"), shown.length);
    [...$("odo").children].slice(shown.length - decimals).forEach((w) => decimals && w.classList.add("red"));
    $("odo").getBoundingClientRect(); // lay the wheels out at 0 first, so they roll
  }
  setOdo.run(shown);
}

function duration(hours) {
  const t = Math.round(hours * 60), h = Math.floor(t / 60), m = t % 60;
  return h && m ? `${h} h ${m} min` : h ? `${h} h` : `${m} min`;
}

/** How many of the five steps are finished. */
function progress() {
  if (!chat.state) return 0;
  if (chat.advice) return 5;
  if (chat.stage === "lang") return 0;
  return { meter_first: 2, confirm: 3, ready: 4 }[chat.stage] ?? 1;
}

const UNITS = { m3: ["m³", "cubic metres"], l: ["L", "litres"], us_gal: ["gal", "US gallons"] };

function instruments() {
  const { reading, advice } = chat;
  const done = progress();
  [...$("steps").children].forEach((li, i) => {
    li.classList.toggle("done", i < done);
    if (i === done) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
  });
  $("well").style.setProperty("--done", done);
  $("well").classList.toggle("answered", Boolean(advice));

  wheels(reading ? reading.digits : "0000000");
  const [unit, unitName] = UNITS[reading?.unit] || UNITS.m3;
  $("odo-unit").textContent = unit;
  $("odo").setAttribute("aria-label", reading ? `${reading.digits} ${unitName}` : "No reading yet");
  $("reading-note").textContent = !reading ? "The wheels turn when Saqi reads your photo."
    : chat.advice?.simulated ? "After the simulated day of pumping."
      : chat.stage === "confirm" ? "Read from your photo. Is it right?" : "Saved as your last reading.";

  const pumped = advice?.pumped_m3 ?? null;
  const top = advice ? Math.max(advice.need_m3, pumped ?? 0) : 0;
  const level = (v) => (top ? `${(v / top) * 84}%` : "0");
  $("need-fill").style.height = level(advice?.need_m3 ?? 0);
  $("pumped-fill").style.height = level(pumped ?? 0);
  $("need").textContent = advice ? `${fmt.num(advice.need_m3)} m³` : "–";
  $("pumped").textContent = pumped === null ? "–" : `${fmt.num(pumped)} m³`;
  $("run-time").textContent = advice?.run_time_hours ? duration(advice.run_time_hours) : "–";
  $("advice-note").textContent = !advice ? "Saqi's answer appears here."
    : `The crop needs ${fmt.num(advice.need_m3)} m³ today.${pumped === null ? "" : ` The pump gave ${fmt.num(pumped)} m³.`}`;
}

// --- talking to the server ----------------------------------------------------------------------
const ERRORS = {
  413: "That message or photo is too large. Please try a smaller one.",
  415: "That file isn't a photo I can read. Please send a JPG or PNG.",
  429: "That's a lot of messages. Please wait a minute and try again.",
};

/** Send a message. Returns true if the bot answered. */
async function request(text, photo) {
  busy = true;
  refresh();
  say("");
  const thinking = el("div", { class: "thinking" }, el("i", { "aria-hidden": "true" }),
    photo ? "Reading the photo" : "Working it out");
  const body = new FormData();
  body.set("text", text);
  body.set("state", chat.state);
  if (photo) body.set("photo", photo, "photo.jpg");
  let answered = false;
  const photoBubble = photo ? messages.lastElementChild : null;
  messages.append(thinking);
  messages.scrollTop = messages.scrollHeight;
  photoBubble?.classList.add("scanning");
  const scanned = new Promise((r) => setTimeout(r, photo && !reducedMotion() ? SCAN_MS : 0));
  try {
    const resp = await fetch(`${api}/chat`, { method: "POST", body, signal: AbortSignal.timeout(TIMEOUT_MS) });
    await scanned;
    thinking.remove();
    if (resp.status === 409) { // saved by an older server, or expired
      chat = fresh();
      emptyChat();
      say("Your saved chat has expired. Please start again.");
    } else if (!resp.ok) {
      say(ERRORS[resp.status] || "The bot had a problem. Please try again.");
    } else {
      const data = await resp.json();
      Object.assign(chat, { state: data.state || "", stage: data.stage, expects: data.expects,
        choices: data.replies.flatMap((r) => r.choices) });
      // keep the last reading and advice until a new one, or until the farm is cleared
      const ready = data.stage === "ready";
      chat.reading = data.reading || (ready || data.stage === "confirm" ? chat.reading : null);
      const before = ready ? chat.advice : null;
      chat.advice = data.advice || before;
      if (data.advice && before && data.advice.pumped_m3 === null) { // a salinity reply: same pumped water
        chat.advice = { ...data.advice, pumped_m3: before.pumped_m3, simulated: before.simulated };
      }
      for (const r of data.replies) {
        add({ from: "saqi", text: r.text, lang: data.lang,
          ...(r.sample ? { img: SAMPLES.meter.file, alt: SAMPLES.meter.alt } : {}) });
      }
      say("");
      answered = true;
    }
  } catch {
    say("Couldn't reach the bot. Check your connection and try again.");
  }
  photoBubble?.classList.remove("scanning");
  thinking.remove();
  busy = false;
  save();
  refresh();
  instruments();
  return answered;
}

async function post(text) {
  if (busy || !api) return false;
  add({ from: "me", text });
  return request(text, null);
}

async function postPhoto(blob, stored) {
  if (busy || !api) return;
  let jpeg;
  try {
    jpeg = await shrink(blob);
  } catch {
    say("This browser can't open that photo. Please send a JPG or PNG.");
    return;
  }
  add({ from: "me", img: URL.createObjectURL(jpeg), alt: stored.alt }, stored);
  await request("", jpeg);
}

async function postSample(kind) {
  const s = SAMPLES[kind];
  try {
    const resp = await fetch(s.file);
    if (!resp.ok) throw new Error(String(resp.status));
    await postPhoto(await resp.blob(), { from: "me", img: s.file, alt: s.alt });
  } catch {
    say("Couldn't load the sample photo. Please try again.");
  }
}

/** Re-encode as a smaller JPEG. This also drops the photo's metadata (GPS) before upload. */
async function shrink(blob) {
  const bitmap = await createImageBitmap(blob, { imageOrientation: "from-image" });
  const k = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = el("canvas", { width: Math.round(bitmap.width * k), height: Math.round(bitmap.height * k) });
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return new Promise((resolve, reject) => {
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("encode"))), "image/jpeg", 0.88);
  });
}

// --- events ---------------------------------------------------------------------------------------
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || busy || !api) return;
  input.value = "";
  if (!(await post(text)) && !input.value) input.value = text; // keep it for another try
  input.focus();
});
attach.addEventListener("click", () => file.click());
file.addEventListener("change", () => {
  const photo = file.files[0];
  file.value = "";
  if (photo) postPhoto(photo, { from: "me", text: "[photo]" });
});
clear.addEventListener("click", () => {
  chat = fresh();
  try { localStorage.removeItem(KEY); } catch { /* ignore */ }
  emptyChat();
  say("Chat cleared from this browser.");
  refresh();
  instruments();
});

// --- start ----------------------------------------------------------------------------------------
load();
chat.log.forEach((m) => bubble(m));
wheels("0000000");
refresh();
requestAnimationFrame(() => setTimeout(instruments, 250));
const presence = $("presence");
try {
  const url = (await siteConfig()).chat_api;
  if (!url) throw new Error("not configured");
  const resp = await fetch(`${url}/health`, { signal: AbortSignal.timeout(20_000) });
  if (!resp.ok) throw new Error(String(resp.status));
  api = url;
  presence.textContent = "Live now";
  $("head").classList.add("on");
} catch {
  presence.textContent = "Offline";
  status.replaceChildren("The live bot is offline right now. ", el("a", { href: "demo.html", text: "Watch a farm's week instead" }), ".");
}
refresh();
