"""Adapter for the synthetic set made by eval/synthetic/generate.py."""

from __future__ import annotations

import csv
from collections.abc import Iterator
from pathlib import Path

from eval.datasets.base import DATA_ROOT, DatasetMissing, EvalItem

SYNTHETIC_DIR = DATA_ROOT / "synthetic"


def _layout(raw: str) -> tuple[int, int] | None:
    if not raw:
        return None
    whole, _, dec = raw.partition(".")
    return len(whole), len(dec)


def iter_synthetic(root: Path = SYNTHETIC_DIR) -> Iterator[EvalItem]:
    labels = root / "labels.csv"
    if not labels.is_file():
        raise DatasetMissing(f"{labels} not found. Run: python eval/synthetic/generate.py")
    with open(labels, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            yield EvalItem(
                image_path=root / "images" / row["filename"],
                true_reading=row["true_reading"] or None,
                metadata={
                    "item_id": row["filename"],
                    "tags": row["condition_tags"].split(";"),
                    "compare": "value",
                    "expected_retake": row["expected_needs_retake"] == "true",
                    "expected_not_a_meter": row["expected_not_a_meter"] == "true",
                    # true wheel layout (whole, decimal); used to simulate a confirmed meter
                    "meter_digits": _layout(row["raw_digits"]),
                },
            )
