// Shared helpers: site config (repo links), JSON loading, small DOM builders, count-up.

let configPromise = null;

export function siteConfig() {
  if (!configPromise) configPromise = fetch("data/site_config.json").then((r) => r.json());
  return configPromise;
}

export async function repoLink(path, anchor = "") {
  const cfg = await siteConfig();
  return `${cfg.blob_base}${path}${anchor}`;
}

export async function loadJson(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`Could not load ${path} (${r.status})`);
  return r.json();
}

/** Point every <a data-repo-path> / <a data-repo-root> at the configured GitHub repo. */
export async function wireRepoLinks(root = document) {
  const cfg = await siteConfig();
  root.querySelectorAll("a[data-repo-path]").forEach((a) => {
    a.href = `${cfg.blob_base}${a.dataset.repoPath}${a.dataset.anchor || ""}`;
  });
  root.querySelectorAll("a[data-repo-root]").forEach((a) => { a.href = cfg.repo_url; });
}

const SVG_NS = "http://www.w3.org/2000/svg";

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  setAttrs(node, attrs);
  append(node, children);
  return node;
}

export function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  setAttrs(node, attrs);
  append(node, children);
  return node;
}

function setAttrs(node, attrs) {
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.setAttribute("class", v);
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
}

function append(node, children) {
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}

/** A Lucide icon from the sprite. */
export function icon(name) {
  const s = svg("svg", { class: "icon", "aria-hidden": "true" });
  s.append(svg("use", { href: `assets/icons.svg#i-${name}` }));
  return s;
}

export const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Animate a number into `node` once (ease-out, 700 ms). `format` turns a number into text.
 * Screen readers and reduced-motion users get the final value straight away.
 */
export function countUp(node, to, format, from = 0) {
  if (reducedMotion() || !Number.isFinite(to)) { node.textContent = format(to); return; }
  const start = performance.now();
  const dur = 700;
  const step = (t) => {
    const k = Math.min(1, (t - start) / dur);
    const e = 1 - (1 - k) ** 3;
    node.textContent = format(from + (to - from) * e);
    if (k < 1) requestAnimationFrame(step);
    else node.textContent = format(to);
  };
  requestAnimationFrame(step);
}

/**
 * Glue numbers to their units with non-breaking spaces ("73.1 m³", "4 h 52 min"), so a line
 * never ends between them. Walks the text nodes under `root`.
 */
export function keepUnits(root) {
  const re = /(\d) (?=(m³|m²|mm\/day|mm|dS\/m|%|L|h|min|wells)(?![\w]))/g;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (re.test(n.nodeValue)) n.nodeValue = n.nodeValue.replace(re, "$1\u00a0");
    re.lastIndex = 0;
    if (/FAO-\d/.test(n.nodeValue)) n.nodeValue = n.nodeValue.replace(/FAO-(\d)/g, "FAO\u2011$1");
  }
}

/** Meter wheels that roll into place. Returns a function that sets the digits ("?" = unread). */
export function odometer(box, length) {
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

export const fmt = {
  num: (x, d = 1) => (x === null || x === undefined ? "–" : x.toLocaleString("en-US", {
    minimumFractionDigits: d, maximumFractionDigits: d })),
  pct: (x, d = 1) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(d)} %`),
  int: (x) => (x === null || x === undefined ? "–" : Math.round(x).toLocaleString("en-US")),
};

wireRepoLinks().catch(() => {});
