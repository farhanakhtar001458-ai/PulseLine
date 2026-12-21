"""Explanations for a single estimate.

Two backends, never mixed up in the response:

* ``shap`` — ``CostExplainer`` ported from the upstream project (TreeExplainer for
  XGBoost/LightGBM/RandomForest, LinearExplainer for Ridge). SHAP is **not** a PulseLine
  dependency, so it only runs when the wheel is present.
* ``perturbation`` — when SHAP is unavailable, replace one feature at a time with the most
  typical training value and measure how much the estimate moves. It is model-agnostic,
  deterministic and cheap (11 extra predictions), and the API labels it as perturbation, not
  as SHAP, so nobody can mistake one for the other.
"""
from __future__ import annotations

import logging
from typing import Callable

import numpy as np

from app.ml.engine.feature_spec import FEATURE_GROUPS, FEATURE_LABELS, GROUP_LABELS
from app.ml.engine.registry import module_available

logger = logging.getLogger(__name__)

SHAP_METHOD = "shap"
PERTURBATION_METHOD = "one_at_a_time_perturbation"


class CostExplainer:
    """SHAP wrapper that also reports which backend it ended up using."""

    def __init__(self, model, feature_names: list[str]):
        self.feature_names = list(feature_names)
        self._explainer = None
        self.kind = "none"
        ok, reason = module_available("shap")
        if not ok:
            self.reason = f"shap not installed ({reason})"
            return
        try:
            import shap

            if any(hasattr(model, attr) for attr in ("get_booster", "booster_", "estimators_")):
                self._explainer = shap.TreeExplainer(model)
                self.kind = "shap_tree"
            elif hasattr(model, "coef_"):
                self._explainer = shap.LinearExplainer(model, np.zeros((1, len(self.feature_names))))
                self.kind = "shap_linear"
            else:
                self.reason = f"no SHAP explainer for {type(model).__name__}"
        except Exception as exc:  # pragma: no cover - environment dependent
            self.reason = f"{type(exc).__name__}: {exc}"
        self.reason = getattr(self, "reason", None)

    @property
    def available(self) -> bool:
        return self._explainer is not None

    def shap_values(self, X) -> np.ndarray | None:
        if not self.available:
            return None
        try:
            values = self._explainer.shap_values(X, check_additivity=False)
        except TypeError:  # LinearExplainer has no check_additivity
            values = self._explainer.shap_values(X)
        except Exception as exc:  # pragma: no cover
            logger.warning("SHAP failed: %s", exc)
            return None
        if isinstance(values, list):
            values = values[0]
        return np.asarray(values)

    def top_features(self, X, k: int = 5) -> list[dict] | None:
        values = self.shap_values(X)
        if values is None:
            return None
        row = values[0] if values.ndim > 1 else values
        items = [
            {
                "feature": name,
                "label": FEATURE_LABELS.get(name, name),
                "group": FEATURE_GROUPS.get(name, "other"),
                "impact_inr": round(float(value), 2),
                "direction": "increases" if float(value) >= 0 else "decreases",
            }
            for name, value in zip(self.feature_names, row)
        ]
        return _top(items, k)

    def global_importance(self, X) -> list[dict] | None:
        values = self.shap_values(X)
        if values is None:
            return None
        importance = np.abs(values).mean(axis=0)
        items = [
            {"feature": name, "label": FEATURE_LABELS.get(name, name),
             "importance": round(float(value), 2)}
            for name, value in zip(self.feature_names, importance)
        ]
        return sorted(items, key=lambda item: -item["importance"])


def _top(items: list[dict], k: int) -> list[dict]:
    ranked = sorted(items, key=lambda item: -abs(item["impact_inr"]))[:k]
    return [item for item in ranked if abs(item["impact_inr"]) > 0]


def perturbation_attribution(
    predict: Callable[[np.ndarray], np.ndarray],
    encoder,
    row: dict,
    *,
    k: int = 5,
) -> dict:
    """Model-agnostic attribution: what happens if each feature reverts to 'typical'."""
    base_vector = encoder.transform([row])
    base_value = float(predict(base_vector)[0])
    reference = encoder.reference_row(row)

    items: list[dict] = []
    for name in encoder.feature_names_out:
        current = row.get(name)
        typical = reference.get(name)
        if current == typical:
            continue
        changed = dict(row)
        changed[name] = typical
        moved = float(predict(encoder.transform([changed]))[0])
        impact = base_value - moved
        items.append(
            {
                "feature": name,
                "label": FEATURE_LABELS.get(name, name),
                "group": FEATURE_GROUPS.get(name, "other"),
                "value": _jsonable(current),
                "typical_value": _jsonable(typical),
                "impact_inr": round(impact, 2),
                "direction": "increases" if impact >= 0 else "decreases",
            }
        )
    return {
        "method": PERTURBATION_METHOD,
        "base_value": round(base_value, 2),
        "features": _top(items, k= max(k * 2, 8)),
        "note": ("Each feature was reset to its typical training value; the change in the "
                 "estimate is reported. This is not a SHAP value."),
    }


def group_contributions(features: list[dict]) -> list[dict]:
    """Summarise attributions by feature group for a one-line explanation."""
    totals: dict[str, float] = {}
    for item in features:
        totals[item["group"]] = totals.get(item["group"], 0.0) + item["impact_inr"]
    ranked = sorted(totals.items(), key=lambda kv: -abs(kv[1]))
    return [
        {"group": group, "label": GROUP_LABELS.get(group, group), "impact_inr": round(value, 2),
         "direction": "increases" if value >= 0 else "decreases"}
        for group, value in ranked
    ]


def _jsonable(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
