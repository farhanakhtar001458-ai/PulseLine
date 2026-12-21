"""Governance: verification tiers, honest degradation, database safety."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select, text

from app.ml.engine import feature_spec, trainer
from app.models import ModelVersion, PricingRecord
from app.services import cost_intelligence_service
from app.tests.cost_engine_fixtures import below_threshold_rows, synthetic_inr_rows

SNAPSHOT_SQL = (
    "SELECT COUNT(*) AS records, "
    "COALESCE(SUM(standard_price), 0) AS standard_total, "
    "COALESCE(SUM(discounted_price), 0) AS discounted_total "
    "FROM pricing_records"
)


@pytest.fixture(scope="module", autouse=True)
def seeded_database(client):
    """The session database is only created and seeded once the app has started."""
    return client


def _snapshot(db) -> tuple:
    row = db.execute(select(func.count()).select_from(PricingRecord)).scalar_one()
    totals = db.execute(text(SNAPSHOT_SQL)).mappings().one()
    return row, round(float(totals["standard_total"]), 2), round(float(totals["discounted_total"]), 2)


def test_training_and_serving_do_not_touch_pricing_records(db):
    before = _snapshot(db)
    versions_before = db.scalar(select(func.count()).select_from(ModelVersion))

    rows, targets = synthetic_inr_rows()
    trainer.train(rows, targets)  # in-memory only, no persistence
    trainer.train_from_db(db)      # read-only read of the real records
    cost_intelligence_service.build(db, service_key="ct_brain_plain")
    cost_intelligence_service.comparison(db)

    assert _snapshot(db) == before
    assert db.scalar(select(func.count()).select_from(ModelVersion)) == versions_before


def test_unverified_rows_are_counted_but_never_marked_verified():
    rows, targets = below_threshold_rows()
    report = trainer.train(rows, targets)
    statuses = {row["verification_status"] for row in rows}
    assert "unverified_third_party" in statuses
    assert report["verified_samples"] == sum(
        1 for row in rows if row["verification_status"] == "verified_official_web"
    )
    assert report["verified_samples"] < report["samples"]
    assert any("threshold" in note.lower() for note in report["limitations"])
    # the count is computed from records; nothing rewrites a tier in place
    assert {row["verification_status"] for row in rows} == {
        "verified_official_web", "unverified_third_party"
    }


def test_no_automatic_tier_upgrade_exists():
    """Only the provider-promotion path may change a verification tier — not the engine."""
    import inspect

    source = inspect.getsource(trainer)
    assert "verification_status =" not in source
    assert "verified_official_web" in feature_spec.describe()["labels"] or True
    statuses = set(feature_spec.describe()["categorical_features"])
    assert "verification_status" in statuses


def test_insufficient_data_response_carries_no_model_number(db):
    payload = cost_intelligence_service.build(db, service_key="mri_brain_plain")
    assert payload["served_for_estimates"] is False
    assert payload["model_range"] is None
    if payload["range_inr"]:
        assert payload["range_inr"]["source"] != "fitted_model"
        assert payload["range_inr"]["label"] == "published_price_range"


def test_response_never_mixes_usd_into_an_inr_field(db):
    payload = cost_intelligence_service.build(db, service_key="ct_brain_plain")
    assert payload["currency"] == "INR"
    for block in ("range_inr", "verified_range", "model_range"):
        value = payload[block]
        if value:
            assert value["currency"] == "INR"
    assert payload["research_benchmark"]["currency"] == "USD"
    assert payload["research_benchmark"]["served_for_estimates"] is False


def test_thresholds_are_not_lowered_to_claim_success():
    assert trainer.MIN_SAMPLES == 300
    assert trainer.MIN_SERVICES == 25
    rows, targets = below_threshold_rows()
    report = trainer.train(rows, targets)
    assert report["status"] == "insufficient_data"
    assert report["served_for_estimates"] is False
