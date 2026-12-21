"""Training harness: comparison, intervals, thresholds and artifact lifecycle."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from app.ml.engine import trainer
from app.ml.engine.registry import availability
from app.ml.engine.runtime import ModelNotServed, load_bundle, predict
from app.models import ModelVersion
from app.tests.cost_engine_fixtures import below_threshold_rows, synthetic_inr_rows


@pytest.fixture(scope="module")
def trained_bundle(tmp_path_factory):
    rows, targets = synthetic_inr_rows()
    artifact_dir = tmp_path_factory.mktemp("engine-artifacts")
    report = trainer.train(rows, targets, persist=True, artifact_dir=artifact_dir)
    return report, artifact_dir


def test_training_compares_models_and_picks_the_best(trained_bundle):
    report, _ = trained_bundle
    assert report["status"] == "trained"
    assert report["samples"] == 360
    assert report["unique_services"] == 30
    assert "median_baseline" in report["comparison"]
    assert report["best_model"] in report["comparison"]
    # with a learnable signal a fitted model must beat the transparent baseline
    assert report["best_model"] != "median_baseline"
    # the baseline is always measured, so "the model is better" is a claim with evidence
    for name, metrics in report["comparison"].items():
        if metrics.get("skipped"):
            continue
        assert metrics["n_test"] == report["test_rows"]
        assert metrics["mae"] >= 0


def test_intervals_are_measured_not_assumed(trained_bundle):
    report, _ = trained_bundle
    interval = report["interval"]
    assert interval["source"] in {"quantile_xgboost_or_gbr", "residual_quantile",
                                  "target_quantile_fallback"}
    assert 0.0 <= interval["coverage"] <= 1.0
    assert interval["nominal_coverage"] == pytest.approx(0.8)
    assert interval["mean_width"] > 0


def test_served_bundle_predicts_with_ordered_bounds(trained_bundle):
    report, artifact_dir = trained_bundle
    assert report["served_for_estimates"] is True
    bundle = load_bundle(artifact_dir, force=True)
    assert bundle is not None and bundle["served_for_estimates"] is True
    row = {
        "service_category": "imaging", "body_part": "head", "protocol": "contrast",
        "contrast": 1, "provider_type": "hospital", "provider_category": "private",
        "source_type": "official_website", "verification_status": "verified_official_web",
        "is_official": 1, "days_since_verified": 12, "price_discount_ratio": 0.9,
    }
    values = predict(bundle, [row])
    assert values.shape == (1,)
    assert values[0] > 0


def test_below_threshold_training_reports_insufficient_data_and_serves_nothing(tmp_path):
    rows, targets = below_threshold_rows()
    report = trainer.train(rows, targets, persist=True, artifact_dir=tmp_path)
    assert report["samples"] == 74
    assert report["status"] == "insufficient_data"
    assert report["served_for_estimates"] is False
    assert report["thresholds"] == {"min_samples": 300, "min_services": 25,
                                    "min_verified_samples": 8}
    assert any("below the" in note for note in report["limitations"])

    bundle = load_bundle(tmp_path, force=True)
    assert bundle is not None
    assert bundle["served_for_estimates"] is False
    with pytest.raises(ModelNotServed):
        predict(bundle, [{"protocol": "plain"}])


def test_unavailable_model_is_reported_not_crashed(tmp_path, monkeypatch):
    rows, targets = synthetic_inr_rows()
    real_availability = trainer.availability

    def fake_availability():
        data = real_availability()
        data["lightgbm"] = {**data["lightgbm"], "available": False, "reason": "test-forced"}
        return data

    monkeypatch.setattr(trainer, "availability", fake_availability)
    report = trainer.train(rows, targets, models=["lightgbm", "median_baseline"],
                           persist=True, artifact_dir=tmp_path)
    assert report["comparison"]["lightgbm"]["skipped"] is True
    assert report["comparison"]["lightgbm"]["reason"] == "test-forced"
    assert report["best_model"] == "median_baseline"
    assert report["served_for_estimates"] is False


def test_report_is_json_serialisable(trained_bundle):
    report, artifact_dir = trained_bundle
    payload = json.loads(json.dumps(report))
    assert payload["engine"] == "pulseline_cost_intelligence"
    assert (artifact_dir / trainer.REPORT_FILE).exists()
    assert trainer.load_report(artifact_dir)["samples"] == 360


def test_training_reads_the_database_without_writing_to_it(client, db):
    before_versions = db.scalar(select(func.count()).select_from(ModelVersion))
    report = trainer.train_from_db(db)
    after_versions = db.scalar(select(func.count()).select_from(ModelVersion))
    assert report["samples"] >= 0
    assert after_versions == before_versions, "the engine must not record model versions itself"


def test_model_zoo_reports_availability_honestly():
    info = availability()
    assert info["median_baseline"]["available"] is True
    assert info["xgboost"]["available"] is True  # pinned in requirements.txt
    for name, entry in info.items():
        assert set(entry) >= {"label", "available", "requires", "reason"}
        if name != "median_baseline" and not entry["available"]:
            assert entry["reason"], f"{name} must explain why it is unavailable"
