"""API contract: new intelligence routes, and the old ones unchanged."""
from __future__ import annotations

from sqlalchemy import text

from app.services import pricing_service

INTELLIGENCE_KEYS = {
    "status", "service", "service_key", "city", "state", "currency", "label", "range_inr",
    "model_range", "verified_range", "model", "sample_count", "service_record_count",
    "unique_services", "data_freshness", "confidence", "provenance", "trust_tiers",
    "estimated_vs_observed", "explanation", "comparison", "limitations", "engine",
    "feature_schema", "research_benchmark", "served_for_estimates",
}


def _api(client, path):
    response = client.get(f"/api/v1{path}")
    return response


def test_intelligence_route_returns_the_full_contract(client):
    response = _api(client, "/costs/intelligence?service_key=ct_brain_plain&city=Bhopal")
    assert response.status_code == 200, response.text
    data = response.json()
    assert INTELLIGENCE_KEYS <= set(data)
    assert data["currency"] == "INR"
    assert data["status"] in {"ok", "insufficient_data", "no_data"}
    assert data["range_inr"] is None or data["range_inr"]["currency"] == "INR"
    assert data["confidence"]["level"] in {"high", "medium", "low", "insufficient"}
    assert data["service_record_count"] >= 1
    assert data["data_freshness"]["records"] == data["service_record_count"]
    assert data["limitations"], "every answer must state its limits"
    assert data["research_benchmark"]["served_for_estimates"] is False
    assert data["research_benchmark"]["currency"] == "USD"
    assert data["engine"]["upstream_license"] == "MIT"
    assert data["feature_schema"]["target"] == "effective_price_inr"


def test_intelligence_is_never_served_as_a_model_at_74_records(client):
    data = _api(client, "/costs/intelligence?service_key=ct_brain_plain").json()
    assert data["served_for_estimates"] is False
    assert data["model_range"] is None
    assert data["model"]["served_for_estimates"] is False
    assert any("below 300 records" in note for note in data["limitations"])
    assert data["range_inr"]["label"] == "published_price_range"


def test_unknown_service_is_404_and_never_guessed(client):
    response = _api(client, "/costs/intelligence?service_key=definitely_not_a_service")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_unverifiable_procedure_reports_no_data(client, db):
    key = db.execute(text(
        "SELECT s.key FROM services s LEFT JOIN pricing_records pr ON pr.service_id = s.id "
        "GROUP BY s.key HAVING COUNT(pr.id) = 0 LIMIT 1"
    )).scalar_one()
    data = _api(client, f"/costs/intelligence?service_key={key}").json()
    assert data["status"] == "no_data"
    assert data["range_inr"] is None
    assert data["service_record_count"] == 0
    assert "does not invent a price" in data["message"]


def test_third_party_only_procedure_never_claims_a_verified_range(client, db):
    key = db.execute(text(
        "SELECT s.key FROM pricing_records pr JOIN services s ON s.id = pr.service_id "
        "GROUP BY s.key "
        "HAVING SUM(CASE WHEN pr.verification_status = 'unverified_third_party' THEN 1 ELSE 0 END)"
        " = COUNT(*) AND COUNT(*) >= 2 LIMIT 1"
    )).scalar_one_or_none()
    if key is None:  # the seeded dataset changed; nothing to assert
        return
    data = _api(client, f"/costs/intelligence?service_key={key}").json()
    assert data["trust_tiers"]["verified_official_web"] == 0
    assert data["verified_range"] is None or data["verified_range"]["source"] != "verified_prices"


def test_trust_tiers_are_counted_from_records(client, db):
    data = _api(client, "/costs/intelligence?service_key=ct_brain_plain").json()
    total = sum(data["trust_tiers"].values())
    assert total == data["service_record_count"]
    assert set(data["trust_tiers"]) == {"verified_official_web", "provider_published_indicative",
                                       "unverified_third_party"}


def test_model_comparison_reports_the_gate(client):
    data = _api(client, "/costs/model-comparison").json()
    gate = data["gate"]
    assert gate["min_samples"] == 300
    assert gate["min_services"] == 25
    assert gate["meets_threshold"] is False
    assert gate["served_for_estimates"] is False
    assert data["models"]["median_baseline"]["available"] is True
    assert "xgboost" in data["models"]
    assert data["message"]


def test_engine_status_is_read_only_and_honest(client):
    data = _api(client, "/costs/engine-status").json()
    assert data["currency"] == "INR"
    assert data["served_for_estimates"] is False
    assert data["status"] in {"not_trained", "insufficient_data", "trained"}
    assert data["gate"]["min_samples"] == 300


def test_existing_estimate_response_is_unchanged(client, db):
    response = client.post("/api/v1/costs/estimate",
                           json={"service_key": "mri_brain_plain", "city": "Bhopal"})
    assert response.status_code == 200, response.text
    data = response.json()
    direct = pricing_service.estimate(db, {"service_key": "mri_brain_plain", "city": "Bhopal"},
                                      min_providers=3, freshness_days=180)
    assert data["status"] == direct["status"]
    if direct["estimate"]:
        assert data["estimate"] == direct["estimate"]
    assert data["currency"] == "INR"
    # the intelligence work added no key to this response
    assert "range_inr" not in data
    assert {"status", "service", "estimate", "confidence", "providers", "disclaimer"} <= set(data)


def test_existing_catalog_and_modelled_routes_still_answer(client):
    catalog = _api(client, "/costs/catalog")
    assert catalog.status_code == 200
    payload = catalog.json()
    assert {"categories", "services", "locations", "currency", "dataset_version"} <= set(payload)
    assert payload["currency"] == "INR"
    assert len(payload["services"]) >= 80

    modelled = _api(client, "/costs/modelled?service_key=mri_brain_plain&city=Bhopal")
    assert modelled.status_code == 200, modelled.text
    body = modelled.json()
    assert body["label"] == "modelled_estimate"
    assert "facilities" in body and "summary" in body


def test_existing_benchmark_route_still_answers(client):
    response = _api(client, "/costs/benchmark?service_key=mri_brain_plain")
    assert response.status_code == 200
    body = response.json()
    assert {"scope", "national_benchmark", "directory", "verified_provider_prices"} <= set(body)
