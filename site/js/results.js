// Results page: rendered from data/results.json (built by scripts/build_site.py).
import { el, loadJson, siteConfig, wireRepoLinks } from "./common.js";

const [res, cfg] = await Promise.all([loadJson("data/results.json"), siteConfig()]);
const src = (path) => `${cfg.blob_base}${path}`;
const pct = (x, d = 1) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(d)} %`);
const num = (x, d = 2) => (x === null || x === undefined ? "–" : x.toFixed(d));

/** A table cell holding a number that links to its source file. */
function cell(text, sourcePath, title) {
  if (text === "–") return el("td", { class: "num" }, "–");
  return el("td", { class: "num" }, el("a", { href: src(sourcePath), title: title || `From ${sourcePath}` }, text));
}

function head(table, cols) {
  table.append(el("thead", {}, el("tr", {}, cols.map(([label, n]) => el("th", { scope: "col", class: n ? "num" : null }, label)))));
}

// --- meter reader ------------------------------------------------------------------------------
{
  const m = res.meter_reader;
  const t = document.getElementById("meter-table");
  head(t, [["Dataset"], ["Digit-count rule"], ["Images", 1], ["Exact match", 1],
    ["Accuracy of accepted numbers", 1], ["Coverage", 1], ["Confidently wrong", 1],
    ["…beyond ±1 last digit", 1], ["Retake recall", 1]]);
  const body = el("tbody");
  for (const r of m.rows) {
    if (r.not_run) {
      body.append(el("tr", {}, el("th", { scope: "row" }, r.label), el("td", {}, "–"),
        el("td", { colspan: 7 }, "Not run yet: the dataset needs a Dryad account to download.")));
      continue;
    }
    const t2 = `${m.source} → ${r.json_path}`;
    body.append(el("tr", {},
      el("th", { scope: "row" }, r.label),
      el("td", {}, r.digit_rule ? "with" : "without"),
      cell(String(r.n), m.source, t2),
      cell(pct(r.exact_match_accuracy), m.source, t2),
      cell(pct(r.accuracy_when_accepted), m.source, t2),
      cell(pct(r.coverage), m.source, t2),
      cell(`${r.confidently_wrong_n} (${pct(r.confidently_wrong_rate)})`, m.source, t2),
      cell(String(r.confidently_wrong_beyond_last_digit_n), m.source, t2),
      cell(r.retake_recall === undefined || r.retake_recall === null ? "–" : pct(r.retake_recall), m.source, t2),
    ));
  }
  t.append(body);
  const run = m.rows.find((r) => r.run)?.run;
  document.getElementById("meter-notes").append(
    `Model ${run.model}, effort ${run.effort}, prompt ${run.prompt_version}. On Toloka, most accepted errors are one ` +
    "litre off in the last digit: Saqi reports the lower digit of a wheel caught between two numbers, and the Toloka " +
    "labels often use the upper one. Estimated API cost of all evaluation runs: ",
    el("a", { href: src(m.source) }, `$${m.total_api_cost_usd.toFixed(2)}`), ".");
}

// --- salinity map ----------------------------------------------------------------------------------
{
  const s = res.salinity_map;
  // The motivation text is plain prose with `code` spans; render those as <code>, nothing else.
  const mot = document.getElementById("motivation");
  s.motivation.split(/`([^`]+)`/).forEach((part, i) => mot.append(i % 2 ? el("code", {}, part) : part));
  const t = document.getElementById("salinity-table");
  head(t, [["Wells"], ["Method"], ["RMSE (dS/m)", 1], ["MAE (dS/m)", 1], ["R²", 1], ["RMSE of log EC", 1], ["90 % interval coverage", 1]]);
  const body = el("tbody");
  const names = { ead_al_dhafra: "EAD baseline, Al Dhafra", ead_liwa_box: "EAD baseline, Liwa Crescent only", barbulescu2020: "Bărbulescu et al. 2020" };
  for (const [key, d] of Object.entries(s.datasets)) {
    if (d.not_run) {
      body.append(el("tr", {}, el("th", { scope: "row" }, `${names[key] || key} (${d.n_wells} wells)`),
        el("td", { colspan: 6 }, `Not run: ${d.not_run}.`)));
      continue;
    }
    const methods = [["gaussian_process", "Gaussian process"], ["nearest_well", "Nearest well"], ["overall_mean", "Overall mean"]];
    methods.forEach(([mk, label], i) => {
      const v = d[mk];
      const title = `${s.source} → datasets.${key}.${mk}`;
      body.append(el("tr", {},
        i === 0 ? el("th", { scope: "row", rowspan: 3 }, `${names[key] || key} (${d.n_wells} wells)`) : null,
        el("td", {}, label),
        cell(num(v.rmse_dSm), s.source, title), cell(num(v.mae_dSm), s.source, title),
        cell(num(v.r2), s.source, title), cell(num(v.rmse_log), s.source, title),
        cell(v.coverage90 === null ? "–" : pct(v.coverage90, 0), s.source, title)));
    });
  }
  t.append(body);
  const al = s.active_learning.ead_al_dhafra;
  const alImg = document.getElementById("al-plot");
  alImg.src = s.active_learning_plot;
  alImg.alt = `Line chart: map error (RMSE of log EC) on held-out wells falls from ${al.random[0].toFixed(2)} with ` +
    `${al.n_wells_axis[0]} wells to ${al.random.at(-1).toFixed(2)} with ${al.n_wells_axis.at(-1)} wells. The lines for ` +
    "random and uncertainty-based choice overlap within their error bands.";
  document.getElementById("wells-plot").src = s.wells_plot;
}

// --- satellite check ---------------------------------------------------------------------------------
{
  const e = res.et_validation;
  const box = document.getElementById("et-block");
  box.innerHTML = "";
  if (!e) {
    box.append(el("p", { class: "notice" }, "In progress."));
  } else {
    const o = e.openmeteo_et0_vs_wapor_ret;
    const sites = Object.entries(e.per_site).filter(([k]) => k !== "nile_delta_control");
    const kcs = sites.map(([, v]) => v.effective_kc_openmeteo);
    const ctrl = e.per_site.nile_delta_control;
    box.append(
      el("p", { class: "notice" }, "Satellite ET measures the water the crop used, not the water pumped. It can check Saqi's need estimate, not over-irrigation."),
      el("p", {}, `FAO WaPOR v3, ${e.meta.start_year}–${e.meta.end_year}, on 7 palm-dominated Liwa farm blocks, read in small windows from FAO's public files.`),
    );
    const t = el("table");
    head(t, [["Check"], ["Result", 1]]);
    t.append(el("tbody", {},
      el("tr", {}, el("th", { scope: "row" }, "Open-Meteo ET0 (the engine's weather input) vs WaPOR reference ET"),
        cell(`bias ${o.bias_mm_day >= 0 ? "+" : ""}${o.bias_mm_day.toFixed(2)} mm/day, r = ${o.pearson_r.toFixed(2)}, n = ${o.n}`, e.source)),
      el("tr", {}, el("th", { scope: "row" }, "Effective Kc on the Liwa palm farms (FAO-56: " + e.kc_mid_fao56 + ")"),
        cell(`${Math.min(...kcs).toFixed(2)}–${Math.max(...kcs).toFixed(2)}`, e.source)),
      el("tr", {}, el("th", { scope: "row" }, "Effective Kc on Nile Delta cropland (control)"),
        cell(ctrl.effective_kc_wapor_ret.toFixed(2), e.source))));
    box.append(el("div", { class: "table-wrap" }, t));
    box.append(el("p", {}, "The weather input holds up. WaPOR's actual ET for the Liwa palms is far too low to believe, while the control looks right, so WaPOR v3 doesn't resolve these small farms. No Liwa-calibrated crop factor was added; the engine keeps FAO-56."));
    const range = (o) => { const v = Object.values(o); return `${Math.min(...v).toFixed(2)} and ${Math.max(...v).toFixed(2)}`; };
    const alts = [
      `Line chart of monthly effective Kc: the Liwa farms stay between ${range(e.effective_kc_by_month_pooled_openmeteo)}, ` +
        `the Nile Delta control between ${range(e.effective_kc_by_month_control)}, and the FAO-56 date-palm value is a flat line at ${e.kc_mid_fao56}.`,
      `Scatter plot of Open-Meteo ET0 against WaPOR reference ET per farm and dekad (r = ${o.pearson_r.toFixed(2)}); the points lie close to the 1:1 line.`,
    ];
    const sizes = [[960, 540], [600, 600]];
    e.plots.forEach((p, i) => box.append(el("figure", {}, el("img", {
      src: p, alt: alts[i], loading: "lazy", width: sizes[i][0], height: sizes[i][1],
      style: i === 1 ? "max-width:600px" : null,
    }))));
    box.append(el("p", { class: "muted small" }, e.attribution));
  }
}

// --- limitations -----------------------------------------------------------------------------------
{
  const ul = document.getElementById("limits");
  for (const item of res.limitations) ul.append(el("li", {}, item.replace(/`/g, "")));
}

wireRepoLinks();
