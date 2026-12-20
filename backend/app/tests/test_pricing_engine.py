"""Unit tests for the estimator's decision rules — no database required."""
from __future__ import annotations

from datetime import date

from app.services.pricing_service import (
    estimate_from_records,
    effective_price,
    is_expired,
    normalize_text,
)

TODAY = date(2026, 12, 20)
PROVIDERS = {
    "p1": {"slug": "p1", "name": "Official Centre", "provider_type": "diagnostic_centre",
           "category": "private", "locality": "MP Nagar", "address": None, "phone": None,
           "lat": 23.23, "lon": 77.43, "geo_precision": "approx_locality_centroid"},
    "p2": {"slug": "p2", "name": "Directory Centre A", "provider_type": "diagnostic_centre",
           "category": "private", "locality": "TT Nagar", "address": None, "phone": None,
           "lat": 23.23, "lon": 77.40, "geo_precision": "approx_locality_centroid"},
    "p3": {"slug": "p3", "name": "Directory Centre B", "provider_type": "diagnostic_centre",
           "category": "private", "locality": "Arera Colony", "address": None, "phone": None,
           "lat": 23.21, "lon": 77.42, "geo_precision": "approx_locality_centroid"},
}
SERVICE = {"key": "mri_brain_plain", "name": "MRI Brain Plain", "category": "MRI",
           "body_part": "Brain", "protocol": "plain", "contrast": False}


def rec(provider_id: str, price: float, **overrides) -> dict:
    base = {
        "id": f"r-{provider_id}-{price}",
        "provider_id": provider_id,
        "service_name_raw": "MRI Brain",
        "standard_price": price,
        "discounted_price": None,
        "price_nature": "published_price_list",
        "source_url": "https://example.org",
        "source_type": "official_website",
        "verification_status": "verified_official_web",
        "confidence": "high",
        "collected_at": "2026-12-20",
        "last_verified_at": "2026-12-20",
        "valid_until": None,
        "match_method": "exact_alias",
        "notes": None,
    }
    base.update(overrides)
    return base


def third_party(provider_id: str, price: float) -> dict:
    return rec(provider_id, price, source_type="third_party_directory",
               verification_status="unverified_third_party", confidence="low",
               source_url="https://directory.example")


def run(records):
    return estimate_from_records(service=SERVICE, request={"city": "Bhopal"}, records=records,
                                 providers=PROVIDERS, today=TODAY, min_providers=3,
                                 freshness_days=180)


def test_min_expected_max_are_medians_of_provider_prices():
    result = run([rec("p1", 6830, discounted_price=4098), rec("p2", 6000, discounted_price=6000),
                  rec("p3", 6000, discounted_price=6000)])
    assert result["status"] == "ok"
    assert result["estimate"]["minimum"] == 4098
    assert result["estimate"]["expected"] == 6000
    assert result["estimate"]["maximum"] == 6000
    assert result["providers_compared"] == 3


def test_single_provider_is_never_presented_as_city_range():
    result = run([rec("p1", 6000)])
    assert result["status"] == "insufficient_verified_data"
    assert result["estimate"] is None
    assert result["confidence"] == "Insufficient verified data"
    assert result["available_provider_prices"][0]["price"] == 6000
    assert "at least 3" in result["insufficient_data_reason"]


def test_two_providers_still_insufficient():
    result = run([rec("p1", 6000), rec("p2", 5000)])
    assert result["status"] == "insufficient_verified_data"
    assert result["estimate"] is None
    assert result["providers_compared"] == 2


def test_expired_records_are_excluded_from_current_estimates():
    records = [
        rec("p1", 6000, valid_until="2025-01-01"),  # expired
        rec("p2", 6000),
        rec("p3", 6000),
        rec("p1", 7000, id="r-expired-2", valid_until="2024-01-01"),
    ]
    result = run(records)
    assert result["status"] == "insufficient_verified_data"
    assert result["providers_compared"] == 2


def test_official_source_wins_over_third_party_for_same_provider():
    records = [
        rec("p1", 6830, discounted_price=4098),
        third_party("p1", 5000),
        rec("p2", 6000),
        rec("p3", 6000),
    ]
    result = run(records)
    prices = {p["provider_slug"]: p["price"] for p in result["providers"]}
    assert prices["p1"] == 4098
    assert result["official_price_count"] == 3


def test_third_party_majority_cannot_earn_high_confidence():
    result = run([rec("p1", 6000), third_party("p2", 6000), third_party("p3", 6000)])
    assert result["confidence_level"] in {"medium", "low"}
    assert result["confidence_level"] != "high"
    assert any("third-party" in basis for basis in result["confidence_basis"])
    assert any("third-party" in warning for warning in result["comparability_warnings"])


def test_confidence_is_low_when_no_official_source_exists():
    result = run([third_party("p1", 6000), third_party("p2", 6000), third_party("p3", 6000)])
    assert result["confidence_level"] == "low"
    assert result["official_price_count"] == 0


def test_confidence_is_high_with_official_fresh_coverage():
    result = run([rec("p1", 6000), rec("p2", 6500), rec("p3", 7000)])
    assert result["confidence_level"] == "high"


def test_stale_prices_reduce_confidence_and_are_flagged():
    stale = rec("p1", 6000, last_verified_at="2025-01-01")
    result = run([stale, rec("p2", 6000), rec("p3", 6000)])
    assert any(p["last_verified_at"] == "2025-01-01" for p in result["providers"])
    assert any("older_than_freshness" in f for p in result["providers"] for f in p["flags"])


def test_identical_prices_are_flagged_not_called_a_market_rate():
    result = run([third_party("p1", 6000), third_party("p2", 6000), third_party("p3", 6000)])
    assert any("does not make it a verified market rate" in w for w in result["comparability_warnings"])


def test_effective_price_prefers_discounted_amount():
    assert effective_price({"standard_price": 6830, "discounted_price": 4098}) == 4098
    assert effective_price({"standard_price": 6830, "discounted_price": None}) == 6830
    assert effective_price({"standard_price": 0, "discounted_price": None}) is None


def test_expiry_helper():
    assert is_expired({"valid_until": "2026-12-19"}, TODAY)
    assert not is_expired({"valid_until": "2026-12-21"}, TODAY)
    assert not is_expired({"valid_until": None}, TODAY)


def test_normalisation_is_stable():
    assert normalize_text("MRI Brain (Plain)") == "mri brain plain"
    assert normalize_text("  CT  Thorax - High Resolution ") == "ct thorax high resolution"


def test_note_about_provider_labelled_estimate_is_exposed():
    indicative = rec("p1", 2500, verification_status="provider_published_indicative",
                     price_nature="published_estimated_price")
    result = run([indicative, rec("p2", 2600), rec("p3", 2700)])
    assert any(p["verification_status"] == "provider_published_indicative" for p in result["providers"])
    assert any("estimated" in w.lower() for w in result["comparability_warnings"])
