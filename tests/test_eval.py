"""Evaluation helpers: Toloka filename parsing, sampling, and metrics on a tiny fake result set."""

from __future__ import annotations

from pathlib import Path

import pytest

from eval.datasets.base import EvalItem, sample_items
from eval.datasets.toloka import iter_toloka, parse_toloka_filename
from eval.metrics import ItemResult, is_correct, per_digit_accuracy, summarize, worst_failures

# --- Toloka filename parsing ---


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("id_53_value_595_825.jpg", ("53", "595.825")),
        ("id_1011_value_567_0.jpg", ("1011", "567.0")),
        ("id_7_value_0065_47.JPG", ("7", "65.47")),
        ("id_1_value_13_116.jpeg", ("1", "13.116")),
    ],
)
def test_parse_toloka_ok(name: str, expected: tuple[str, str]) -> None:
    assert parse_toloka_filename(name) == expected


@pytest.mark.parametrize(
    "name",
    ["id_53_value_595.jpg", "53_595_825.jpg", "id_x_value_1_2.jpg", "id_1_value_1_2.txt", ""],
)
def test_parse_toloka_rejects(name: str) -> None:
    assert parse_toloka_filename(name) is None


def test_iter_toloka_logs_and_skips_bad_names(tmp_path: Path, caplog) -> None:
    (tmp_path / "id_1_value_10_5.jpg").write_bytes(b"x")
    (tmp_path / "weird_name.jpg").write_bytes(b"x")
    with caplog.at_level("WARNING", logger="saqi.eval"):
        items = list(iter_toloka(tmp_path))
    assert [it.true_reading for it in items] == ["10.5"]
    assert "weird_name.jpg" in caplog.text


# --- sampling ---


def _items(n: int) -> list[EvalItem]:
    return [
        EvalItem(Path(f"{i}.png"), str(i), {"item_id": f"{i:03d}", "tags": [f"g{i % 3}"]})
        for i in range(n)
    ]


def test_sampling_is_seeded() -> None:
    a = sample_items(_items(50), 10, seed=42)
    b = sample_items(list(reversed(_items(50))), 10, seed=42)  # input order must not matter
    assert [x.metadata["item_id"] for x in a] == [x.metadata["item_id"] for x in b]
    assert a != sample_items(_items(50), 10, seed=1)


def test_stratified_sampling_balances_groups() -> None:
    s = sample_items(_items(30), 9, seed=0, stratify=lambda it: it.metadata["tags"][0])
    groups = [it.metadata["tags"][0] for it in s]
    assert groups.count("g0") == groups.count("g1") == groups.count("g2") == 3


# --- metrics on a tiny fake result set ---


def _r(
    item: str, truth: str | None, pred: str | None, conf: float, retake: bool, **kw
) -> ItemResult:
    return ItemResult(
        dataset="fake",
        item_id=item,
        tags=kw.get("tags", ["clean"]),
        compare=kw.get("compare", "value"),
        truth=truth,
        expected_retake=truth is None,
        expected_not_a_meter=kw.get("nam", False),
        pred_value=None if pred is None or "?" in pred else float(pred),
        pred_raw=pred,
        confidence=conf,
        needs_retake=retake,
        issues=kw.get("issues", []),
        retake_reason=None,
        latency_s=2.0,
        cost_usd=0.01,
    )


FAKE = [
    _r("a", "595.825", "00595.825", 0.95, False),  # correct, accepted
    _r(
        "b", "12.5", "12.500", 0.90, False, tags=["rolling", "rolling_digit"]
    ),  # correct (trailing 0)
    _r("c", "100.0", "190.0", 0.92, False),  # WRONG and accepted -> confidently wrong
    _r("d", "33.1", "3?.1", 0.40, True),  # unreadable digit, retake -> safe miss
    _r("e", None, None, 0.30, True, tags=["occluded"]),  # correct retake
    _r("f", None, "123", 0.90, False, tags=["cropped"]),  # should have retaken -> confidently wrong
    _r("g", None, None, 0.90, True, tags=["not_a_meter"], nam=True, issues=["not_a_meter"]),
]


def test_is_correct_numeric_comparison() -> None:
    assert is_correct(FAKE[0]) and is_correct(FAKE[1]) and not is_correct(FAKE[2])


def test_per_digit_accuracy() -> None:
    assert per_digit_accuracy("00595.825", "595.825", "value") == 1.0
    assert per_digit_accuracy("190.0", "100.0", "value") == pytest.approx(3 / 4)
    assert per_digit_accuracy("01235", "01234", "digits") == pytest.approx(4 / 5)


def test_summary_numbers() -> None:
    s = summarize(FAKE)
    assert s["n"] == 7 and s["n_with_reading"] == 4
    assert s["exact_match_accuracy"] == pytest.approx(2 / 4)  # a, b of a,b,c,d
    assert s["accuracy_when_accepted"] == pytest.approx(2 / 3)  # a, b of a,b,c
    assert s["coverage"] == pytest.approx(3 / 4)
    assert s["confidently_wrong_n"] == 2  # c and f
    assert s["confidently_wrong_rate"] == pytest.approx(2 / 7)
    # c is off by 90 and f had no reading at all, so both stay beyond the tolerance
    assert s["confidently_wrong_beyond_last_digit_n"] == 2
    assert s["exact_or_last_digit_accuracy"] == pytest.approx(2 / 4)
    assert s["mean_abs_error"] == pytest.approx(90 / 3)  # errors 0, 0, 90 on accepted
    assert s["rolling_n"] == 1 and s["rolling_accuracy"] == 1.0
    # retake: expected {e,f,g}; flagged {d,e,g} -> TP=2 (e,g), FP=1 (d), FN=1 (f)
    assert s["retake_precision"] == pytest.approx(2 / 3)
    assert s["retake_recall"] == pytest.approx(2 / 3)
    assert s["not_a_meter_recall"] == 1.0
    assert s["total_cost_usd"] == pytest.approx(0.07)
    # per-digit over items with truth and a prediction: a=1, b=1, c=3/4, d=2/3 ("3?.1" vs "33.1")
    assert s["per_digit_accuracy"] == pytest.approx((1 + 1 + 3 / 4 + 2 / 3) / 4)


def test_worst_failures_order() -> None:
    w = worst_failures(FAKE, k=10)
    assert [f["item"] for f in w][:2] in (["c", "f"], ["f", "c"])  # dangerous ones first
    assert w[-1]["item"] == "d"


def test_last_digit_tolerance() -> None:
    from eval.metrics import last_digit_unit, within_one_last_digit

    assert last_digit_unit("26.262", "value") == pytest.approx(0.001)
    assert last_digit_unit("1315", "value") == 1.0
    assert within_one_last_digit(_r("x", "26.262", "00026.261", 0.9, False))  # rolling convention
    assert not within_one_last_digit(_r("x", "26.262", "00026.259", 0.9, False))
    assert not within_one_last_digit(_r("x", "1315.0", "01314", 0.9, False))  # 1 m3 off
    assert within_one_last_digit(_r("x", "01234", "01235", 0.9, False, compare="digits"))


def test_hangzhou_parser_on_readme_layout(tmp_path: Path, caplog) -> None:
    """Layout as described in the Dryad README. The real CSV has not been checked yet."""
    from eval.datasets.hangzhou import iter_hangzhou

    split = tmp_path / "recognition" / "recognition_5-digit" / "test"
    (split / "rec_img").mkdir(parents=True)
    for i in range(3):
        (split / "rec_img" / f"test{i}.jpg").write_bytes(b"x")
    (split / "rec_label.csv").write_text(
        "filename,label,half_word,blurry,dark\n"
        "test0.jpg,01234,0,0,0\n"
        "test1.jpg,98765,1,0,0\n"
        "test2.jpg,123,0,0,0\n",  # not 5 digits -> logged and skipped
        encoding="utf-8",
    )
    with caplog.at_level("WARNING", logger="saqi.eval"):
        items = list(iter_hangzhou(tmp_path))
    assert [it.true_reading for it in items] == ["01234", "98765"]
    assert "rolling_digit" in items[1].metadata["tags"]
    assert "rolling_digit" not in items[0].metadata["tags"]
    assert "not 5 digits" in caplog.text
