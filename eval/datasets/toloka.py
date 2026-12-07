"""Toloka Water Meters dataset adapter (Kaggle: tapakah68/yandextoloka-water-meters-dataset).

1,244 photos of household water meters. License: CC BY-NC-ND 4.0, so the data is NOT in this
repository. Download it with `python eval/datasets/download_toloka.py`.

Format (checked on the downloaded copy, 2026-12-07): images in WaterMeters/images/, named
`id_<meterID>_value_<integer>_<fraction>.jpg`, e.g. id_53_value_595_825.jpg -> 595.825. All
1,244 filenames match WaterMeters/data.csv. The fraction has 1-4 digits because trailing zeros
are dropped (e.g. value_567_0), so readings are compared as numbers, not strings.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from eval.datasets.base import DATA_ROOT, DatasetMissing, EvalItem, log

TOLOKA_DIR = DATA_ROOT / "toloka" / "WaterMeters" / "images"
_NAME = re.compile(r"^id_(\d+)_value_(\d+)_(\d+)\.(?:jpe?g|png)$", re.IGNORECASE)


def parse_toloka_filename(name: str) -> tuple[str, str] | None:
    """Return (meter_id, reading) from a Toloka filename, or None if it does not match."""
    m = _NAME.match(name)
    if not m:
        return None
    meter_id, integer, fraction = m.groups()
    return meter_id, f"{int(integer)}.{fraction}"


def iter_toloka(images_dir: Path = TOLOKA_DIR) -> Iterator[EvalItem]:
    if not images_dir.is_dir():
        raise DatasetMissing(
            f"{images_dir} not found. Run: python eval/datasets/download_toloka.py"
        )
    skipped = 0
    for path in sorted(images_dir.iterdir()):
        if path.name.startswith("."):
            continue
        parsed = parse_toloka_filename(path.name)
        if parsed is None:
            skipped += 1
            log.warning("toloka: skipping file with unparseable name: %s", path.name)
            continue
        meter_id, reading = parsed
        yield EvalItem(
            image_path=path,
            true_reading=reading,
            metadata={
                "item_id": path.name,
                "meter_id": meter_id,
                "tags": ["household_meter"],
                "compare": "value",
                "expected_retake": False,
                "expected_not_a_meter": False,
            },
        )
    if skipped:
        log.warning("toloka: %d files skipped (see warnings above)", skipped)
