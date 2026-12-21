"""Ordered feature contract for the INR cost model.

The single source of truth stays ``app.ml.features`` — that module already builds the
training rows used by the governed pipeline. This module re-exports its column order and
adds the metadata the engine needs (groups for explanations, leakage guards, currency).

Keeping one definition matters: an estimator that trains on one column order and predicts
on another silently produces wrong prices, so ``tests/test_cost_engine_features.py``
asserts that the two lists are identical.
"""
from __future__ import annotations

from app.ml.features import CATEGORICAL as _CATEGORICAL
from app.ml.features import NUMERIC as _NUMERIC

FEATURE_VERSION = "pulse-inr-features-v1"
CURRENCY = "INR"
TARGET = "effective_price_inr"

CATEGORICAL_FEATURES: list[str] = list(_CATEGORICAL)
NUMERIC_FEATURES: list[str] = list(_NUMERIC)
ALL_FEATURES: list[str] = CATEGORICAL_FEATURES + NUMERIC_FEATURES

# Human-readable labels for API responses.
FEATURE_LABELS = {
    "service_category": "Procedure category",
    "body_part": "Body part",
    "protocol": "Protocol / variant",
    "provider_type": "Facility type",
    "provider_category": "Ownership",
    "source_type": "Source type",
    "verification_status": "Verification tier",
    "contrast": "Contrast used",
    "is_official": "Official provider source",
    "days_since_verified": "Days since verification",
    "price_discount_ratio": "Discount ratio",
}

# Used to group SHAP / perturbation contributions into phrases a patient understands.
FEATURE_GROUPS = {
    "service_category": "procedure",
    "body_part": "procedure",
    "protocol": "procedure",
    "contrast": "procedure",
    "provider_type": "facility",
    "provider_category": "facility",
    "source_type": "provenance",
    "verification_status": "provenance",
    "is_official": "provenance",
    "days_since_verified": "freshness",
    "price_discount_ratio": "pricing",
}

GROUP_LABELS = {
    "procedure": "procedure / protocol",
    "facility": "facility type",
    "provenance": "source & verification",
    "freshness": "data freshness",
    "pricing": "discount structure",
}

# Any of these appearing in a feature row would mean the target leaked into the inputs.
LEAKAGE_COLUMNS = frozenset(
    {
        "effective_price_inr",
        "target",
        "standard_price",
        "discounted_price",
        "price",
        "amount",
        "total_cost",
        "expected",
        "minimum",
        "maximum",
        "modelled_amount",
    }
)


class FeatureLeakageError(ValueError):
    """Raised when a feature row carries the target or a price column."""


def validate_row(row: dict) -> None:
    leaked = LEAKAGE_COLUMNS.intersection(row)
    if leaked:
        raise FeatureLeakageError(f"target leakage: {sorted(leaked)} present in feature row")


def validate_rows(rows: list[dict]) -> None:
    for row in rows:
        validate_row(row)


def row_vector(row: dict) -> list:
    """Ordered values for one row; missing values stay ``None`` for the encoder."""
    validate_row(row)
    return [row.get(name) for name in ALL_FEATURES]


def matrix(rows: list[dict]) -> list[list]:
    validate_rows(rows)
    return [[row.get(name) for name in ALL_FEATURES] for row in rows]


def describe() -> dict:
    """Feature schema for the API / docs, so clients can see what the model reads."""
    return {
        "feature_version": FEATURE_VERSION,
        "currency": CURRENCY,
        "target": TARGET,
        "categorical_features": CATEGORICAL_FEATURES,
        "numeric_features": NUMERIC_FEATURES,
        "groups": FEATURE_GROUPS,
        "labels": FEATURE_LABELS,
        "leakage_guard": sorted(LEAKAGE_COLUMNS),
    }


def typical_feature_row(service, providers: dict, records: list[dict], *,
                        today=None) -> dict:
    """Feature row describing a procedure as its *typical* attributable provider.

    Used only when a fitted model is actually served: the row carries no price, only the
    procedure's own metadata plus the modal facility/source attributes of its records. The
    row is validated against the leakage guard before it can reach a model.
    """
    import statistics
    from collections import Counter
    from datetime import date, datetime

    today = today or date.today()
    provider_rows = [providers.get(rec.get("provider_id")) for rec in records]
    provider_rows = [p for p in provider_rows if p]

    def modal(values, default="unknown"):
        values = [v for v in values if v]
        return Counter(values).most_common(1)[0][0] if values else default

    days: list[int] = []
    for rec in records:
        try:
            days.append((today - datetime.strptime(str(rec.get("last_verified_at"))[:10], "%Y-%m-%d").date()).days)
        except (TypeError, ValueError):
            continue

    ratios = [
        rec["discounted_price"] / rec["standard_price"]
        for rec in records
        if rec.get("discounted_price") and rec.get("standard_price")
    ]

    row = {
        "service_category": getattr(service, "category", "unknown"),
        "body_part": getattr(service, "body_part", "unknown"),
        "protocol": getattr(service, "protocol", "unknown"),
        "provider_type": modal([p.get("provider_type") for p in provider_rows], "unknown"),
        "provider_category": modal([p.get("category") for p in provider_rows], "unknown"),
        "source_type": modal([r.get("source_type") for r in records], "unknown"),
        "verification_status": modal([r.get("verification_status") for r in records], "unknown"),
        "contrast": int(bool(getattr(service, "contrast", False))),
        "is_official": int(any(r.get("source_type") == "official_website" for r in records)),
        "days_since_verified": int(statistics.median(days)) if days else 999,
        "price_discount_ratio": round(float(statistics.median(ratios)), 4) if ratios else 1.0,
    }
    validate_row(row)
    return row
