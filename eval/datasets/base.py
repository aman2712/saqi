"""Shared types for evaluation datasets."""

from __future__ import annotations

import logging
import random
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Literal, NamedTuple

log = logging.getLogger("saqi.eval")

CompareMode = Literal["value", "digits"]
DATA_ROOT = Path("data")


class EvalItem(NamedTuple):
    """(image_path, true_reading, metadata). true_reading is None when a retake is expected.

    metadata keys: item_id, tags (list[str]), compare ("value" or "digits"),
    expected_retake (bool), expected_not_a_meter (bool).
    """

    image_path: Path
    true_reading: str | None
    metadata: dict[str, Any]


class DatasetMissing(FileNotFoundError):
    """The dataset is not on disk. The message says how to download it."""


def sample_items(
    items: Iterable[EvalItem],
    n: int,
    seed: int,
    stratify: Callable[[EvalItem], str] | None = None,
) -> list[EvalItem]:
    """Seeded random sample of n items. With `stratify`, draws round-robin across groups."""
    pool = sorted(items, key=lambda it: it.metadata["item_id"])  # stable order before shuffling
    rng = random.Random(seed)
    if stratify is None:
        rng.shuffle(pool)
        return pool[:n]
    groups: dict[str, list[EvalItem]] = defaultdict(list)
    for it in pool:
        groups[stratify(it)].append(it)
    for key in sorted(groups):
        rng.shuffle(groups[key])
    out: list[EvalItem] = []
    keys = sorted(groups)
    while len(out) < n and any(groups.values()):
        for key in keys:
            if groups[key] and len(out) < n:
                out.append(groups[key].pop())
    return out
