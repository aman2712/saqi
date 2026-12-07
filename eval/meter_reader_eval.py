"""Evaluate the meter reader on public and synthetic datasets.

    python eval/meter_reader_eval.py --dataset {toloka,hangzhou,synthetic,all} --n 200 --seed 42

- Seeded random sample per dataset (stratified by condition for the synthetic set).
- Images go through saqi.image_prep (EXIF/GPS stripped) before they are sent to the API.
- API responses are cached on disk (keyed by image hash, model, effort, prompt version), so a
  rerun costs nothing.
- Results for each dataset are merged into eval/results/meter_reader_results.{json,md}, so
  datasets can be run one at a time. Per-image records go to eval/results/runs/ (gitignored).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.datasets import ADAPTERS, DatasetMissing, EvalItem, sample_items  # noqa: E402
from eval.metrics import ItemResult, summarize, worst_failures  # noqa: E402
from saqi.env import load_dotenv  # noqa: E402
from saqi.farm_state import FarmMeterState, MeterDigits  # noqa: E402
from saqi.meter_reader import PROMPT_VERSION, ClaudeMeterReader, MeterReaderBackend  # noqa: E402
from saqi.validation import validate_reading  # noqa: E402

RESULTS_DIR = Path("eval/results")
RESULTS_JSON = RESULTS_DIR / "meter_reader_results.json"
RESULTS_MD = RESULTS_DIR / "meter_reader_results.md"
DATASET_ORDER = ["synthetic", "synthetic_digit_rule", "toloka", "hangzhou"]
DIGIT_RULE_SUFFIX = "_digit_rule"

log = logging.getLogger("saqi.eval")


def evaluate_item(
    backend: MeterReaderBackend, dataset: str, item: EvalItem
) -> tuple[ItemResult, ItemResult | None]:
    """Score one image. Returns (without, with) the digit-count rule.

    "with" is only computed when the dataset knows the meter's digit layout (synthetic set).
    It simulates a farm whose first reading was already confirmed, so the meter's digit
    count is known. Both versions come from the SAME model reply (no extra API call).
    """
    meta = item.metadata
    common = dict(
        dataset=dataset,
        item_id=meta["item_id"],
        tags=meta["tags"],
        compare=meta["compare"],
        truth=item.true_reading,
        expected_retake=meta["expected_retake"],
        expected_not_a_meter=meta["expected_not_a_meter"],
    )
    try:
        call = backend.read(item.image_path)
    except Exception as e:  # keep the run going; the error is counted in the metrics
        log.error("%s: %s", meta["item_id"], e)
        failed = ItemResult(
            **common,
            pred_value=None,
            pred_raw=None,
            confidence=0.0,
            needs_retake=True,
            issues=["other"],
            retake_reason=None,
            latency_s=0.0,
            cost_usd=0.0,
            error=f"{e.__class__.__name__}: {e}",
        )
        return failed, (failed if meta.get("meter_digits") else None)

    def to_result(state: FarmMeterState | None, cost: float) -> ItemResult:
        # Same rules Saqi applies in production. There is no previous reading here, so only
        # the confidence, "no value" and (with state) digit-count rules can fire.
        checked = validate_reading(call.reading, state=state).reading
        return ItemResult(
            **common,
            pred_value=checked.value,
            pred_raw=checked.raw_digits,
            confidence=checked.confidence,
            needs_retake=checked.needs_retake,
            issues=list(checked.issues),
            retake_reason=checked.retake_reason,
            latency_s=call.latency_s,
            cost_usd=cost,
            input_tokens=call.input_tokens,
            output_tokens=call.output_tokens,
            cached=call.cached,
        )

    without = to_result(None, call.cost_usd)
    digits = meta.get("meter_digits")
    if not digits:
        return without, None
    state = FarmMeterState(
        farm_id=meta["item_id"],
        confirmed_digits=MeterDigits(integer=digits[0], decimal=digits[1]),
    )
    return without, to_result(state, call.cost_usd)


def _stratify(dataset: str):
    return (lambda it: it.metadata["tags"][0]) if dataset == "synthetic" else None


def run_dataset(dataset: str, n: int, seed: int, backend: ClaudeMeterReader, workers: int) -> dict:
    items = sample_items(ADAPTERS[dataset](), n, seed, stratify=_stratify(dataset))
    print(
        f"[{dataset}] evaluating {len(items)} images with {backend.model} "
        f"(effort={backend.effort}, {workers} workers)"
    )
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pairs = list(pool.map(lambda it: evaluate_item(backend, dataset, it), items))
    results = [p[0] for p in pairs]
    with_rule = [p[1] for p in pairs if p[1] is not None]

    runs = RESULTS_DIR / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    with open(
        runs / f"{dataset}_{backend.model}_n{n}_seed{seed}.jsonl", "w", encoding="utf-8"
    ) as f:
        for r in results:
            f.write(r.model_dump_json() + "\n")

    new_cost = sum(r.cost_usd for r in results if not r.cached)
    summary = summarize(results)
    print(
        f"[{dataset}] exact={_pct(summary['exact_match_accuracy'])} "
        f"confidently_wrong={summary['confidently_wrong_n']} "
        f"cost this run=${new_cost:.2f} (cached calls are free)"
    )
    entries = {dataset: _entry(dataset, n, seed, backend, results, new_cost)}
    if with_rule:
        name = dataset + DIGIT_RULE_SUFFIX
        s2 = summarize(with_rule)
        print(
            f"[{name}] exact={_pct(s2['exact_match_accuracy'])} "
            f"confidently_wrong={s2['confidently_wrong_n']} (same model replies)"
        )
        entries[name] = _entry(name, n, seed, backend, with_rule, 0.0)
    return entries


def _entry(
    dataset: str,
    n: int,
    seed: int,
    backend: ClaudeMeterReader,
    results: list[ItemResult],
    new_cost: float,
) -> dict:
    by_tag: dict[str, dict] = {}
    for tag in sorted({t for r in results for t in r.tags}):
        by_tag[tag] = summarize([r for r in results if tag in r.tags])
    return {
        "run": {
            "dataset": dataset,
            "n_requested": n,
            "n_evaluated": len(results),
            "seed": seed,
            "model": backend.model,
            "effort": backend.effort,
            "prompt_version": PROMPT_VERSION,
            "date_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M"),
            "new_api_cost_usd": new_cost,
        },
        "summary": summarize(results),
        "by_tag": by_tag,
        "worst_failures": worst_failures(results, 20),
    }


# --------------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------------


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _num(x: float | None, fmt: str = "{:.3f}") -> str:
    return "n/a" if x is None else fmt.format(x)


SUMMARY_COLUMNS = [
    ("n", "Images", lambda s: str(s["n"])),
    ("exact", "Exact match", lambda s: _pct(s["exact_match_accuracy"])),
    ("exact1", "Exact or ±1 last digit", lambda s: _pct(s.get("exact_or_last_digit_accuracy"))),
    ("acc_acc", "Accuracy when accepted", lambda s: _pct(s["accuracy_when_accepted"])),
    ("cov", "Coverage (accepted)", lambda s: _pct(s["coverage"])),
    ("digit", "Per-digit acc.", lambda s: _pct(s["per_digit_accuracy"])),
    ("mae", "MAE (accepted)", lambda s: _num(s["mean_abs_error"], "{:.3g}")),
    ("roll", "Rolling-digit acc.", lambda s: f"{_pct(s['rolling_accuracy'])} (n={s['rolling_n']})"),
    (
        "cw",
        "Confidently wrong",
        lambda s: f"{s['confidently_wrong_n']} ({_pct(s['confidently_wrong_rate'])})",
    ),
    (
        "cw1",
        "Confidently wrong beyond ±1 last digit",
        lambda s: (
            f"{s.get('confidently_wrong_beyond_last_digit_n', 'n/a')} "
            f"({_pct(s.get('confidently_wrong_beyond_last_digit_rate'))})"
        ),
    ),
    (
        "rp",
        "Retake P / R",
        lambda s: (
            f"{_pct(s.get('retake_precision'))} / {_pct(s.get('retake_recall'))}"
            if "retake_recall" in s
            else "n/a"
        ),
    ),
    ("lat", "Latency (s)", lambda s: _num(s["mean_latency_s"], "{:.1f}")),
    ("cost", "Cost / image", lambda s: _num(s["mean_cost_usd"], "${:.4f}")),
]


def _table(rows: list[tuple[str, dict]], first: str) -> list[str]:
    head = [first] + [c[1] for c in SUMMARY_COLUMNS]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for name, s in rows:
        lines.append("| " + " | ".join([name] + [c[2](s) for c in SUMMARY_COLUMNS]) + " |")
    return lines


def summary_table(data: dict) -> str:
    rows = [
        (f"**{d}**", data["datasets"][d]["summary"])
        for d in DATASET_ORDER
        if d in data["datasets"] and "summary" in data["datasets"][d]
    ]
    return "\n".join(_table(rows, "Dataset"))


def render_markdown(data: dict) -> str:
    md: list[str] = ["# Meter reader evaluation results", ""]
    md += [
        "Generated by `eval/meter_reader_eval.py`. Do not edit by hand.",
        "",
        "## Reading the tables",
        "",
        "Saqi accepts a number only if the model didn't ask for a retake and its confidence "
        "is at least 0.80 (the threshold in `saqi/data/defaults.yaml`). Everything else "
        "becomes a request for a new photo. The columns:",
        "",
        "- Exact match: of the images with a readable counter, the share where Saqi accepted "
        "a number and got it exactly right. Retakes count against it.",
        "- Accuracy when accepted: of the numbers Saqi accepted, the share that were right.",
        "- Coverage: of the readable images, the share where Saqi accepted a number instead of "
        "asking for a retake.",
        "- Confidently wrong: Saqi accepted a wrong number, or accepted a number from a photo "
        "that should have been rejected. This is the failure that matters most.",
        '- The two "±1 last digit" columns forgive an off-by-one in the last digit and '
        "nothing else. When a wheel is caught between two digits Saqi reports the lower one, "
        "and the Toloka labels often use the upper one (I checked sample images by eye). On "
        "Toloka meters the last digit is one litre. The strict columns are the headline "
        "numbers.",
        "- Retake P / R: precision and recall of the retake decision, measured on the "
        "synthetic photos where a retake is the right answer (occluded, cropped, not a meter).",
        "- Cost is estimated from token counts and published per-token prices.",
        "",
        "## Summary per dataset",
        "",
        summary_table(data),
        "",
    ]
    for d in DATASET_ORDER:
        entry = data["datasets"].get(d)
        if not entry:
            continue
        md += [f"## {d}", ""]
        if "not_run" in entry:
            md += [f"Not run: {entry['not_run']}", ""]
            continue
        run = entry["run"]
        if d.endswith(DIGIT_RULE_SUFFIX):
            md += [
                "These are the same model replies as the synthetic run, scored again with the "
                "digit-count rule from `saqi/validation.py`. Each synthetic meter gets its true "
                "layout of whole and decimal wheels, as if the farm had already confirmed its "
                "first reading. Any reading with a different digit count goes back for a retake "
                "(`digit_count_mismatch`). Not-a-meter images have no layout, so they're left "
                "out.",
                "",
            ]
        md += [
            f"Run: {run['n_evaluated']} images (seed {run['seed']}), model `{run['model']}`, "
            f"effort `{run['effort']}`, prompt `{run['prompt_version']}`, {run['date_utc']} UTC.",
            "",
        ]
        if entry["by_tag"] and len(entry["by_tag"]) > 1:
            md += ["### By condition tag", ""]
            md += _table([(t, s) for t, s in entry["by_tag"].items()], "Tag")
            md += [""]
        if entry["worst_failures"]:
            md += ["### Worst failures (most severe first, up to 20)", ""]
            md += [
                "| Item | Failure | Truth | Read | Conf. | Issues | Reason |",
                "|---|---|---|---|---|---|---|",
            ]
            for f in entry["worst_failures"]:
                reason = (f["reason"] or "").replace("|", "/").replace("\n", " ")[:140]
                kind = f["kind"] + (" (±1 last digit)" if f.get("off_by_one") else "")
                md.append(
                    f"| {f['item']} | {kind} | {f['truth']} | {f['predicted'] or '-'} | "
                    f"{f['confidence']} | {', '.join(f['issues']) or '-'} | {reason} |"
                )
            md += [""]
    md += [
        f"Estimated API cost of every run recorded here: ${data.get('total_api_cost_usd', 0):.2f}",
        "",
    ]
    return "\n".join(md)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--dataset", choices=[*ADAPTERS, "all"], default="all")
    p.add_argument("--n", type=int, default=200, help="images per dataset (default 200)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--model", default=None, help="Claude model (default claude-opus-5-5)")
    p.add_argument("--effort", default=None, help="low | medium | high (default low)")
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    load_dotenv()

    backend = ClaudeMeterReader(model=args.model, effort=args.effort)
    data = json.loads(RESULTS_JSON.read_text()) if RESULTS_JSON.exists() else {"datasets": {}}
    datasets = list(ADAPTERS) if args.dataset == "all" else [args.dataset]
    for d in datasets:
        try:
            entries = run_dataset(d, args.n, args.seed, backend, args.workers)
        except DatasetMissing as e:
            print(f"[{d}] skipped: {e}")
            if d not in data["datasets"] or "summary" not in data["datasets"][d]:
                data["datasets"][d] = {"not_run": str(e)}
            continue
        for name, entry in entries.items():
            prev = data["datasets"].get(name, {}).get("run", {})
            entry["run"]["cumulative_api_cost_usd"] = (
                prev.get("cumulative_api_cost_usd", 0.0) + entry["run"]["new_api_cost_usd"]
            )
            data["datasets"][name] = entry

    data["total_api_cost_usd"] = sum(
        e.get("run", {}).get("cumulative_api_cost_usd", 0.0) for e in data["datasets"].values()
    )
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    RESULTS_MD.write_text(render_markdown(data), encoding="utf-8")
    print(f"Wrote {RESULTS_JSON} and {RESULTS_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
