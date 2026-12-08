// Parity test: the JavaScript engine must reproduce the Python engine on every test vector.
//
//   node site/tests/parity.test.mjs
//
// Vectors come from scripts/export_engine_vectors.py (Python is the reference).
// Numbers must agree to 1e-9 (absolute, or relative for large values). Error cases must
// raise the same error message.

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { EngineError, computeWaterNeed, indexCrops } from "../js/engine.js";

const here = dirname(fileURLToPath(import.meta.url));
const site = join(here, "..");
const load = (p) => JSON.parse(readFileSync(join(site, p), "utf8"));
const crops = indexCrops(load("data/crops.json"));
const defaults = load("data/defaults.json");
const { vectors } = load("test-vectors.json");

const TOL = 1e-9;
const FIELDS = [
  "kc", "etc_mm", "area_m2", "net_litres", "efficiency", "lr_applied", "gross_litres",
  "gross_m3", "expected_yield_percent", "ece_estimated", "over_irrigation",
  "run_time_hours", "pumped_run_time_hours",
];

function close(a, b) {
  if (a === null || b === null) return a === b;
  return Math.abs(a - b) <= TOL * Math.max(1, Math.abs(a), Math.abs(b));
}

let failures = 0;
let maxDiff = 0;
vectors.forEach((v, i) => {
  const c = v.input;
  const input = {
    crop: crops[c.crop], et0: c.et0, irrigation: c.irrigation, ecw: c.ecw ?? null,
    area: c.area ?? null, palms: c.palms ?? null, spacing: c.spacing ?? null,
    stage: c.stage ?? "mid", pumped: c.pumped ?? null, pumpFlow: c.pump_flow ?? null,
  };
  const exp = v.expected;
  let got;
  try {
    got = computeWaterNeed(input, defaults);
  } catch (e) {
    if (!(e instanceof EngineError)) throw e;
    if (exp.error !== e.message) {
      failures++;
      console.error(`#${i}: JS raised "${e.message}", Python ${exp.error ? `raised "${exp.error}"` : "did not raise"}`);
    }
    return;
  }
  if (exp.error) {
    failures++;
    console.error(`#${i}: Python raised "${exp.error}", JS did not`);
    return;
  }
  for (const f of FIELDS) {
    if (!close(got[f], exp[f])) {
      failures++;
      console.error(`#${i} ${f}: JS ${got[f]} vs Python ${exp[f]}`);
    } else if (got[f] !== null) {
      maxDiff = Math.max(maxDiff, Math.abs(got[f] - exp[f]));
    }
  }
  const status = got.leaching ? got.leaching.status : null;
  if (status !== exp.leaching_status) {
    failures++;
    console.error(`#${i} leaching status: JS ${status} vs Python ${exp.leaching_status}`);
  }
  if (!close(got.leaching ? got.leaching.lr : null, exp.lr)) {
    failures++;
    console.error(`#${i} lr: JS ${got.leaching?.lr} vs Python ${exp.lr}`);
  }
});

console.log(`${vectors.length} vectors, ${failures} mismatches, largest absolute difference ${maxDiff}`);
process.exit(failures ? 1 : 0);
