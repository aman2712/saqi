"""Hangzhou word-wheel water meter dataset adapter (Dryad, doi:10.5061/dryad.7d7wm3860).

Only the official 5-digit recognition TEST split is used (2,000 images, 60x200 px crops).

What is known about the label format, from the dataset README on Dryad (read 2026-12-07):
  recognition/<5-digit dir>/test/rec_img/test0.jpg ... test1999.jpg
  a CSV label file in the same split folder: column 1 = image file name, column 2 = 5-digit
  reading label, columns 3-5 = classification labels (the README's patch notes mention a
  "half_word" label, i.e. a wheel caught between two digits).

NOT YET CHECKED against the real files: Dryad only allows authenticated downloads, so this
parser has not been run on the actual CSV. To stay safe it:
  - finds the split folder and CSV by searching, instead of hard-coding names,
  - accepts a row only if column 2 is exactly 5 digits, and logs every other row,
  - tags a row "rolling_digit" only if a header column containing "half" is set.
Run `python eval/datasets/hangzhou.py --inspect` after downloading and check the output
before trusting the results. TODO: confirm the format and whether half-word labels use the
lower digit.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections.abc import Iterator
from pathlib import Path

from eval.datasets.base import DATA_ROOT, DatasetMissing, EvalItem, log

HANGZHOU_ROOT = DATA_ROOT / "hangzhou"
_FIVE = re.compile(r"^\d{5}$")
_TRUE = {"1", "true", "yes", "y"}


def find_test_split(root: Path = HANGZHOU_ROOT) -> Path:
    candidates = [
        p
        for p in root.rglob("test")
        if p.is_dir() and "5" in p.parent.name and "recogn" in str(p).lower()
    ]
    if not candidates:
        raise DatasetMissing(
            f"No 5-digit recognition test split under {root}. "
            "Run: python eval/datasets/download_hangzhou.py"
        )
    return sorted(candidates)[0]


def find_label_csv(split_dir: Path) -> Path:
    csvs = sorted(split_dir.glob("*.csv"))
    if len(csvs) != 1:
        raise DatasetMissing(f"Expected exactly one CSV in {split_dir}, found {len(csvs)}: {csvs}")
    return csvs[0]


def _image_dir(split_dir: Path) -> Path:
    for name in ("rec_img", "img", "images"):
        if (split_dir / name).is_dir():
            return split_dir / name
    return split_dir


def iter_hangzhou(root: Path = HANGZHOU_ROOT) -> Iterator[EvalItem]:
    split = find_test_split(root)
    label_csv = find_label_csv(split)
    img_dir = _image_dir(split)
    with open(label_csv, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    header: list[str] | None = None
    if rows and not _FIVE.match(rows[0][1].strip() if len(rows[0]) > 1 else ""):
        header, rows = [h.strip() for h in rows[0]], rows[1:]
    half_cols = [i for i, h in enumerate(header or []) if "half" in h.lower()]

    bad = 0
    for line_no, row in enumerate(rows, start=2 if header else 1):
        if len(row) < 2:
            bad += 1
            log.warning("hangzhou: line %d has fewer than 2 columns: %r", line_no, row)
            continue
        name, label = row[0].strip(), row[1].strip()
        if not _FIVE.match(label):
            bad += 1
            log.warning("hangzhou: line %d label %r is not 5 digits; skipped", line_no, label)
            continue
        path = img_dir / name
        if not path.suffix:
            path = path.with_suffix(".jpg")
        if not path.is_file():
            bad += 1
            log.warning("hangzhou: line %d image missing: %s", line_no, path)
            continue
        tags = ["word_wheel"]
        if any(i < len(row) and row[i].strip().lower() in _TRUE for i in half_cols):
            tags.append("rolling_digit")
        yield EvalItem(
            image_path=path,
            true_reading=label,
            metadata={
                "item_id": path.name,
                "tags": tags,
                "compare": "digits",
                "expected_retake": False,
                "expected_not_a_meter": False,
                "extra_columns": dict(zip(header or [], row, strict=False)) if header else row[2:],
            },
        )
    if bad:
        log.warning("hangzhou: %d rows skipped (see warnings above)", bad)


def inspect(root: Path = HANGZHOU_ROOT) -> None:
    split = find_test_split(root)
    label_csv = find_label_csv(split)
    print(f"split dir : {split}\nlabel csv : {label_csv}\nimage dir : {_image_dir(split)}")
    with open(label_csv, newline="", encoding="utf-8-sig") as f:
        for i, row in enumerate(csv.reader(f)):
            print(row)
            if i >= 9:
                break
    items = list(iter_hangzhou(root))
    print(
        f"parsed {len(items)} items; rolling-tagged: "
        f"{sum('rolling_digit' in it.metadata['tags'] for it in items)}"
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--inspect", action="store_true")
    if ap.parse_args().inspect:
        inspect()
