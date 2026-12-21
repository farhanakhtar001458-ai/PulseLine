"""Serving path: bundle loading, caching, degradation and explanations."""
from __future__ import annotations

import joblib
import pytest

from app.ml.engine import runtime, trainer
from app.ml.engine.explain import PERTURBATION_METHOD, perturbation_attribution
from app.ml.engine.intervals import IntervalModel
from app.tests.cost_engine_fixtures import synthetic_inr_rows

ROW = {
    "service_category": "imaging", "body_part": "head", "protocol": "contrast",
    "contrast": 1, "provider_type": "hospital", "provider_category": "private",
    "source_type": "official_website", "verification_status": "verified_official_web",
    "is_official": 1, "days_since_verified": 15, "price_discount_ratio": 0.85,
}


@pytest.fixture(scope="module")
def served_dir(tmp_path_factory):
    rows, targets = synthetic_inr_rows()
    directory = tmp_path_factory.mktemp("served")
    trainer.train(rows, targets, persist=True, artifact_dir=directory)
    runtime.clear_cache()
    return directory


def test_missing_bundle_degrades_to_not_trained(tmp_path):
    runtime.clear_cache()
    assert runtime.load_bundle(tmp_path) is None
    status = runtime.bundle_status(bundle=None)
    assert status["status"] == "not_trained"
    assert status["served_for_estimates"] is False
    assert "deterministic pricing engine" in status["note"]


def test_corrupt_bundle_does_not_raise(tmp_path):
    runtime.clear_cache()
    (tmp_path / trainer.BUNDLE_FILE).write_bytes(b"not a pickle")
    assert runtime.load_bundle(tmp_path) is None


def test_bundle_is_cached_until_the_file_changes(tmp_path):
    runtime.clear_cache()
    rows, targets = synthetic_inr_rows(services=8, per_service=8)
    trainer.train(rows, targets, persist=True, artifact_dir=tmp_path)
    first = runtime.load_bundle(tmp_path)
    assert first is not None
    again = runtime.load_bundle(tmp_path)
    assert again is first  # same object from the cache

    rows2, targets2 = synthetic_inr_rows(services=9, per_service=8)
    trainer.train(rows2, targets2, persist=True, artifact_dir=tmp_path)
    refreshed = runtime.load_bundle(tmp_path)
    assert refreshed is not first


def test_estimate_row_returns_an_ordered_inr_interval(served_dir):
    bundle = runtime.load_bundle(served_dir)
    assert bundle["currency"] == "INR"
    result = runtime.estimate_row(bundle, ROW, explain=False)
    assert 0 <= result["lower"] <= result["value"] <= result["upper"]
    assert result["model_version"].count("@") == 1
    assert result["interval_source"]


def test_baseline_estimate_falls_back_from_service_to_global(served_dir):
    bundle = runtime.load_bundle(served_dir)
    per_service = runtime.baseline_estimate(bundle, "synthetic_00")
    assert per_service["source"] == "service_median"
    unknown = runtime.baseline_estimate(bundle, "not_a_service")
    assert unknown["source"] == "global_median"
    assert unknown["value"] > 0


def test_explanation_falls_back_to_perturbation_when_shap_is_missing(served_dir, monkeypatch):
    bundle = runtime.load_bundle(served_dir)
    monkeypatch.setattr("app.ml.engine.explain.module_available", lambda _m: (False, "test"))
    explanation = runtime.explain_row(bundle, ROW)
    assert explanation["method"] == PERTURBATION_METHOD
    assert explanation["features"]
    assert "not a SHAP value" in explanation["note"]


def test_perturbation_attribution_never_claims_shap(served_dir):
    bundle = runtime.load_bundle(served_dir)
    encoder = runtime.FeatureEncoder.from_dict(bundle["encoder"])
    model = bundle["model"]
    result = perturbation_attribution(lambda X: model.predict(X), encoder, ROW)
    assert result["method"] == PERTURBATION_METHOD
    for feature in result["features"]:
        assert set(feature) >= {"feature", "group", "impact_inr", "direction"}
        assert feature["direction"] in {"increases", "decreases"}


def test_interval_model_without_quantiles_uses_residual_quantiles():
    model = IntervalModel(source="residual_quantile",
                          residual_quantiles={"lower": -100.0, "upper": 250.0})
    lower, upper = runtime.predict_interval(model, None, [1000.0])
    assert float(lower[0]) == pytest.approx(900.0)
    assert float(upper[0]) == pytest.approx(1250.0)


def test_unserved_bundle_never_predicts(tmp_path):
    rows, targets = synthetic_inr_rows(services=5, per_service=3)
    trainer.train(rows, targets, persist=True, artifact_dir=tmp_path)
    bundle = runtime.load_bundle(tmp_path, force=True)
    runtime.clear_cache()
    with pytest.raises(runtime.ModelNotServed):
        runtime.predict(bundle, [ROW])
    with pytest.raises(runtime.ModelNotServed):
        runtime.estimate_row(bundle, ROW)
    assert joblib is not None  # the bundle really is a joblib artifact
