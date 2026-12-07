"""Dataset adapters. Each yields EvalItem(image_path, true_reading, metadata)."""

from __future__ import annotations

from collections.abc import Callable, Iterator

from eval.datasets.base import DatasetMissing, EvalItem, sample_items
from eval.datasets.hangzhou import iter_hangzhou
from eval.datasets.synthetic import iter_synthetic
from eval.datasets.toloka import iter_toloka

ADAPTERS: dict[str, Callable[[], Iterator[EvalItem]]] = {
    "synthetic": iter_synthetic,
    "toloka": iter_toloka,
    "hangzhou": iter_hangzhou,
}

__all__ = ["ADAPTERS", "DatasetMissing", "EvalItem", "sample_items"]
