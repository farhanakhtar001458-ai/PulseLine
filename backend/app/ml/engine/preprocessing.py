"""Deterministic feature encoder for the cost model.

Shape of the upstream idea (``src/data/preprocessor.py`` in the referenced repository):
impute the numeric columns with the median, impute categorical columns with the most
frequent value, then ordinal-encode with an explicit unknown bucket, and persist the whole
transformer next to the model so serving cannot drift from training.

Why a hand-written encoder instead of ``ColumnTransformer`` + pandas: pandas is not a
PulseLine backend dependency, tree models do not need one-hot expansion, and ordinal
encoding keeps one column per named feature so SHAP / perturbation output can be mapped
back to a feature a patient can read. Ridge (the linear baseline) gets standardised
numerics, which is what it needs; the tree models are scale invariant.
"""
from __future__ import annotations

import math

import numpy as np

from app.ml.engine.feature_spec import ALL_FEATURES, CATEGORICAL_FEATURES, NUMERIC_FEATURES

UNKNOWN_TOKEN = "unknown"
MAX_CATEGORIES = 250
NAN = float("nan")


def _is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def _as_float(value) -> float:
    if _is_missing(value):
        return NAN
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return NAN


def _as_category(value) -> str:
    if _is_missing(value):
        return UNKNOWN_TOKEN
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


class FeatureEncoder:
    """Impute + ordinal-encode + standardise. ``fit``/``transform`` take row dicts."""

    def __init__(self, categorical: list[str] | None = None, numeric: list[str] | None = None):
        self.categorical = list(categorical or CATEGORICAL_FEATURES)
        self.numeric = list(numeric or NUMERIC_FEATURES)
        self.feature_names_out = self.categorical + self.numeric
        self.vocab: dict[str, list[str]] = {}
        self.categorical_modes: dict[str, str] = {}
        self.numeric_medians: dict[str, float] = {}
        self.numeric_means: dict[str, float] = {}
        self.numeric_stds: dict[str, float] = {}

    # ── fitting ──────────────────────────────────────────────────────────────
    def fit(self, rows: list[dict]) -> "FeatureEncoder":
        if not rows:
            raise ValueError("cannot fit an encoder on zero rows")
        for name in self.categorical:
            counts: dict[str, int] = {}
            for row in rows:
                token = _as_category(row.get(name))
                counts[token] = counts.get(token, 0) + 1
            ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_CATEGORIES]
            self.categorical_modes[name] = ranked[0][0]
            values = sorted(token for token, _ in ranked)
            if UNKNOWN_TOKEN not in values:
                values.append(UNKNOWN_TOKEN)
            self.vocab[name] = values

        for name in self.numeric:
            column = np.array([_as_float(row.get(name)) for row in rows], dtype=float)
            finite = column[np.isfinite(column)]
            median = float(np.median(finite)) if finite.size else 0.0
            self.numeric_medians[name] = median
            filled = np.where(np.isfinite(column), column, median)
            mean = float(filled.mean())
            std = float(filled.std())
            self.numeric_means[name] = mean
            self.numeric_stds[name] = std if std > 1e-12 else 1.0
        return self

    # ── transforming ─────────────────────────────────────────────────────────
    def _encode_row(self, row: dict) -> list[float]:
        vector: list[float] = []
        for name in self.categorical:
            vocab = self.vocab.get(name, [UNKNOWN_TOKEN])
            try:
                vector.append(float(vocab.index(_as_category(row.get(name)))))
            except ValueError:  # unseen category -> explicit unknown bucket
                unknown = vocab.index(UNKNOWN_TOKEN) if UNKNOWN_TOKEN in vocab else -1
                vector.append(float(unknown))
        for name in self.numeric:
            value = _as_float(row.get(name))
            median = self.numeric_medians.get(name, 0.0)
            if not math.isfinite(value):
                value = median
            mean = self.numeric_means.get(name, 0.0)
            std = self.numeric_stds.get(name, 1.0)
            vector.append((value - mean) / std)
        return vector

    def transform(self, rows: list[dict]) -> np.ndarray:
        if not self.vocab:
            raise RuntimeError("encoder is not fitted")
        return np.asarray([self._encode_row(row) for row in rows], dtype=float)

    def fit_transform(self, rows: list[dict]) -> np.ndarray:
        return self.fit(rows).transform(rows)

    # ── reporting ────────────────────────────────────────────────────────────
    def reference_row(self, row: dict) -> dict:
        """The same row with every feature reset to its most typical training value.

        Used by the perturbation explanation: comparing the real row against the typical
        row shows which features moved this estimate, without claiming SHAP values.
        """
        reference = dict(row)
        for name in self.categorical:
            reference[name] = self.categorical_modes.get(name, UNKNOWN_TOKEN)
        for name in self.numeric:
            reference[name] = self.numeric_medians.get(name, 0.0)
        return reference

    def encoded(self, row: dict) -> dict[str, float]:
        return dict(zip(self.feature_names_out, self._encode_row(row)))

    def to_dict(self) -> dict:
        return {
            "categorical": self.categorical,
            "numeric": self.numeric,
            "feature_names_out": self.feature_names_out,
            "vocab": {k: list(v) for k, v in self.vocab.items()},
            "categorical_modes": dict(self.categorical_modes),
            "numeric_medians": dict(self.numeric_medians),
            "numeric_means": dict(self.numeric_means),
            "numeric_stds": dict(self.numeric_stds),
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "FeatureEncoder":
        encoder = cls(payload["categorical"], payload["numeric"])
        encoder.vocab = {k: list(v) for k, v in payload["vocab"].items()}
        encoder.categorical_modes = dict(payload.get("categorical_modes", {}))
        encoder.numeric_medians = dict(payload["numeric_medians"])
        encoder.numeric_means = dict(payload["numeric_means"])
        encoder.numeric_stds = dict(payload["numeric_stds"])
        encoder.feature_names_out = list(payload.get("feature_names_out", encoder.feature_names_out))
        if encoder.feature_names_out != encoder.categorical + encoder.numeric:
            raise ValueError("encoder feature order does not match its column groups")
        return encoder


def build_encoder() -> FeatureEncoder:
    return FeatureEncoder()


def feature_names() -> list[str]:
    return list(ALL_FEATURES)
