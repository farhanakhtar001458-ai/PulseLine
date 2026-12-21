"""Prediction intervals.

Upstream fitted two XGBoost quantile models (q10/q90) and, in its serving layer, replaced
them with a flat ``predicted ± 15%``. We keep the quantile step but make the fallback an
honest, measured one: when a quantile model cannot be fitted (tiny sample, missing wheel),
the interval is built from the empirical distribution of *held-out residuals* and labelled
as such. The width therefore reflects how wrong this model actually was, not a constant.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.ml.engine.registry import module_available

LOWER_ALPHA = 0.1
UPPER_ALPHA = 0.9
MIN_ROWS_FOR_QUANTILES = 40


@dataclass
class IntervalModel:
    source: str
    lower_model: object | None = None
    upper_model: object | None = None
    residual_quantiles: dict[str, float] = field(default_factory=dict)
    nominal_coverage: float = UPPER_ALPHA - LOWER_ALPHA

    @property
    def available(self) -> bool:
        return self.lower_model is not None or bool(self.residual_quantiles)

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "nominal_coverage": self.nominal_coverage,
            "residual_quantiles": dict(self.residual_quantiles),
            "has_quantile_models": self.lower_model is not None,
        }


def _quantile_regressor(alpha: float, random_state: int):
    """XGBoost quantile regressor when available, else sklearn gradient boosting."""
    ok, _ = module_available("xgboost")
    if ok:
        from xgboost import XGBRegressor

        return XGBRegressor(
            objective="reg:quantileerror",
            quantile_alpha=alpha,
            n_estimators=200,
            learning_rate=0.08,
            max_depth=3,
            subsample=0.9,
            colsample_bytree=0.9,
            tree_method="hist",
            random_state=random_state,
            verbosity=0,
        )
    from sklearn.ensemble import GradientBoostingRegressor

    return GradientBoostingRegressor(loss="quantile", alpha=alpha, random_state=random_state)


def residual_quantiles(y_true, y_pred, *, lower_alpha: float = LOWER_ALPHA,
                       upper_alpha: float = UPPER_ALPHA) -> dict[str, float]:
    residuals = np.asarray(y_true, dtype=float) - np.asarray(y_pred, dtype=float)
    return {
        "lower": round(float(np.quantile(residuals, lower_alpha)), 2),
        "upper": round(float(np.quantile(residuals, upper_alpha)), 2),
    }


def fit_interval_models(X, y, *, random_state: int = 42,
                        residual_from: tuple | None = None) -> IntervalModel:
    """Fit q10/q90 models when the sample allows, otherwise a residual-quantile band."""
    values = np.asarray(y, dtype=float)
    if values.size >= MIN_ROWS_FOR_QUANTILES:
        try:
            lower = _quantile_regressor(LOWER_ALPHA, random_state).fit(X, values)
            upper = _quantile_regressor(UPPER_ALPHA, random_state).fit(X, values)
            return IntervalModel(source="quantile_xgboost_or_gbr", lower_model=lower,
                                 upper_model=upper)
        except Exception:  # pragma: no cover - environment dependent
            pass
    if residual_from is not None:
        y_true, y_pred = residual_from
        return IntervalModel(source="residual_quantile", residual_quantiles=residual_quantiles(y_true, y_pred))
    if values.size >= 2:
        spread = residual_quantiles(values, np.full_like(values, float(np.median(values))))
        return IntervalModel(source="target_quantile_fallback", residual_quantiles=spread)
    return IntervalModel(source="unavailable")


def predict_interval(model: IntervalModel, X, point_prediction) -> tuple[np.ndarray, np.ndarray]:
    """Return (lower, upper) clipped so that lower <= point <= upper and both are >= 0."""
    point = np.asarray(point_prediction, dtype=float).reshape(-1)
    if model.lower_model is not None and model.upper_model is not None:
        lower = np.asarray(model.lower_model.predict(X), dtype=float).reshape(-1)
        upper = np.asarray(model.upper_model.predict(X), dtype=float).reshape(-1)
    else:
        low_delta = model.residual_quantiles.get("lower", 0.0)
        high_delta = model.residual_quantiles.get("upper", 0.0)
        lower = point + low_delta
        upper = point + high_delta
    lower = np.minimum(lower, point)
    upper = np.maximum(upper, point)
    return np.clip(lower, 0.0, None), np.clip(upper, 0.0, None)
