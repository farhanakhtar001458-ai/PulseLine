"""Feature-schema compatibility and leakage guards for the cost engine."""
from __future__ import annotations

import math

import pytest

from app.ml import features
from app.ml.engine import feature_spec
from app.ml.engine.preprocessing import FeatureEncoder, UNKNOWN_TOKEN


def test_feature_order_matches_the_governed_training_module():
    assert feature_spec.CATEGORICAL_FEATURES == list(features.CATEGORICAL)
    assert feature_spec.NUMERIC_FEATURES == list(features.NUMERIC)
    assert feature_spec.ALL_FEATURES == list(features.CATEGORICAL) + list(features.NUMERIC)
    assert feature_spec.TARGET == "effective_price_inr"
    assert feature_spec.CURRENCY == "INR"


def test_every_feature_has_a_group_and_a_label():
    for name in feature_spec.ALL_FEATURES:
        assert name in feature_spec.FEATURE_GROUPS
        assert name in feature_spec.FEATURE_LABELS


@pytest.mark.parametrize("column", sorted(feature_spec.LEAKAGE_COLUMNS))
def test_target_leakage_is_rejected(column):
    with pytest.raises(feature_spec.FeatureLeakageError):
        feature_spec.validate_row({column: 1000.0})


def test_row_vector_is_ordered_and_tolerates_missing_values():
    vector = feature_spec.row_vector({"protocol": "contrast"})
    assert len(vector) == len(feature_spec.ALL_FEATURES)
    assert vector[feature_spec.ALL_FEATURES.index("protocol")] == "contrast"
    assert vector[feature_spec.ALL_FEATURES.index("body_part")] is None


def test_encoder_handles_unseen_categories_and_missing_numbers():
    train = [
        {"protocol": "plain", "provider_type": "hospital", "days_since_verified": 10,
         "price_discount_ratio": 0.9, "contrast": 0},
        {"protocol": "plain", "provider_type": "hospital", "days_since_verified": 30,
         "price_discount_ratio": 0.8, "contrast": 1},
        {"protocol": "contrast", "provider_type": "hospital", "days_since_verified": 20,
         "price_discount_ratio": 0.85, "contrast": 0},
    ]
    encoder = FeatureEncoder().fit(train)
    unseen = encoder.transform([{"protocol": "brand_new_variant", "provider_type": "hospital"}])[0]

    protocol_index = encoder.feature_names_out.index("protocol")
    assert encoder.vocab["protocol"][int(unseen[protocol_index])] == UNKNOWN_TOKEN
    days_index = encoder.feature_names_out.index("days_since_verified")
    # missing numeric -> training median -> z-score of exactly 0
    assert abs(unseen[days_index]) < 1e-9
    assert all(math.isfinite(value) for value in unseen)


def test_encoder_round_trip_preserves_vocabulary_and_order():
    train = [{"protocol": "plain", "provider_type": "hospital", "days_since_verified": 5,
              "price_discount_ratio": 1.0, "contrast": 0}] * 3
    encoder = FeatureEncoder().fit(train)
    restored = FeatureEncoder.from_dict(encoder.to_dict())
    assert restored.feature_names_out == encoder.feature_names_out
    assert restored.vocab == encoder.vocab
    assert restored.categorical_modes == encoder.categorical_modes
    assert (restored.transform(train) == encoder.transform(train)).all()


def test_encoder_rejects_unfitted_transform():
    with pytest.raises(RuntimeError):
        FeatureEncoder().transform([{}])


def test_typical_feature_row_is_valid_and_carries_no_price():
    class Service:
        category = "imaging"
        body_part = "head"
        protocol = "plain"
        contrast = False

    providers = {"p1": {"provider_type": "hospital", "category": "private"}}
    records = [
        {"provider_id": "p1", "source_type": "official_website",
         "verification_status": "verified_official_web", "last_verified_at": "2026-12-01",
         "standard_price": 2000.0, "discounted_price": 1800.0},
    ]
    row = feature_spec.typical_feature_row(Service, providers, records)
    assert set(row) == set(feature_spec.ALL_FEATURES)
    assert not feature_spec.LEAKAGE_COLUMNS.intersection(row)
    assert row["provider_type"] == "hospital"
    assert row["protocol"] == "plain"
    assert row["is_official"] == 1
    assert 0 < row["days_since_verified"] < 400
    feature_spec.validate_row(row)
