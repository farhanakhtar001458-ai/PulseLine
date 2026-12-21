"""Point and interval metrics.

The point metrics mirror ``evaluate()`` from the upstream trainer. Interval metrics were
added because upstream switched from a hard-coded ±15% band to quantile models — a band
that is never measured is indistinguishable from a guess, so every bundle now records the
empirical coverage of its own interval.
"""
from __future__ import annotations

import math

import numpy as np


def _arrays(y_true, y_pred) -> tuple[np.ndarray, np.ndarray]:
    actual = np.asarray(y_true, dtype=float)
    predicted = np.asarray(y_pred, dtype=float)
    if actual.shape != predicted.shape:
        raise ValueError("y_true and y_pred must have the same shape")
    if actual.size == 0:
        raise ValueError("metrics need at least one row")
    return actual, predicted


def point_metrics(y_true, y_pred) -> dict:
    actual, predicted = _arrays(y_true, y_pred)
    residual = actual - predicted
    mse = float(np.mean(residual**2))
    ss_res = float(np.sum(residual**2))
    ss_tot = float(np.sum((actual - actual.mean()) ** 2))
    non_zero = actual != 0
    mape = (
        float(np.mean(np.abs(residual[non_zero] / actual[non_zero])) * 100)
        if np.any(non_zero) else None
    )
    return {
        "mae": round(float(np.mean(np.abs(residual))), 2),
        "rmse": round(math.sqrt(mse), 2),
        "r2": round(1 - ss_res / ss_tot, 4) if ss_tot > 0 else None,
        "mape_percent": round(mape, 2) if mape is not None else None,
        "median_abs_error": round(float(np.median(np.abs(residual))), 2),
        "n_test": int(actual.size),
    }


def pinball_loss(y_true, quantile_pred, alpha: float) -> float:
    actual, predicted = _arrays(y_true, quantile_pred)
    delta = actual - predicted
    return float(np.mean(np.maximum(alpha * delta, (alpha - 1) * delta)))


def interval_metrics(y_true, lower, upper, *, alphas: tuple[float, float] = (0.1, 0.9)) -> dict:
    actual = np.asarray(y_true, dtype=float)
    low = np.asarray(lower, dtype=float)
    high = np.asarray(upper, dtype=float)
    if not (actual.shape == low.shape == high.shape):
        raise ValueError("interval arrays must share a shape")
    width = high - low
    inside = (actual >= low) & (actual <= high)
    target = alphas[1] - alphas[0]
    return {
        "nominal_coverage": round(target, 4),
        "coverage": round(float(inside.mean()), 4) if actual.size else None,
        "mean_width": round(float(width.mean()), 2) if actual.size else None,
        "pinball_lower": round(pinball_loss(actual, low, alphas[0]), 2) if actual.size else None,
        "pinball_upper": round(pinball_loss(actual, high, alphas[1]), 2) if actual.size else None,
        "n_test": int(actual.size),
    }
