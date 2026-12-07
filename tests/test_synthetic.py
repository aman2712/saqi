"""The synthetic generator must be deterministic for a given seed."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

from eval.synthetic.generate import CONDITIONS, generate


def _digest(out: Path) -> dict[str, str]:
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((out / "images").glob("*.png"))
    } | {"labels.csv": hashlib.sha256((out / "labels.csv").read_bytes()).hexdigest()}


def test_same_seed_same_bytes(tmp_path: Path) -> None:
    generate(tmp_path / "a", per_condition=1, seed=7)
    generate(tmp_path / "b", per_condition=1, seed=7)
    assert _digest(tmp_path / "a") == _digest(tmp_path / "b")


def test_different_seed_differs(tmp_path: Path) -> None:
    generate(tmp_path / "a", per_condition=1, seed=7)
    generate(tmp_path / "b", per_condition=1, seed=8)
    assert _digest(tmp_path / "a") != _digest(tmp_path / "b")


def test_labels_are_consistent(tmp_path: Path) -> None:
    generate(tmp_path, per_condition=2, seed=1)
    with open(tmp_path / "labels.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2 * len(CONDITIONS)
    for r in rows:
        retake = r["expected_needs_retake"] == "true"
        cond = r["condition_tags"].split(";")[0]
        assert retake == (cond in {"occluded", "cropped", "not_a_meter"})
        assert (r["true_reading"] == "") == retake
        if not retake:
            assert float(r["true_reading"]) == float(r["raw_digits"])
        if cond == "not_a_meter":
            assert r["expected_not_a_meter"] == "true"
