"""Salinity: leaching requirement and expected yield (FAO-29, Ayers & Westcot 1985).

All EC values are in dS/m. ECw = irrigation (well) water, ECe = soil saturation extract.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from saqi.config import LeachingMethod, SaltTolerance

LeachingStatus = Literal["ok", "too_saline", "unknown_tolerance"]


class LeachingResult(BaseModel):
    status: LeachingStatus
    lr: float | None
    method: LeachingMethod
    formula: str
    message: str


def leaching_requirement(ecw: float, tol: SaltTolerance, method: LeachingMethod) -> LeachingResult:
    """Fraction of applied water that must drain below the root zone to keep salt in check.

    surface:        LR = ECw / (5*ECe_threshold - ECw)      FAO-29 eq. (9)
    high_frequency: LR = ECw / (2*ECe_max)                  drip / high-frequency irrigation;
                    ECe_max = threshold + 100/slope         see docs/assumptions.md for the source.
    """
    if ecw < 0:
        raise ValueError("ECw cannot be negative")
    if not tol.known:
        return LeachingResult(
            status="unknown_tolerance",
            lr=None,
            method=method,
            formula="n/a",
            message="No salt tolerance data for this crop; no salt-flushing water added.",
        )
    assert tol.threshold_ece is not None and tol.slope is not None
    if method == "surface":
        formula = "LR = ECw / (5*ECe_threshold - ECw)"
        denominator = 5 * tol.threshold_ece - ecw
    else:
        formula = "LR = ECw / (2*ECe_max), ECe_max = threshold + 100/slope"
        denominator = 2 * (tol.threshold_ece + 100.0 / tol.slope)

    if denominator <= 0 or ecw / denominator >= 1:
        return LeachingResult(
            status="too_saline",
            lr=None,
            method=method,
            formula=formula,
            message="Water too saline for this crop: no amount of extra water can flush the salt.",
        )
    lr = ecw / denominator
    return LeachingResult(
        status="ok",
        lr=lr,
        method=method,
        formula=formula,
        message=f"{lr:.1%} of the applied water is needed to flush salt below the roots.",
    )


def expected_yield_percent(ece: float, tol: SaltTolerance) -> float | None:
    """Relative yield (%) at soil salinity ECe: Y = 100 - b*(ECe - a), clamped to 0..100.

    FAO-29 eq. (10), after Maas & Hoffman (1977). Returns None if tolerance is unknown.
    """
    if not tol.known:
        return None
    assert tol.threshold_ece is not None and tol.slope is not None
    y = 100.0 - tol.slope * (ece - tol.threshold_ece)
    return max(0.0, min(100.0, y))


def ece_from_ecw(ecw: float, factor: float) -> float:
    """Estimated long-run soil salinity (FAO-29: ECe = 1.5*ECw at a 15-20 % leaching fraction)."""
    return factor * ecw
