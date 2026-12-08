// Results page: a short research note rendered from data/results.json (scripts/build_site.py)
// and a live engine-parity check. Charts are plain SVG with direct labels.
import { el, icon, keepUnits, loadJson, siteConfig, svg, wireRepoLinks } from "./common.js";
import { EngineError, computeWaterNeed, indexCrops } from "./engine.js";

const [res, cropsJson, defaults, vec, cfg] = await Promise.all([
  loadJson("data/results.json"), loadJson("data/crops.json"), loadJson("data/defaults.json"),
  loadJson("test-vectors.json"), siteConfig(),
]);
const crops = indexCrops(cropsJson);
const blob = (p) => `${cfg.blob_base}${p}`;
const C = { palm: "#1E5B3A", water: "#17659F", salt: "#86560A", ink: "#1C2620", ink2: "#4B524A", line: "#D9CFB8", rule: "#8C7F62", tint: "#E2EBDF" };
const pct1 = (x) => `${(x * 100).toFixed(1)}\u00a0%`;
// Charts are drawn at their real width, so text stays about 13px on phones and desktops.
const findingsBox = document.getElementById("findings");
const chartW = () => {
  const w = findingsBox.clientWidth;
  return Math.round(Math.min(560, Math.max(300, window.innerWidth <= 860 ? w : w * 0.55 - 24)));
};

function finding({ id, headline, unit, cls, title, text, chart, source, sourceLabel }) {
  return el("article", { class: `finding${chart ? "" : " solo"}`, id, "aria-labelledby": `${id}-t` },
    el("div", {},
      el("span", { class: `headline ${cls || ""}` }, headline, unit ? el("span", { class: "unit" }, ` ${unit}`) : null),
      el("h2", { id: `${id}-t` }, title),
      ...[].concat(text).map((t) => el("p", {}, ...[].concat(t))),
      source ? el("a", { class: "src", href: source }, icon("external-link"), `Source: ${sourceLabel}`) : null),
    chart ? el("figure", { class: "plot" }, chart.svg, el("figcaption", {}, chart.caption)) : null);
}

/** Horizontal bars with labels on the left and values at the bar end. */
function barChart(rows, { max, refLine, unitFmt, label }) {
  const W = chartW(), rowH = 38, top = refLine ? 30 : 8, left = W < 420 ? 150 : 200, right = 70;
  const H = top + rows.length * rowH + 8;
  const x = (v) => left + ((W - left - right) * v) / max;
  const s = svg("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": label });
  rows.forEach((r, i) => {
    const y = top + i * rowH;
    s.append(svg("text", { x: left - 10, y: y + 20, "text-anchor": "end", class: r.muted ? "muted-t" : null }, r.label));
    s.append(svg("rect", { x: left, y: y + 6, width: Math.max(2, x(r.value) - left), height: 20, fill: r.color, rx: 2 }));
    s.append(svg("text", { x: x(r.value) + 6, y: y + 20, "font-weight": "600" }, unitFmt(r.value)));
  });
  s.append(svg("line", { x1: left, x2: left, y1: top - 2, y2: H - 4, class: "axis" }));
  if (refLine) {
    s.append(svg("line", { x1: x(refLine.value), x2: x(refLine.value), y1: top - 6, y2: H - 4, stroke: refLine.color, "stroke-width": 2, "stroke-dasharray": "5 4" }));
    s.append(svg("text", { x: x(refLine.value) + 6, y: top - 12, fill: refLine.color }, refLine.label));
  }
  return s;
}

/** Line chart with direct labels at the line ends. */
function lineChart(series, { xs, yMin, yMax, xLabel, yLabel, label, xTicks }) {
  const W = chartW(), H = 290, l = 46, r = W < 420 ? 118 : 150, t = 34, b = 40;
  const X = (v) => l + ((W - l - r) * (v - xs[0])) / (xs[xs.length - 1] - xs[0]);
  const Y = (v) => t + ((H - t - b) * (yMax - v)) / (yMax - yMin);
  const s = svg("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": label });
  // round tick values: the first "nice" step that gives 3 to 6 intervals
  const span = yMax - yMin;
  const step = [0.05, 0.1, 0.2, 0.25, 0.5, 1].find((st) => span / st <= 6 && Math.abs(span / st - Math.round(span / st)) < 1e-9) || span / 4;
  const dec = step < 0.1 ? 2 : step < 1 ? (step === 0.25 ? 2 : 1) : 0;
  for (let v = yMin; v <= yMax + 1e-9; v += step) {
    s.append(svg("line", { x1: l, x2: W - r, y1: Y(v), y2: Y(v), class: "grid" }));
    s.append(svg("text", { x: l - 8, y: Y(v) + 4, "text-anchor": "end", class: "muted-t" }, v.toFixed(dec)));
  }
  for (const xt of xTicks) s.append(svg("text", { x: X(xt), y: H - b + 18, "text-anchor": "middle", class: "muted-t" }, String(xt)));
  s.append(svg("text", { x: (l + W - r) / 2, y: H - 4, "text-anchor": "middle", class: "muted-t" }, xLabel));
  s.append(svg("text", { x: l, y: 14, class: "muted-t" }, yLabel));
  const ends = [];
  for (const sr of series) {
    const pts = sr.values.map((v, i) => [X(xs[i]), Y(v)]).filter(([, y]) => Number.isFinite(y));
    s.append(svg("polyline", { points: pts.map((p) => p.join(",")).join(" "), fill: "none", stroke: sr.color,
      "stroke-width": sr.width || 2.5, "stroke-dasharray": sr.dash || null, "stroke-linejoin": "round" }));
    ends.push({ y: pts[pts.length - 1][1], sr });
  }
  // keep end labels from colliding
  ends.sort((a, b2) => a.y - b2.y);
  for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 16) ends[i].y = ends[i - 1].y + 16;
  for (const e of ends) s.append(svg("text", { x: W - r + 8, y: e.y + 4, fill: e.sr.color, "font-weight": "600" }, e.sr.label));
  return s;
}

const findings = document.getElementById("findings");
const rows = res.meter_reader.rows;
const row = (key, tag) => rows.find((r) => r.dataset_key === key && (tag ? r.tag === tag : !r.tag));
const meterSrc = blob(res.meter_reader.source);

// 1. Farm meters: digit-count rule
{
  const bulk = row("synthetic", "farm_bulk"), bulkR = row("synthetic_digit_rule", "farm_bulk");
  const all = row("synthetic"), allR = row("synthetic_digit_rule"), tol = row("toloka");
  const max = Math.max(all.confidently_wrong_n, bulk.confidently_wrong_n, tol.confidently_wrong_n);
  findings.append(finding({
    id: "meter", headline: String(bulkR.confidently_wrong_n), unit: `of ${bulkR.n}`,
    title: "Farm-meter photos accepted with a wrong number",
    text: [
      `On ${bulk.n} synthetic photos of farm bulk meters (dust, harsh sun, sand on the glass), the reader accepted ${bulk.confidently_wrong_n} wrong readings: it added a digit, making the number about ten times too large.`,
      `Saqi now confirms each farm's first reading and then rejects any reading with a different number of digits. Scored again with that rule, wrong accepted readings fall to ${bulkR.confidently_wrong_n}, at the cost of asking for more retakes (coverage ${pct1(bulk.coverage)} → ${pct1(bulkR.coverage)}).`,
    ],
    chart: {
      svg: barChart([
        { label: `All synthetic (${all.n}), before`, value: all.confidently_wrong_n, color: C.ink2, muted: true },
        { label: `All synthetic, with rule`, value: allR.confidently_wrong_n, color: C.palm },
        { label: `Farm bulk (${bulk.n}), before`, value: bulk.confidently_wrong_n, color: C.ink2, muted: true },
        { label: `Farm bulk, with rule`, value: bulkR.confidently_wrong_n, color: C.palm },
        { label: `Real household (${tol.n})`, value: tol.confidently_wrong_n, color: C.ink2, muted: true },
      ], { max, unitFmt: (v) => String(v), label: "Bar chart of wrong readings accepted, before and with the digit-count rule." }),
      caption: "Wrong readings Saqi accepted. Green: with the digit-count rule. The real household photos have no confirmed digit count, so the rule wasn't applied there.",
    },
    source: meterSrc, sourceLabel: "meter_reader_results.json",
  }));
}

// 2. Real photos (Toloka)
{
  const t = row("toloka");
  const exact = Math.round(t.exact_match_accuracy * t.n);
  const accepted = Math.round(t.coverage * t.n);
  const wrong = t.confidently_wrong_n;
  const big = t.confidently_wrong_beyond_last_digit_n;
  const max = Math.max(exact, t.n - accepted);
  findings.append(finding({
    id: "real", headline: (t.accuracy_when_accepted * 100).toFixed(1), unit: "%",
    title: "Of accepted readings were exact, on real phone photos",
    text: [
      `${t.n} real photos of household meters, often dark, dirty or scratched. Saqi accepted ${accepted} and asked for a new photo on the other ${t.n - accepted}.`,
      `Of the ${wrong} accepted readings that didn't match the label, ${wrong - big} were off by one in the last red digit (a single litre). That's a labelling convention: Saqi reports the lower digit of a wheel caught between two numbers. ${big} were real misreads.`,
    ],
    chart: {
      svg: barChart([
        { label: "Accepted, exact", value: exact, color: C.palm },
        { label: "Accepted, 1 litre off", value: wrong - big, color: C.ink2, muted: true },
        { label: "Accepted, misread", value: big, color: C.ink },
        { label: "Asked for a new photo", value: t.n - accepted, color: C.rule, muted: true },
      ], { max, unitFmt: (v) => String(v), label: `Bar chart of outcomes on ${t.n} real household-meter photos.` }),
      caption: `Outcomes on ${t.n} photos from the Toloka water-meter dataset (photos not shown here).`,
    },
    source: meterSrc, sourceLabel: "meter_reader_results.json",
  }));
}

// 3. Salinity map: public data can't predict one farm
{
  const s = res.salinity_map;
  const dh = s.datasets.ead_al_dhafra;
  const liwa = s.datasets.ead_liwa_box;
  const thr = crops.date_palm.salt_tolerance.threshold_ece;
  const max = Math.ceil(Math.max(dh.nearest_well.rmse_dSm, liwa.nearest_well.rmse_dSm) + 2);
  findings.append(finding({
    id: "salinity", headline: dh.gaussian_process.rmse_dSm.toFixed(1), unit: "dS/m", cls: "salt",
    title: "Typical error predicting one well from public well data",
    text: [
      "Public well data can't predict one farm's salinity, which is why Saqi measures on every farm.",
      `A Gaussian-process map built from ${dh.n_wells} Al Dhafra survey wells (2017–18) misses a held-out well by ${dh.gaussian_process.rmse_dSm.toFixed(1)} dS/m on average. Date palms start losing yield at ${thr} dS/m, so the error is ${(dh.gaussian_process.rmse_dSm / thr).toFixed(1)} times the level that matters. Inside the Liwa Crescent alone (${liwa.n_wells} wells) the map does no better than a single average.`,
    ],
    chart: {
      svg: barChart([
        { label: "Saqi's map (Gaussian process)", value: dh.gaussian_process.rmse_dSm, color: C.salt },
        { label: "Nearest well", value: dh.nearest_well.rmse_dSm, color: C.ink2, muted: true },
        { label: "Regional average", value: dh.overall_mean.rmse_dSm, color: C.ink2, muted: true },
      ], { max, unitFmt: (v) => `${v.toFixed(1)} dS/m`,
        refLine: { value: thr, color: C.salt, label: `date palms lose yield above ${thr}` },
        label: "Bar chart of prediction error in dS/m for three methods, all far above the date-palm threshold." }),
      caption: `Leave-one-out error (RMSE) on ${dh.n_wells} Al Dhafra wells. Survey data: EAD baseline 2017–18, aggregate metrics only.`,
    },
    source: blob(s.source), sourceLabel: "salinity_map_results.json",
  }));
}

// 4. Density helps
{
  const al = res.salinity_map.active_learning.ead_al_dhafra;
  const all = [...al.uncertainty, ...al.random];
  findings.append(finding({
    id: "density", headline: `${al.random[0].toFixed(2)} → ${al.random.at(-1).toFixed(2)}`, cls: "salt",
    title: "The map gets better as wells are added",
    text: [
      `With ${al.n_wells_axis[0]} wells the map's error (RMSE of log EC) is ${al.random[0].toFixed(2)}; with ${al.n_wells_axis.at(-1)} it is ${al.random.at(-1).toFixed(2)}. That trend is the case for many cheap farm-level readings.`,
      "Choosing the next well where the map is least certain did no better than choosing at random: the difference is within the noise.",
    ],
    chart: {
      svg: lineChart([
        { label: "random choice", values: al.random, color: C.ink2, width: 2 },
        { label: "least certain first", values: al.uncertainty, color: C.salt },
      ], { xs: al.n_wells_axis, yMin: Math.floor(Math.min(...all) * 10) / 10, yMax: Math.ceil(Math.max(...all) * 10) / 10,
        xLabel: "wells with an EC reading", yLabel: "RMSE of log EC", xTicks: [5, 15, 25, 35, 45],
        label: "Line chart: map error falls as wells are added, for both ways of choosing wells, which overlap." }),
      caption: `Mean over 10 random seeds, ${al.n_wells_axis.length} steps; error measured on 15 held-out wells.`,
    },
    source: blob(res.salinity_map.source), sourceLabel: "salinity_map_results.json",
  }));
}

// 5. Satellite check
const et = res.et_validation;
if (et) {
  const o = et.openmeteo_et0_vs_wapor_ret;
  const months = Array.from({ length: 12 }, (_, i) => i + 1);
  const liwa = months.map((m) => et.effective_kc_by_month_pooled_openmeteo[m] ?? et.effective_kc_by_month_pooled_openmeteo[String(m)]);
  const ctrl = months.map((m) => et.effective_kc_by_month_control[m] ?? et.effective_kc_by_month_control[String(m)]);
  findings.append(finding({
    id: "satellite", headline: `r = ${o.pearson_r.toFixed(2)}`,
    title: "Saqi's weather input matches FAO's satellite reference",
    text: [
      `Open-Meteo ET0, which the engine uses, against FAO WaPOR reference ET on the 7 Liwa farm blocks, ${et.meta.start_year}–${et.meta.end_year}: bias ${o.bias_mm_day >= 0 ? "+" : ""}${o.bias_mm_day.toFixed(2)} mm/day over ${o.n} ten-day periods.`,
      `WaPOR's actual-ET layer, though, puts Liwa's irrigated palms at an effective Kc of about ${(liwa.reduce((a, b) => a + b, 0) / 12).toFixed(2)}, far below the ${et.kc_mid_fao56} FAO-56 uses, while the same code on Nile Delta farmland gives believable values. The satellite doesn't resolve these small farms, so the engine keeps FAO-56.`,
    ],
    chart: {
      svg: lineChart([
        { label: `FAO-56 (${et.kc_mid_fao56})`, values: months.map(() => et.kc_mid_fao56), color: C.ink, dash: "6 5", width: 2 },
        { label: "Nile Delta control", values: ctrl, color: C.ink2, width: 2 },
        { label: "Liwa palm farms", values: liwa, color: C.water },
      ], { xs: months, yMin: 0, yMax: 1, xLabel: "month", yLabel: "effective Kc", xTicks: [1, 3, 5, 7, 9, 11],
        label: `Line chart of monthly effective Kc: Liwa farms between ${Math.min(...liwa).toFixed(2)} and ${Math.max(...liwa).toFixed(2)}, ` +
          `Nile Delta control between ${Math.min(...ctrl).toFixed(2)} and ${Math.max(...ctrl).toFixed(2)}, FAO-56 flat at ${et.kc_mid_fao56}.` }),
      caption: `Monthly effective Kc (actual ET ÷ reference ET). ${et.attribution}`,
    },
    source: blob(et.source), sourceLabel: "et_validation.json",
  }));
} else {
  findings.append(finding({ id: "satellite", headline: "In progress", title: "Satellite check of the water-need engine", text: ["Results will appear here when the WaPOR comparison has run."] }));
}

// 6. Engine parity, checked live
{
  const close = (a, b) => (a === null || b === null ? a === b : Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b)));
  let ok = 0;
  for (const v of vec.vectors) {
    const c = v.input;
    try {
      const r = computeWaterNeed({ crop: crops[c.crop], et0: c.et0, irrigation: c.irrigation, ecw: c.ecw ?? null,
        area: c.area ?? null, palms: c.palms ?? null, spacing: c.spacing ?? null, stage: c.stage ?? "mid",
        pumped: c.pumped ?? null, pumpFlow: c.pump_flow ?? null }, defaults);
      if (!v.expected.error && ["kc", "etc_mm", "gross_m3", "over_irrigation", "run_time_hours", "lr_applied", "expected_yield_percent"]
        .every((k) => close(r[k], v.expected[k]))) ok++;
    } catch (e) {
      if (e instanceof EngineError && v.expected.error === e.message) ok++;
    }
  }
  findings.append(finding({
    id: "parity", headline: String(ok), unit: `of ${vec.vectors.length}`, cls: "",
    title: "Engine cases where the browser matches the tested Python engine",
    text: [
      "The calculator and the demo run a JavaScript copy of Saqi's water-need engine. This page just ran it on every case exported from the Python engine, including edge cases and inputs that must be rejected, and compared the results to within 1e-9.",
    ],
    source: blob("site/tests/parity.test.mjs"), sourceLabel: "parity.test.mjs",
  }));
}

keepUnits(findingsBox);

// Limitations, from the README
const ul = document.getElementById("limits");
for (const item of res.limitations) {
  const li = el("li");
  item.split(/`([^`]+)`/).forEach((part, i) => li.append(i % 2 ? el("code", {}, part) : part));
  ul.append(li);
}
wireRepoLinks();
