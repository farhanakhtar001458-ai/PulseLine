"""Model zoo.

Adapted from ``src/models/traditional.py`` in the referenced upstream repository:
a name -> regressor factory with tested defaults, plus a hyper-parameter space that can be
handed to Optuna later. Optuna, MLflow and torch are deliberately *not* pulled in — the
engine has to run inside the existing FastAPI image, whose pins do not include them.

Every algorithm except ``median_baseline`` is optional: if the wheel is absent the zoo
reports it as unavailable instead of failing at import time. ``xgboost`` is pinned in
``backend/requirements.txt``; ``lightgbm`` is a soft dependency.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

RANDOM_STATE = 42
MEDIAN_BASELINE = "median_baseline"


@dataclass(frozen=True)
class ModelSpec:
    name: str
    label: str
    requires: tuple[str, ...]
    params: Callable[[int], dict[str, Any]]
    builder: str  # "sklearn" | "xgboost" | "lightgbm" | "baseline"
    notes: str = ""
    uses_intervals: bool = True
    aliases: tuple[str, ...] = field(default_factory=tuple)


def _ridge_params(random_state: int) -> dict[str, Any]:
    return {"alpha": 1.0}


def _forest_params(random_state: int) -> dict[str, Any]:
    return {
        "n_estimators": 300,
        "min_samples_leaf": 4,
        "n_jobs": -1,
        "random_state": random_state,
    }


def _xgboost_params(random_state: int) -> dict[str, Any]:
    return {
        "n_estimators": 300,
        "learning_rate": 0.05,
        "max_depth": 4,
        "subsample": 0.9,
        "colsample_bytree": 0.9,
        "tree_method": "hist",
        "random_state": random_state,
        "verbosity": 0,
    }


def _lightgbm_params(random_state: int) -> dict[str, Any]:
    return {
        "n_estimators": 300,
        "learning_rate": 0.05,
        "num_leaves": 63,
        "colsample_bytree": 0.9,
        "n_jobs": -1,
        "random_state": random_state,
        "verbose": -1,
    }


MODEL_SPECS: dict[str, ModelSpec] = {
    "ridge": ModelSpec(
        name="ridge", label="Ridge regression", requires=("sklearn",), params=_ridge_params,
        builder="sklearn", notes="Linear baseline; only useful as a floor for the tree models."
    ),
    "random_forest": ModelSpec(
        name="random_forest", label="Random forest", requires=("sklearn",), params=_forest_params,
        builder="sklearn", aliases=("rf", "forest"),
    ),
    "xgboost": ModelSpec(
        name="xgboost", label="XGBoost", requires=("xgboost",), params=_xgboost_params,
        builder="xgboost", aliases=("xgb",),
        notes="Primary engine: pinned in requirements and supports quantile intervals.",
    ),
    "lightgbm": ModelSpec(
        name="lightgbm", label="LightGBM", requires=("lightgbm",), params=_lightgbm_params,
        builder="lightgbm", aliases=("lgbm",),
        notes="Optional soft dependency; skipped when the wheel is absent.",
    ),
    MEDIAN_BASELINE: ModelSpec(
        name=MEDIAN_BASELINE, label="Median by procedure (transparent baseline)",
        requires=(), params=lambda random_state: {}, builder="baseline",
        notes="No fitting: the per-procedure median of verified records. Always available, "
              "so an 'insufficient data' answer never has to invent a model.",
        uses_intervals=False,
    ),
}

DEFAULT_MODEL_ORDER = ("median_baseline", "ridge", "random_forest", "xgboost", "lightgbm")
TREE_MODELS = ("random_forest", "xgboost", "lightgbm")


def resolve_name(name: str | None) -> str:
    """Canonical model name, accepting the short aliases."""
    token = (name or "").strip().lower()
    if not token:
        raise ValueError("model name is required")
    if token in MODEL_SPECS:
        return token
    for spec in MODEL_SPECS.values():
        if token in spec.aliases:
            return spec.name
    raise ValueError(f"unknown model '{name}'; choose from {sorted(MODEL_SPECS)}")


def module_available(module: str) -> tuple[bool, str | None]:
    if not module:
        return True, None
    try:
        __import__(module)
        return True, None
    except Exception as exc:  # pragma: no cover - depends on the environment
        return False, type(exc).__name__


def availability() -> dict[str, dict[str, Any]]:
    report: dict[str, dict[str, Any]] = {}
    for name in DEFAULT_MODEL_ORDER:
        spec = MODEL_SPECS[name]
        ok, reason = True, None
        for module in spec.requires:
            ok, reason = module_available(module)
            if not ok:
                break
        report[name] = {
            "label": spec.label,
            "available": ok,
            "requires": list(spec.requires),
            "reason": reason,
            "notes": spec.notes,
            "supports_intervals": spec.uses_intervals,
        }
    return report


def available_models() -> list[str]:
    return [name for name, info in availability().items() if info["available"]]


def build_model(name: str, params: dict[str, Any] | None = None, random_state: int = RANDOM_STATE):
    """Return an unfitted estimator for ``name``. Raises for the median baseline."""
    canonical = resolve_name(name)
    spec = MODEL_SPECS[canonical]
    if spec.builder == "baseline":
        raise ValueError("median_baseline is computed from the training rows, not fitted")
    for module in spec.requires:
        ok, reason = module_available(module)
        if not ok:
            raise RuntimeError(f"model '{canonical}' needs '{module}' ({reason})")
    resolved = dict(spec.params(random_state))
    resolved.update(params or {})
    if canonical == "xgboost":
        from xgboost import XGBRegressor

        return XGBRegressor(**resolved)
    if canonical == "lightgbm":
        from lightgbm import LGBMRegressor

        return LGBMRegressor(**resolved)
    if canonical == "random_forest":
        from sklearn.ensemble import RandomForestRegressor

        return RandomForestRegressor(**resolved)
    if canonical == "ridge":
        from sklearn.linear_model import Ridge

        return Ridge(**resolved)
    raise ValueError(f"no builder for '{canonical}'")  # pragma: no cover


def optuna_space(name: str, trial: Any) -> dict[str, Any]:
    """Hyper-parameter search space, kept for a future tuning run (Optuna optional)."""
    canonical = resolve_name(name)
    if canonical == "ridge":
        return {"alpha": trial.suggest_float("alpha", 1e-3, 1e3, log=True)}
    if canonical == "random_forest":
        return {
            "n_estimators": trial.suggest_int("n_estimators", 100, 500),
            "max_depth": trial.suggest_int("max_depth", 4, 20),
            "min_samples_leaf": trial.suggest_int("min_samples_leaf", 1, 10),
            "n_jobs": -1,
        }
    if canonical in ("xgboost", "lightgbm"):
        return {
            "n_estimators": trial.suggest_int("n_estimators", 200, 800),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.3, log=True),
            "max_depth" if canonical == "xgboost" else "num_leaves":
                trial.suggest_int("depth_or_leaves", 3, 127),
        }
    raise ValueError(f"no search space for '{canonical}'")
