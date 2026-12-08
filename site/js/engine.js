// Saqi water-need engine: JavaScript port of saqi/water_need.py and saqi/salinity.py.
//
// The Python engine is the reference. Every formula below keeps the same order of
// operations, so results match to the last bit. site/tests/parity.test.mjs checks this
// against test vectors exported from Python (scripts/export_engine_vectors.py).
// Constants are never typed here: they come from data/crops.json and data/defaults.json,
// which are generated from saqi/data/*.yaml.

export class EngineError extends Error {}

function fail(message) {
  throw new EngineError(message);
}

/** Kc for a growth stage. A [low, high] range uses the upper bound (as in Python). */
export function kcForStage(crop, stage) {
  const value = crop.kc[stage];
  if (Array.isArray(value)) {
    const [low, high] = value;
    return { kc: high, note: `FAO-56 gives a range ${low}-${high}; the upper bound ${high} is used.` };
  }
  return { kc: Number(value), note: null };
}

/** ETc = Kc x ET0 (mm/day), FAO-56 eq. 56. */
export function cropEt(kc, et0) {
  if (et0 < 0) fail("ET0 cannot be negative");
  return kc * et0;
}

/** Planted area: given directly, or palms x spacing^2. */
export function plantedArea(areaM2, palms, spacingM) {
  if (areaM2 !== null && areaM2 !== undefined) {
    if (areaM2 <= 0) fail("area must be positive");
    return areaM2;
  }
  if (palms === null || palms === undefined || spacingM === null || spacingM === undefined) {
    fail("give either area_m2, or palms and spacing_m");
  }
  if (palms <= 0 || spacingM <= 0) fail("palms and spacing must be positive");
  return palms * spacingM ** 2;
}

export function toleranceKnown(tol) {
  return tol.threshold_ece !== null && tol.threshold_ece !== undefined &&
    tol.slope !== null && tol.slope !== undefined;
}

/** Leaching requirement, FAO-29. Returns {status, lr, method, formula, message}. */
export function leachingRequirement(ecw, tol, method) {
  if (ecw < 0) fail("ECw cannot be negative");
  if (!toleranceKnown(tol)) {
    return {
      status: "unknown_tolerance", lr: null, method, formula: "n/a",
      message: "No salt tolerance data for this crop; no salt-flushing water added.",
    };
  }
  let formula;
  let denominator;
  if (method === "surface") {
    formula = "LR = ECw / (5 × ECe threshold − ECw)";
    denominator = 5 * tol.threshold_ece - ecw;
  } else {
    formula = "LR = ECw / (2 × ECe max), ECe max = threshold + 100 / slope";
    denominator = 2 * (tol.threshold_ece + 100.0 / tol.slope);
  }
  if (denominator <= 0 || ecw / denominator >= 1) {
    return {
      status: "too_saline", lr: null, method, formula,
      message: "Water too saline for this crop: no amount of extra water can flush the salt.",
    };
  }
  const lr = ecw / denominator;
  return {
    status: "ok", lr, method, formula,
    message: `${(lr * 100).toFixed(1)}% of the applied water is needed to flush salt below the roots.`,
  };
}

/** Relative yield (%) at soil salinity ECe: Y = 100 − b(ECe − a), clamped to 0..100. */
export function expectedYieldPercent(ece, tol) {
  if (!toleranceKnown(tol)) return null;
  const y = 100.0 - tol.slope * (ece - tol.threshold_ece);
  return Math.max(0.0, Math.min(100.0, y));
}

export function eceFromEcw(ecw, factor) {
  return factor * ecw;
}

export function grossWaterNeedLitres(etcMm, areaM2, lr, efficiency) {
  if (!(lr >= 0 && lr < 1)) fail("LR must be in [0, 1)");
  if (!(efficiency > 0 && efficiency <= 1)) fail("efficiency must be in (0, 1]");
  return (etcMm * areaM2) / ((1 - lr) * efficiency);
}

export function overIrrigationFraction(pumpedM3, neededM3) {
  if (neededM3 <= 0) fail("needed volume must be positive");
  return (pumpedM3 - neededM3) / neededM3;
}

export function pumpRunTimeHours(volumeM3, flowM3PerH) {
  if (flowM3PerH <= 0) fail("pump flow must be positive");
  return volumeM3 / flowM3PerH;
}

const isSet = (x) => x !== null && x !== undefined;

/**
 * Full calculation, same steps as saqi.water_need.compute_water_need.
 * input: {crop (object from crops.json, with key), et0, irrigation, ecw?, area?, palms?,
 *         spacing?, stage?, pumped?, pumpFlow?}
 */
export function computeWaterNeed(input, defaults) {
  const method = defaults.irrigation_methods[input.irrigation];
  if (!method) fail(`Unknown irrigation '${input.irrigation}'`);
  const crop = input.crop;
  const stage = input.stage || "mid";
  const warnings = [];

  const { kc, note: kcNote } = kcForStage(crop, stage);
  if (!crop.kc.verified) warnings.push(`Kc for ${crop.name} is not verified (stand-in values).`);
  const etc = cropEt(kc, input.et0);

  const area = plantedArea(input.area, input.palms, input.spacing);
  const netLitres = etc * area;

  let leaching = null;
  let lrApplied = 0.0;
  let yieldPct = null;
  let eceEst = null;
  const tol = crop.salt_tolerance;
  if (!isSet(input.ecw)) {
    warnings.push("No well-water EC given: no salt-flushing water added.");
  } else {
    leaching = leachingRequirement(input.ecw, tol, method.leaching_method);
    if (leaching.status === "ok" && leaching.lr !== null) lrApplied = leaching.lr;
    else if (leaching.status === "unknown_tolerance") warnings.push(leaching.message);
    eceEst = eceFromEcw(input.ecw, defaults.ece_from_ecw_factor);
    yieldPct = expectedYieldPercent(eceEst, tol);
  }

  let grossLitres = null;
  let grossM3 = null;
  if (leaching === null || leaching.status !== "too_saline") {
    grossLitres = grossWaterNeedLitres(etc, area, lrApplied, method.efficiency);
    grossM3 = grossLitres / 1000.0;
  }

  let over = null;
  if (isSet(input.pumped) && grossM3 !== null) over = overIrrigationFraction(input.pumped, grossM3);

  let runH = null;
  let pumpedRunH = null;
  if (isSet(input.pumpFlow)) {
    if (grossM3 !== null) runH = pumpRunTimeHours(grossM3, input.pumpFlow);
    if (isSet(input.pumped)) pumpedRunH = pumpRunTimeHours(input.pumped, input.pumpFlow);
  }

  return {
    crop_key: crop.key,
    crop_name: crop.name,
    stage,
    et0_mm: input.et0,
    kc,
    kc_note: kcNote,
    kc_verified: crop.kc.verified,
    etc_mm: etc,
    area_m2: area,
    net_litres: netLitres,
    irrigation: input.irrigation,
    efficiency: method.efficiency,
    leaching,
    lr_applied: lrApplied,
    gross_litres: grossLitres,
    gross_m3: grossM3,
    expected_yield_percent: yieldPct,
    ece_estimated: eceEst,
    pumped_m3: isSet(input.pumped) ? input.pumped : null,
    over_irrigation: over,
    pump_flow_m3_per_h: isSet(input.pumpFlow) ? input.pumpFlow : null,
    run_time_hours: runH,
    pumped_run_time_hours: pumpedRunH,
    warnings,
  };
}

/** Crops keyed by name, with `key` filled in (as the Python Crop model does). */
export function indexCrops(cropsJson) {
  const out = {};
  for (const [key, value] of Object.entries(cropsJson)) out[key] = { key, ...value };
  return out;
}

/** "3 h 24 min" */
export function hoursMinutes(hours) {
  const total = Math.round(hours * 60);
  return `${Math.floor(total / 60)} h ${String(total % 60).padStart(2, "0")} min`;
}
