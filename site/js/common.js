// Shared helpers: site config (repo links) and JSON loading.

let configPromise = null;

export function siteConfig() {
  if (!configPromise) {
    configPromise = fetch("data/site_config.json").then((r) => r.json());
  }
  return configPromise;
}

/** GitHub URL of a file in the repo, e.g. repoLink("docs/assumptions.md", "#formulas"). */
export async function repoLink(path, anchor = "") {
  const cfg = await siteConfig();
  return `${cfg.blob_base}${path}${anchor}`;
}

export async function loadJson(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`Could not load ${path} (${r.status})`);
  return r.json();
}

/** Fill every <a data-repo-path="..."> with its GitHub URL. */
export async function wireRepoLinks(root = document) {
  const cfg = await siteConfig();
  root.querySelectorAll("a[data-repo-path]").forEach((a) => {
    a.href = `${cfg.blob_base}${a.dataset.repoPath}${a.dataset.anchor || ""}`;
  });
  root.querySelectorAll("a[data-repo-root]").forEach((a) => {
    a.href = cfg.repo_url;
  });
}

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

export const fmt = {
  num: (x, d = 1) => (x === null || x === undefined ? "–" : x.toLocaleString("en-US", {
    minimumFractionDigits: d, maximumFractionDigits: d })),
  pct: (x, d = 1) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(d)} %`),
  int: (x) => (x === null || x === undefined ? "–" : Math.round(x).toLocaleString("en-US")),
};

wireRepoLinks().catch(() => {});
