"""US SPARCS research benchmark — deliberately unable to price an Indian procedure.

The strongest open-source engine we evaluated is trained on New York State inpatient
discharges: its target is the **total USD cost of a completed hospital stay**, described by
length of stay, APR-DRG, severity of illness, birth weight and payer. PulseLine answers a
different question — a **provider-published INR list price for one procedure**. There is no
honest mapping between the two, so this module exists to run the *same harness* over that
public dataset for research comparison, and it refuses, at the API level, to emit anything
that could be mistaken for an INR price.

Every result carries ``currency="USD"``, ``market="US-NY"``,
``research_benchmark_only=True`` and ``served_for_estimates=False``; :func:`to_inr` always
raises. Nothing here reads PulseLine's database and nothing is written to it.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from app.ml.engine.feature_spec import CURRENCY
from app.ml.engine.intervals import fit_interval_models, predict_interval
from app.ml.engine.metrics import interval_metrics, point_metrics
from app.ml.engine.preprocessing import FeatureEncoder
from app.ml.engine.registry import availability, build_model

MARKET = "US-NY"
BENCHMARK_CURRENCY = "USD"
BENCHMARK_LABEL = "research_benchmark_only"
TARGET_COLUMN = "Total Costs"

SPARCS_NUMERIC = [
    "Length of Stay",
    "Birth Weight",
    "APR Severity of Illness Code",
    "CCS Diagnosis Code",
    "APR DRG Code",
    "APR MDC Code",
]
SPARCS_CATEGORICAL = [
    "Age Group",
    "Gender",
    "Race",
    "Ethnicity",
    "Type of Admission",
    "APR Severity of Illness Description",
    "APR Risk of Mortality",
    "APR Medical Surgical Description",
    "Payment Typology 1",
    "Health Service Area",
    "Hospital County",
]
SPARCS_FEATURES = SPARCS_NUMERIC + SPARCS_CATEGORICAL

UPSTREAM_README_METRICS = {
    "lightgbm": {"r2": 0.876, "rmse_usd": 7335, "mae_usd": 3234},
    "xgboost": {"r2": 0.866, "rmse_usd": 7614, "mae_usd": 3320},
    "random_forest": {"r2": 0.861, "rmse_usd": 7753, "mae_usd": 3358},
    "ridge": {"r2": 0.726, "rmse_usd": 10890, "mae_usd": 5745},
}
UPSTREAM_TRUST_TRAJECTORY = {
    "admission": {"r2": 0.09},
    "admission_with_diagnosis": {"r2": 0.28},
    "day_7": {"r2": 0.49},
    "discharge": {"r2": 0.88},
}


class BenchmarkNotServable(RuntimeError):
    """Raised by :func:`to_inr` — the benchmark can never be converted into an INR price."""


def to_inr(*_args, **_kwargs):
    raise BenchmarkNotServable(
        "A US SPARCS inpatient episode cost (USD) is not an Indian procedure price (INR). "
        "PulseLine serves INR estimates only from attributable Indian pricing records."
    )


def availability_note() -> dict:
    return {
        "dataset": "NY SPARCS de-identified inpatient discharges (public)",
        "market": MARKET,
        "currency": BENCHMARK_CURRENCY,
        "label": BENCHMARK_LABEL,
        "served_for_estimates": False,
        "pulse currency": CURRENCY,
        "upstream_metrics": UPSTREAM_README_METRICS,
        "upstream_trust_trajectory": UPSTREAM_TRUST_TRAJECTORY,
        "why_not_served": (
            "The target is a completed inpatient stay's total cost in USD. Publishing it as an "
            "INR procedure price would be a currency, market and unit-of-sale error."
        ),
    }


def load_rows(csv_path: str | Path, *, max_rows: int = 20000) -> tuple[list[dict], list[float]]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"SPARCS sample not found at {path}")
    rows: list[dict] = []
    targets: list[float] = []
    with path.open(newline="", encoding="utf-8", errors="replace") as handle:
        reader = csv.DictReader(handle)
        for record in reader:
            try:
                target = float(record[TARGET_COLUMN])
            except (KeyError, TypeError, ValueError):
                continue
            if target < 0:
                continue
            rows.append({name: record.get(name) for name in SPARCS_FEATURES})
            targets.append(target)
            if len(rows) >= max_rows:
                break
    if not rows:
        raise ValueError("no usable SPARCS rows found")
    return rows, targets


def run_benchmark(
    csv_path: str | Path,
    *,
    max_rows: int = 20000,
    model_name: str = "xgboost",
    random_state: int = 42,
) -> dict:
    """Exercise the harness on US inpatient data. Research output only."""
    rows, targets = load_rows(csv_path, max_rows=max_rows)
    rng = np.random.default_rng(random_state)
    order = rng.permutation(len(rows))
    test_size = max(2, int(round(len(rows) * 0.2)))
    test_idx, train_idx = order[:test_size], order[test_size:]

    train_rows = [rows[i] for i in train_idx]
    train_targets = np.asarray([targets[i] for i in train_idx], dtype=float)
    test_rows = [rows[i] for i in test_idx]
    test_targets = np.asarray([targets[i] for i in test_idx], dtype=float)

    encoder = FeatureEncoder(SPARCS_CATEGORICAL, SPARCS_NUMERIC).fit(train_rows)
    X_train = encoder.transform(train_rows)
    X_test = encoder.transform(test_rows)

    chosen = model_name
    if not availability().get(chosen, {}).get("available"):
        chosen = "random_forest"
    model = build_model(chosen, random_state=random_state).fit(X_train, train_targets)
    predictions = model.predict(X_test)
    metrics = point_metrics(test_targets, predictions)

    interval_model = fit_interval_models(X_train, train_targets, random_state=random_state,
                                        residual_from=(test_targets, predictions))
    lower, upper = predict_interval(interval_model, X_test, predictions)
    interval_block = interval_metrics(test_targets, lower, upper)
    interval_block["source"] = interval_model.source

    return {
        "status": "research_benchmark",
        "label": BENCHMARK_LABEL,
        "served_for_estimates": False,
        "market": MARKET,
        "currency": BENCHMARK_CURRENCY,
        "pulse_currency": CURRENCY,
        "dataset": "NY SPARCS de-identified inpatient discharges",
        "source_rows": len(rows),
        "train_rows": len(train_rows),
        "test_rows": len(test_rows),
        "model": chosen,
        "metrics": metrics,
        "interval": interval_block,
        "upstream_readme_metrics": UPSTREAM_README_METRICS,
        "upstream_trust_trajectory": UPSTREAM_TRUST_TRAJECTORY,
        "notes": [
            "USD totals for completed inpatient stays — not an Indian procedure price.",
            "Never mixed into an INR estimate, a verified range, or the pricing records table.",
            "Upstream's own research shows R² 0.09 at admission vs 0.88 at discharge, so a "
            "headline R² is not evidence of a usable pre-visit estimate.",
        ],
    }
