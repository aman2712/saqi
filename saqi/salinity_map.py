"""Groundwater salinity map: Gaussian-process regression on log(EC).

Model: log(EC) ~ GP(constant mean, C * Matern(nu=1.5) + White), on WGS84 coordinates projected
to metres (UTM zone 40N, EPSG:32640, which covers Abu Dhabi). Hyperparameters are fitted by
maximum marginal likelihood. Predictions are back-transformed: the median EC is
exp(mean), and the 90 % prediction interval is exp(mean +/- 1.645 * sd). The sd includes
the white-noise term, so the interval is for a NEW well measurement, not only the smooth
field.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pyproj import Transformer
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel

PROJECTED_CRS = "EPSG:32640"
Z90 = 1.6448536269514722  # two-sided 90 % normal quantile

_to_utm = Transformer.from_crs("EPSG:4326", PROJECTED_CRS, always_xy=True)


def project(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """(lat, lon) degrees -> (n, 2) array of UTM 40N metres (x, y)."""
    x, y = _to_utm.transform(np.asarray(lon, float), np.asarray(lat, float))
    return np.column_stack([x, y])


def default_kernel() -> ConstantKernel:
    return ConstantKernel(1.0, (1e-2, 1e2)) * Matern(
        length_scale=20_000.0, length_scale_bounds=(1_000.0, 300_000.0), nu=1.5
    ) + WhiteKernel(noise_level=0.1, noise_level_bounds=(1e-4, 5.0))


@dataclass
class Prediction:
    ec_median: np.ndarray  # dS/m
    ec_lo90: np.ndarray
    ec_hi90: np.ndarray
    log_mean: np.ndarray
    log_sd: np.ndarray


class SalinityMap:
    """Fit on wells (lat, lon, EC in dS/m); predict EC with uncertainty anywhere."""

    def __init__(self, n_restarts: int = 3, random_state: int = 0) -> None:
        self.n_restarts = n_restarts
        self.random_state = random_state
        self.gp: GaussianProcessRegressor | None = None

    def fit(self, lat: np.ndarray, lon: np.ndarray, ec_dsm: np.ndarray) -> SalinityMap:
        ec = np.asarray(ec_dsm, float)
        if np.any(ec <= 0):
            raise ValueError("EC must be positive to take its log")
        self.gp = GaussianProcessRegressor(
            kernel=default_kernel(),
            normalize_y=True,
            n_restarts_optimizer=self.n_restarts,
            random_state=self.random_state,
        )
        self.gp.fit(project(lat, lon), np.log(ec))
        return self

    def predict(self, lat: np.ndarray, lon: np.ndarray) -> Prediction:
        if self.gp is None:
            raise RuntimeError("fit() first")
        mu, sd = self.gp.predict(project(lat, lon), return_std=True)
        return Prediction(
            ec_median=np.exp(mu),
            ec_lo90=np.exp(mu - Z90 * sd),
            ec_hi90=np.exp(mu + Z90 * sd),
            log_mean=mu,
            log_sd=sd,
        )

    @property
    def kernel_description(self) -> str:
        return str(self.gp.kernel_) if self.gp is not None else "(not fitted)"


def salinity_class(ec_dsm: float) -> str:
    """FAO-29 Table 1 guideline classes for irrigation water (degree of restriction on use).

    ECw < 0.7 none; 0.7-3.0 slight to moderate; > 3.0 severe.
    """
    if ec_dsm < 0.7:
        return "none"
    if ec_dsm <= 3.0:
        return "slight_to_moderate"
    return "severe"
