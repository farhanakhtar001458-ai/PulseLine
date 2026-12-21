"""Serving path for the cost-intelligence engine.

The bundle is loaded lazily and cached by file mtime, so a retrain is picked up without a
restart and a missing artifact degrades to ``status="not_trained"`` instead of an error page.

Hard guard: a bundle trained below the governance thresholds carries
``served_for_estimates = False`` and raises :class:`ModelNotServed`. Callers must then fall
back to the deterministic pricing engine — they may not use the numbers.
"""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from app.ml.engine import ENGINE_NAME
from app.ml.engine.explain import CostExplainer, perturbation_attribution
from app.ml.engine.intervals import IntervalModel, predict_interval
from app.ml.engine.preprocessing import FeatureEncoder
from app.ml.engine.trainer import ARTIFACT_DIR, BUNDLE_FILE, MIN_SAMPLES, MIN_SERVICES

_CACHE: dict[str, tuple[float, dict | None]] = {}
_LOCK = threading.Lock()
_UNSET = object()


class ModelNotServed(RuntimeError):
    """Raised when a prediction is requested from a bundle that must not be served."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def bundle_path(artifact_dir: Path | None = None) -> Path:
    return Path(artifact_dir or ARTIFACT_DIR) / BUNDLE_FILE


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


def load_bundle(artifact_dir: Path | None = None, *, force: bool = False) -> dict | None:
    path = bundle_path(artifact_dir)
    if not path.exists():
        return None
    stamp = path.stat().st_mtime
    key = str(path)
    with _LOCK:
        cached = _CACHE.get(key)
        if cached and cached[0] == stamp and not force:
            return cached[1]
    try:
        import joblib

        bundle = joblib.load(path)
    except Exception:
        bundle = None
    with _LOCK:
        _CACHE[key] = (stamp, bundle)
    return bundle


def bundle_status(bundle=_UNSET) -> dict:
    use_report_fallback = bundle is _UNSET
    bundle = load_bundle() if use_report_fallback else bundle
    if not bundle:
        report = _report() if use_report_fallback else None
        if report:
            return {
                "status": report.get("status", "not_trained"),
                "engine": report.get("engine"),
                "engine_version": report.get("engine_version"),
                "feature_version": report.get("feature_version"),
                "currency": report.get("currency"),
                "model_name": report.get("best_model"),
                "served_for_estimates": False,
                "samples": report.get("samples"),
                "unique_services": report.get("unique_services"),
                "dataset_version": report.get("dataset_version"),
                "trained_at": report.get("trained_at"),
                "metrics": (report.get("comparison") or {}).get(report.get("best_model"), {}),
                "thresholds": report.get("thresholds"),
                "limitations": report.get("limitations", []),
                "note": ("The training report is present but its artifact was not shipped with "
                         "this build; no model is served."),
            }
        return {
            "status": "not_trained",
            "engine": ENGINE_NAME,
            "served_for_estimates": False,
            "note": ("No cost-intelligence artifact on this deployment. The deterministic pricing "
                     "engine answers every estimate."),
        }
    return {
        "status": bundle.get("status", "unknown"),
        "engine": ENGINE_NAME,
        "engine_version": bundle.get("engine_version"),
        "feature_version": bundle.get("feature_version"),
        "currency": bundle.get("currency"),
        "model_name": bundle.get("model_name"),
        "served_for_estimates": bool(bundle.get("served_for_estimates")),
        "samples": bundle.get("samples"),
        "unique_services": bundle.get("unique_services"),
        "dataset_version": bundle.get("dataset_version"),
        "trained_at": bundle.get("trained_at"),
        "metrics": (bundle.get("metrics") or {}).get(bundle.get("model_name"), {}),
        "thresholds": bundle.get("thresholds"),
        "limitations": bundle.get("limitations", []),
    }


def _report() -> dict | None:
    try:
        from app.ml.engine.trainer import load_report

        return load_report()
    except Exception:  # pragma: no cover - defensive
        return None


def _assert_servable(bundle: dict) -> None:
    if not bundle.get("served_for_estimates"):
        raise ModelNotServed(
            f"model status is '{bundle.get('status')}'; a fitted model is not served below "
            f"{MIN_SAMPLES} records / {MIN_SERVICES} procedures"
        )
    if not bundle.get("model"):
        raise ModelNotServed("bundle carries no fitted estimator")


def predict(bundle: dict, rows: list[dict]) -> np.ndarray:
    """Predict INR values for encoded feature rows. Raises ModelNotServed when gated."""
    _assert_servable(bundle)
    encoder = FeatureEncoder.from_dict(bundle["encoder"])
    return np.asarray(bundle["model"].predict(encoder.transform(rows)), dtype=float)


def baseline_estimate(bundle: dict, service_key: str | None) -> dict | None:
    """Median-by-procedure fallback that is always allowed, because it is a statistic."""
    if not bundle:
        return None
    medians = bundle.get("service_medians") or {}
    value = medians.get(service_key or "")
    source = "service_median"
    if value is None:
        value = bundle.get("global_median")
        source = "global_median"
    if value is None:
        return None
    return {"value": round(float(value), 2), "source": source,
            "basis": f"median of {bundle.get('samples', 0)} attributable records"}


def estimate_row(bundle: dict, row: dict, *, explain: bool = True, k: int = 5) -> dict:
    """Point estimate + interval (+ explanation) for one feature row."""
    _assert_servable(bundle)
    encoder = FeatureEncoder.from_dict(bundle["encoder"])
    matrix = encoder.transform([row])
    model = bundle["model"]
    point = np.asarray(model.predict(matrix), dtype=float)
    interval_model = bundle.get("interval")
    if not isinstance(interval_model, IntervalModel):
        interval_model = IntervalModel(source="unavailable")
    lower, upper = predict_interval(interval_model, matrix, point)

    result = {
        "value": round(float(point[0]), 2),
        "lower": round(float(lower[0]), 2),
        "upper": round(float(upper[0]), 2),
        "interval_source": interval_model.source,
        "model_name": bundle.get("model_name"),
        "model_version": f"{bundle.get('dataset_version')}@{bundle.get('trained_at')}",
    }
    if explain:
        result["explanation"] = explain_row(bundle, row, encoder=encoder, k=k)
    return result


def explain_row(bundle: dict, row: dict, *, encoder: FeatureEncoder | None = None,
                k: int = 5) -> dict | None:
    model = bundle.get("model")
    if model is None:
        return None
    encoder = encoder or FeatureEncoder.from_dict(bundle["encoder"])
    explainer = CostExplainer(model, encoder.feature_names_out)
    if explainer.available:
        matrix = encoder.transform([row])
        top = explainer.top_features(matrix, k=k)
        if top is not None:
            return {"method": "shap", "backend": explainer.kind,
                    "features": top,
                    "note": "SHAP contributions in INR, relative to this model's baseline."}
    return perturbation_attribution(lambda X: model.predict(X), encoder, row, k=k)
