"""Forward Validation & Statistical Drift Gate.

Implements:
- Minimum Track Record Length (MinTRL) per Bailey & Lopez de Prado (2012)
  with Lo (2002) autocorrelation-adjusted Sharpe ratio.
- White's Reality Check (2000) & Hansen's Superior Predictive Ability (SPA, 2005)
  stationary bootstrap p-values for multiple-testing protection.
"""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Dict, Sequence
import numpy as np


def compute_mintrl(
    returns: Sequence[float],
    benchmark_sr: float = 0.0,
    confidence_level: float = 0.95,
    periods_per_year: float = 252.0,
    max_lag: int = 5,
) -> Dict[str, float | int | str]:
    """Computes Minimum Track Record Length (in periods & years) and Lo (2002) Sharpe."""
    arr = np.asarray(returns, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n < 10:
        return {
            "status": "INSUFFICIENT_SAMPLE",
            "n_periods": n,
            "sharpe_iid": 0.0,
            "sharpe_lo": 0.0,
            "mintrl_periods": float("inf"),
            "mintrl_years": float("inf"),
        }

    mean_r = float(np.mean(arr))
    std_r = float(np.std(arr, ddof=1))
    if std_r <= 1e-12:
        return {
            "status": "ZERO_VARIANCE",
            "n_periods": n,
            "sharpe_iid": 0.0,
            "sharpe_lo": 0.0,
            "mintrl_periods": float("inf"),
            "mintrl_years": float("inf"),
        }

    sr_period = mean_r / std_r
    sr_iid_ann = sr_period * math.sqrt(periods_per_year)

    q = min(max_lag, max(1, n // 4))
    centered = arr - mean_r
    denom = float(np.dot(centered, centered))
    autocorr_sum = 0.0
    if denom > 1e-15:
        for k in range(1, q + 1):
            rho_k = float(np.dot(centered[k:], centered[:-k]) / denom)
            autocorr_sum += (1.0 - k / (q + 1.0)) * rho_k
    lo_var_mult = max(0.25, 1.0 + 2.0 * autocorr_sum)
    sr_lo_ann = sr_iid_ann / math.sqrt(lo_var_mult)
    sr_lo_period = sr_period / math.sqrt(lo_var_mult)

    z_scores = centered / std_r
    skew = float(np.mean(z_scores ** 3))
    kurt = float(np.mean(z_scores ** 4))

    bench_period = benchmark_sr / math.sqrt(periods_per_year)
    edge = sr_lo_period - bench_period
    if edge <= 1e-9:
        return {
            "status": "NON_POSITIVE_EDGE",
            "n_periods": n,
            "sharpe_iid": round(sr_iid_ann, 4),
            "sharpe_lo": round(sr_lo_ann, 4),
            "mintrl_periods": float("inf"),
            "mintrl_years": float("inf"),
        }

    z_alpha = float(NormalDist().inv_cdf(confidence_level))
    non_normality = max(0.25, 1.0 - skew * sr_lo_period + ((kurt - 1.0) / 4.0) * (sr_lo_period ** 2))
    mintrl_p = 1.0 + non_normality * ((z_alpha / edge) ** 2)
    status = "CONFIRMED" if n >= mintrl_p else "INSUFFICIENT_SAMPLE"
    return {
        "status": status,
        "n_periods": n,
        "sharpe_iid": round(sr_iid_ann, 4),
        "sharpe_lo": round(sr_lo_ann, 4),
        "mintrl_periods": round(float(mintrl_p), 1),
        "mintrl_years": round(float(mintrl_p / periods_per_year), 2),
    }


def compute_wrc_hansen_spa(
    strategy_returns_matrix: np.ndarray,
    n_bootstrap: int = 500,
    avg_block_len: float = 5.0,
    seed: int = 42,
) -> Dict[str, float]:
    """Computes White's Reality Check (2000) & Hansen SPA (2005) consistent p-value."""
    mat = np.asarray(strategy_returns_matrix, dtype=float)
    if mat.ndim == 1:
        mat = mat[:, None]
    t_len, m_models = mat.shape
    if t_len < 10 or m_models < 1:
        return {"wrc_p_value": 1.0, "hansen_spa_p_value": 1.0, "best_t_stat": 0.0}

    means = np.mean(mat, axis=0)
    stds = np.std(mat, axis=0, ddof=1)
    stds = np.where(stds > 1e-12, stds, 1e-12)
    t_obs = float(np.max(math.sqrt(t_len) * means / stds))

    threshold = -math.sqrt(2.0 * math.log(max(2.0, math.log(max(3, t_len)))))
    recenter_spa = np.where(math.sqrt(t_len) * means / stds >= threshold, means, 0.0)
    centered_wrc = mat - means[None, :]
    centered_spa = mat - recenter_spa[None, :]

    rng = np.random.default_rng(seed)
    p_geom = 1.0 / max(1.0, float(avg_block_len))
    wrc_exceed = 0
    spa_exceed = 0

    for _ in range(n_bootstrap):
        idx = np.empty(t_len, dtype=int)
        idx[0] = int(rng.integers(0, t_len))
        jumps = rng.random(t_len) < p_geom
        rand_starts = rng.integers(0, t_len, size=t_len)
        for i in range(1, t_len):
            idx[i] = int(rand_starts[i]) if jumps[i] else (idx[i - 1] + 1) % t_len

        b_wrc = centered_wrc[idx]
        b_spa = centered_spa[idx]
        stat_wrc = float(np.max(math.sqrt(t_len) * np.mean(b_wrc, axis=0) / stds))
        stat_spa = float(np.max(math.sqrt(t_len) * np.mean(b_spa, axis=0) / stds))
        if stat_wrc >= t_obs:
            wrc_exceed += 1
        if stat_spa >= t_obs:
            spa_exceed += 1

    return {
        "wrc_p_value": round((wrc_exceed + 1) / (n_bootstrap + 1), 4),
        "hansen_spa_p_value": round((spa_exceed + 1) / (n_bootstrap + 1), 4),
        "best_t_stat": round(t_obs, 4),
    }
