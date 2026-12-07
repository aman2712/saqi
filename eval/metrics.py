"""Metrics for the meter-reader evaluation. Pure functions, unit-tested on a tiny fake set."""

from __future__ import annotations

import math
import statistics
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel


class ItemResult(BaseModel):
    dataset: str
    item_id: str
    tags: list[str]
    compare: str  # "value" or "digits"
    truth: str | None  # None -> a retake is the correct answer
    expected_retake: bool
    expected_not_a_meter: bool
    pred_value: float | None
    pred_raw: str | None
    confidence: float
    needs_retake: bool  # final decision, after the validation rules
    issues: list[str]
    retake_reason: str | None
    latency_s: float
    cost_usd: float
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False
    error: str | None = None

    @property
    def accepted(self) -> bool:
        """Saqi would have used this number."""
        return not self.needs_retake and self.pred_value is not None


def _digits_only(raw: str) -> str:
    return raw.replace(".", "")


def is_correct(r: ItemResult) -> bool:
    """Whether the transcription matches the truth (ignores the retake flag)."""
    if r.truth is None or r.pred_raw is None or "?" in r.pred_raw:
        return False
    if r.compare == "digits":
        return _digits_only(r.pred_raw) == r.truth
    try:
        return Decimal(r.pred_raw) == Decimal(r.truth)
    except InvalidOperation:
        return False


def per_digit_accuracy(pred_raw: str, truth: str, compare: str) -> float:
    """Fraction of digit positions that match.

    value mode: whole-number parts right-aligned, decimal parts left-aligned, padded with "0"
    (so 0595.825 vs 595.825 counts the leading zero as a match). digits mode: digits only,
    right-aligned, padded with "?".
    """
    if compare == "digits":
        p, t = _digits_only(pred_raw), truth
        width = max(len(p), len(t))
        p, t = p.rjust(width, "?"), t.rjust(width, "?")
    else:
        pi, _, pf = pred_raw.partition(".")
        ti, _, tf = truth.partition(".")
        wi, wf = max(len(pi), len(ti)), max(len(pf), len(tf))
        p = pi.rjust(wi, "0") + pf.ljust(wf, "0")
        t = ti.rjust(wi, "0") + tf.ljust(wf, "0")
    if not t:
        return 0.0
    return sum(a == b for a, b in zip(p, t, strict=True)) / len(t)


def abs_error(r: ItemResult) -> float | None:
    if r.truth is None or r.pred_raw is None or "?" in r.pred_raw:
        return None
    try:
        if r.compare == "digits":
            return float(abs(int(_digits_only(r.pred_raw)) - int(r.truth)))
        return float(abs(Decimal(r.pred_raw) - Decimal(r.truth)))
    except (InvalidOperation, ValueError):
        return None


def last_digit_unit(truth: str, compare: str) -> float:
    """Value of one step in the last displayed digit of the label (e.g. 0.001 for 595.825)."""
    if compare == "digits":
        return 1.0
    _, _, frac = truth.partition(".")
    return 10.0 ** -len(frac) if frac else 1.0


def within_one_last_digit(r: ItemResult) -> bool:
    """Correct, or off by at most one step in the last digit.

    This tolerance exists because datasets label rolling wheels differently. Saqi reports the
    lower digit; the Toloka labels were checked by eye and often use the upper one.
    """
    err = abs_error(r)
    if err is None or r.truth is None:
        return False
    return err <= last_digit_unit(r.truth, r.compare) * (1 + 1e-9)


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def summarize(results: list[ItemResult]) -> dict[str, Any]:
    """Every metric for one group of results. Rates are None when undefined (empty denominator)."""
    n = len(results)
    with_truth = [r for r in results if r.truth is not None]
    accepted_truth = [r for r in with_truth if r.accepted]
    correct_accepted = [r for r in accepted_truth if is_correct(r)]
    rolling = [r for r in with_truth if "rolling_digit" in r.tags]

    # Most dangerous failure: Saqi would have used a number that is wrong, or used a number
    # when the correct answer was "retake".
    confidently_wrong = [
        r for r in results if r.accepted and (r.truth is None or not is_correct(r))
    ]
    confidently_wrong_large = [
        r for r in confidently_wrong if r.truth is None or not within_one_last_digit(r)
    ]

    digit_scores = [
        per_digit_accuracy(r.pred_raw, r.truth, r.compare)
        for r in with_truth
        if r.pred_raw is not None and r.truth is not None
    ]
    errors = [e for r in accepted_truth if (e := abs_error(r)) is not None]

    out: dict[str, Any] = {
        "n": n,
        "n_with_reading": len(with_truth),
        "exact_match_accuracy": _ratio(len(correct_accepted), len(with_truth)),
        "accuracy_when_accepted": _ratio(len(correct_accepted), len(accepted_truth)),
        "exact_or_last_digit_accuracy": _ratio(
            sum(within_one_last_digit(r) for r in accepted_truth), len(with_truth)
        ),
        "transcription_accuracy": _ratio(sum(is_correct(r) for r in with_truth), len(with_truth)),
        "coverage": _ratio(len(accepted_truth), len(with_truth)),
        "per_digit_accuracy": statistics.fmean(digit_scores) if digit_scores else None,
        "mean_abs_error": statistics.fmean(errors) if errors else None,
        "median_abs_error": statistics.median(errors) if errors else None,
        "rolling_n": len(rolling),
        "rolling_accuracy": _ratio(
            sum(r.accepted and is_correct(r) for r in rolling), len(rolling)
        ),
        "confidently_wrong_n": len(confidently_wrong),
        "confidently_wrong_rate": _ratio(len(confidently_wrong), n),
        "confidently_wrong_beyond_last_digit_n": len(confidently_wrong_large),
        "confidently_wrong_beyond_last_digit_rate": _ratio(len(confidently_wrong_large), n),
        "mean_latency_s": statistics.fmean(r.latency_s for r in results) if results else None,
        "mean_cost_usd": statistics.fmean(r.cost_usd for r in results) if results else None,
        "total_cost_usd": math.fsum(r.cost_usd for r in results),
        "errors": sum(r.error is not None for r in results),
    }
    if any(r.expected_retake for r in results):
        tp = sum(r.expected_retake and r.needs_retake for r in results)
        fp = sum(not r.expected_retake and r.needs_retake for r in results)
        fn = sum(r.expected_retake and not r.needs_retake for r in results)
        out["retake_precision"] = _ratio(tp, tp + fp)
        out["retake_recall"] = _ratio(tp, tp + fn)
    nam = [r for r in results if r.expected_not_a_meter]
    if nam:
        out["not_a_meter_recall"] = _ratio(sum("not_a_meter" in r.issues for r in nam), len(nam))
    return out


def failure_kind(r: ItemResult) -> str | None:
    """Classify a failure, most severe first. None if the item was handled correctly."""
    if r.accepted and r.truth is None:
        return "accepted a number when a retake was needed"
    if r.accepted and not is_correct(r):
        return "accepted a wrong number"
    if r.truth is not None and not r.accepted and not is_correct(r):
        return "misread, but flagged for retake"
    if r.truth is not None and not r.accepted and is_correct(r):
        return "correct read, but needlessly asked for retake"
    return None


_SEVERITY = {
    "accepted a number when a retake was needed": 0,
    "accepted a wrong number": 0,
    "misread, but flagged for retake": 1,
    "correct read, but needlessly asked for retake": 2,
}


def worst_failures(results: list[ItemResult], k: int = 20) -> list[dict[str, Any]]:
    failed = [(r, kind) for r in results if (kind := failure_kind(r)) is not None]
    failed.sort(key=lambda x: (_SEVERITY[x[1]], -x[0].confidence, -(abs_error(x[0]) or 0)))
    return [
        {
            "dataset": r.dataset,
            "item": r.item_id,
            "kind": kind,
            "off_by_one": r.truth is not None and not is_correct(r) and within_one_last_digit(r),
            "truth": r.truth if r.truth is not None else "(retake)",
            "predicted": r.pred_raw,
            "confidence": round(r.confidence, 2),
            "tags": r.tags,
            "issues": r.issues,
            "reason": r.retake_reason or r.error or "",
        }
        for r, kind in failed[:k]
    ]
