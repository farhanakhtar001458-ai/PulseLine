"""Training + model comparison harness.

Ported from the upstream trainer's orchestration (fit every model in the zoo, evaluate on a
held-out split, keep the winner, persist metrics) with three additions PulseLine needs:

1. **Governance gate** — a fitted model is only *served* when the attributable dataset meets
   ``MIN_SAMPLES`` records and ``MIN_SERVICES`` distinct procedures. Below that the bundle is
   still written (so the harness is verifiable end to end) but flagged
   ``served_for_estimates = False``.
2. **No database writes.** The engine never inserts a ``ModelVersion`` row; the governed
   recorder remains ``app.ml.train_cost_model``. Training here is read-only.
3. **Interval calibration** — the winner gets quantile models or a measured residual band,
   and the empirical coverage is recorded next to it.

CLI: ``python -m app.ml.engine.trainer``
"""
from __future__ import annotations

import json
import statistics
from datetime import date, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.ml.engine import ENGINE_NAME, ENGINE_VERSION, UPSTREAM_LICENSE, UPSTREAM_REPOSITORY
from app.ml.engine.feature_spec import ALL_FEATURES, CURRENCY, FEATURE_VERSION, TARGET
from app.ml.engine.intervals import IntervalModel, fit_interval_models, predict_interval
from app.ml.engine.metrics import interval_metrics, point_metrics
from app.ml.engine.preprocessing import FeatureEncoder, build_encoder
from app.ml.engine.registry import (
    DEFAULT_MODEL_ORDER,
    MEDIAN_BASELINE,
    RANDOM_STATE,
    availability,
    build_model,
)

ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
BUNDLE_FILE = "engine_bundle.joblib"
REPORT_FILE = "engine_report.json"

# Governance thresholds — unchanged from the existing pipeline, deliberately.
MIN_SAMPLES = 300
MIN_SERVICES = 25
MIN_VERIFIED_SAMPLES = 8
TEST_FRACTION = 0.25


def _split(n: int, random_state: int) -> tuple[list[int], list[int]]:
    indices = list(range(n))
    rng = np.random.default_rng(random_state)
    rng.shuffle(indices)
    if n < 8:
        return indices, []
    n_test = max(2, int(round(n * TEST_FRACTION)))
    n_test = min(n_test, n - 2)
    return indices[n_test:], indices[:n_test]


def _median_by_service(rows: list[dict], targets: list[float]) -> dict[str, float]:
    buckets: dict[str, list[float]] = {}
    for row, target in zip(rows, targets):
        buckets.setdefault(str(row.get("service_key", "unknown")), []).append(target)
    return {key: float(statistics.median(values)) for key, values in buckets.items()}


def _baseline_predictions(model_map: dict[str, float], fallback: float, rows: list[dict]) -> list[float]:
    return [model_map.get(str(row.get("service_key", "unknown")), fallback) for row in rows]


def train(
    rows: list[dict],
    targets: list[float],
    *,
    dataset_version: str | None = None,
    models: list[str] | None = None,
    random_state: int = RANDOM_STATE,
    persist: bool = False,
    artifact_dir: Path | None = None,
) -> dict:
    """Train, compare and (optionally) persist. Returns a JSON-safe report."""
    if len(rows) != len(targets):
        raise ValueError("rows and targets must be the same length")
    if not rows:
        return _empty_report("no attributable rows")

    available = availability()
    requested = models or [name for name in DEFAULT_MODEL_ORDER if available[name]["available"]]
    unknown = [name for name in requested if name not in available]
    if unknown:
        raise ValueError(f"unknown models requested: {unknown}")

    train_idx, test_idx = _split(len(rows), random_state)
    train_rows = [rows[i] for i in train_idx]
    train_targets = [float(targets[i]) for i in train_idx]
    test_rows = [rows[i] for i in test_idx]
    test_targets = [float(targets[i]) for i in test_idx]

    encoder = build_encoder().fit(train_rows)
    X_train = encoder.transform(train_rows)
    X_test = encoder.transform(test_rows) if test_rows else X_train

    service_medians = _median_by_service(train_rows, train_targets)
    global_median = float(statistics.median(train_targets)) if train_targets else 0.0

    baseline_test = _baseline_predictions(service_medians, global_median, test_rows)
    comparison: dict[str, dict[str, Any]] = {
        MEDIAN_BASELINE: {
            **point_metrics(test_targets, baseline_test),
            "label": "Median by procedure (transparent baseline)",
            "fitted": False,
        }
    }

    fitted: dict[str, Any] = {}
    for name in requested:
        if name == MEDIAN_BASELINE:
            continue
        if not available[name]["available"]:
            comparison[name] = {"skipped": True, "reason": available[name]["reason"],
                                "label": available[name]["label"], "fitted": False}
            continue
        try:
            model = build_model(name, random_state=random_state)
            model.fit(X_train, np.asarray(train_targets, dtype=float))
            predictions = model.predict(X_test)
            comparison[name] = {
                **point_metrics(test_targets, predictions),
                "label": available[name]["label"],
                "fitted": True,
            }
            fitted[name] = model
        except Exception as exc:  # pragma: no cover - environment dependent
            comparison[name] = {"skipped": True, "reason": f"{type(exc).__name__}: {exc}",
                                "label": available[name]["label"], "fitted": False}

    scored = {name: metrics for name, metrics in comparison.items()
              if metrics.get("mae") is not None}
    candidates = {name: metrics for name, metrics in scored.items()
                  if name == MEDIAN_BASELINE or metrics.get("fitted")}
    if candidates:
        best_name = min(candidates, key=lambda key: candidates[key]["mae"])
        # A fitted model is only eligible to be served when it beats the transparent baseline.
        if scored.get(MEDIAN_BASELINE, {}).get("mae") is not None and \
                scored[MEDIAN_BASELINE]["mae"] <= candidates[best_name]["mae"]:
            best_name = MEDIAN_BASELINE
    else:
        best_name = MEDIAN_BASELINE

    unique_services = len({str(row.get("service_key", "unknown")) for row in rows})
    verified_samples = sum(
        1 for row in rows if row.get("verification_status") == "verified_official_web"
    )
    meets_thresholds = len(rows) >= MIN_SAMPLES and unique_services >= MIN_SERVICES
    status = "trained" if meets_thresholds else "insufficient_data"

    interval_model = IntervalModel(source="unavailable")
    interval_metrics_block: dict[str, Any] = {}
    if best_name in fitted and test_rows:
        best_predictions = fitted[best_name].predict(X_test)
        interval_model = fit_interval_models(
            X_train, np.asarray(train_targets, dtype=float), random_state=random_state,
            residual_from=(test_targets, best_predictions),
        )
        lower, upper = predict_interval(interval_model, X_test, best_predictions)
        interval_metrics_block = interval_metrics(test_targets, lower, upper)
        interval_metrics_block["source"] = interval_model.source

    trained_at = datetime.now().isoformat(timespec="seconds")
    dataset_version = dataset_version or f"pulse-inr-{date.today().isoformat()}-n{len(rows)}"
    limitations = _limitations(len(rows), unique_services, verified_samples, status)

    bundle = {
        "engine": ENGINE_NAME,
        "engine_version": ENGINE_VERSION,
        "feature_version": FEATURE_VERSION,
        "currency": CURRENCY,
        "target": TARGET,
        "status": status,
        "served_for_estimates": status == "trained" and best_name in fitted,
        "model_name": best_name,
        "encoder": encoder.to_dict(),
        "model": fitted.get(best_name),
        "interval": interval_model,
        "service_medians": service_medians,
        "global_median": global_median,
        "dataset_version": dataset_version,
        "trained_at": trained_at,
        "samples": len(rows),
        "unique_services": unique_services,
        "verified_samples": verified_samples,
        "thresholds": {"min_samples": MIN_SAMPLES, "min_services": MIN_SERVICES,
                       "min_verified_samples": MIN_VERIFIED_SAMPLES},
        "metrics": comparison,
        "global_importance": None,
        "limitations": limitations,
        "feature_names": list(ALL_FEATURES),
        "upstream": {"repository": UPSTREAM_REPOSITORY, "license": UPSTREAM_LICENSE,
                     "reused": "architecture only (no weights, no data)",
                     "notice": "THIRD_PARTY_NOTICES.md"},
    }

    report = {
        "engine": ENGINE_NAME,
        "engine_version": ENGINE_VERSION,
        "feature_version": FEATURE_VERSION,
        "currency": CURRENCY,
        "status": status,
        "served_for_estimates": bundle["served_for_estimates"],
        "dataset_version": dataset_version,
        "trained_at": trained_at,
        "samples": len(rows),
        "unique_services": unique_services,
        "verified_samples": verified_samples,
        "thresholds": bundle["thresholds"],
        "train_rows": len(train_idx),
        "test_rows": len(test_idx),
        "models_available": [name for name, info in available.items() if info["available"]],
        "models_requested": requested,
        "best_model": best_name,
        "comparison": comparison,
        "interval": interval_metrics_block,
        "limitations": limitations,
        "artifact": None,
    }

    if persist:
        target_dir = Path(artifact_dir or ARTIFACT_DIR)
        target_dir.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, target_dir / BUNDLE_FILE)
        report["artifact"] = str(target_dir / BUNDLE_FILE)
        (target_dir / REPORT_FILE).write_text(json.dumps(report, indent=2))
    return report


def _limitations(samples: int, unique_services: int, verified: int, status: str) -> list[str]:
    notes = [
        "Estimates are derived from published price lists, not from a hospital quotation.",
        "The engine never merges procedure protocols or variants into one target.",
    ]
    if status != "trained":
        notes.insert(0, (
            f"Only {samples} attributable records across {unique_services} procedures — below the "
            f"{MIN_SAMPLES}/{MIN_SERVICES} threshold, so no fitted model is served. The transparent "
            "median-by-procedure baseline is reported instead."
        ))
    if verified < MIN_VERIFIED_SAMPLES:
        notes.append(
            f"{verified} record(s) carry verified_official_web; the model's evaluation is dominated "
            "by indicative and third-party listings until official sources are verified."
        )
    notes.append("US inpatient cost benchmarks (SPARCS) are research-only and are never served as INR.")
    return notes


def _empty_report(reason: str) -> dict:
    return {
        "engine": ENGINE_NAME,
        "engine_version": ENGINE_VERSION,
        "feature_version": FEATURE_VERSION,
        "currency": CURRENCY,
        "status": "no_data",
        "served_for_estimates": False,
        "samples": 0,
        "unique_services": 0,
        "verified_samples": 0,
        "best_model": None,
        "comparison": {},
        "interval": {},
        "limitations": [reason],
        "artifact": None,
    }


def train_from_db(db, *, persist: bool = False, models: list[str] | None = None,
                  artifact_dir: Path | None = None) -> dict:
    """Read-only training from PulseLine's own pricing records."""
    from app.ml.features import build_dataset

    rows, targets, meta = build_dataset(db)
    for row, target in zip(rows, targets):
        row["_target"] = target
    report = train(rows, targets, dataset_version=f"pulse-inr-{date.today().isoformat()}-n{len(rows)}",
                   models=models, persist=persist, artifact_dir=artifact_dir)
    report["dataset_meta"] = {
        "unique_providers": meta.get("unique_providers"),
        "categorical_features": meta.get("categorical_features"),
        "numeric_features": meta.get("numeric_features"),
        "leakage_controls": meta.get("leakage_controls"),
    }
    return report


def load_report(artifact_dir: Path | None = None) -> dict | None:
    path = Path(artifact_dir or ARTIFACT_DIR) / REPORT_FILE
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


if __name__ == "__main__":
    from app.core.database import SessionLocal, init_db

    init_db()
    session = SessionLocal()
    try:
        result = train_from_db(session, persist=True)
    finally:
        session.close()
    print(json.dumps(result, indent=2))
