from __future__ import annotations

import uuid


def test_analytics_reflects_real_dataset(client, admin_headers):
    data = client.get("/api/v1/admin/analytics", headers=admin_headers).json()
    assert data["pricing_records"]["total"] >= 70
    assert data["providers"]["total"] >= 15
    assert data["catalog_coverage"]["services_without_price"] > 0
    assert "does not display synthetic" in data["note"]


def test_verification_queue_lists_third_party_prices(client, admin_headers):
    data = client.get("/api/v1/admin/pricing/queue", headers=admin_headers).json()
    assert data["pending"] > 0
    statuses = {r["verification_status"] for r in data["records"]}
    assert statuses <= {"lead_unverified", "unverified_third_party", "provider_published_indicative"}
    assert len(data["workflow"]) == 4


def test_admin_can_add_verify_and_audit_a_price(client, admin_headers):
    payload = {
        "provider_slug": "sanket-mri-centre",
        "service_key": "cbc",
        "service_name_raw": "CBC (verified from provider counter)",
        "standard_price": 280,
        "source_url": "https://www.medifee.com/dc/13697-sanket-mri-centre/",
        "source_type": "third_party_directory",
        "verification_status": "unverified_third_party",
        "confidence": "low",
    }
    created = client.post("/api/v1/admin/pricing", json=payload, headers=admin_headers)
    assert created.status_code == 201, created.text
    record_id = created.json()["id"]
    assert created.json()["effective_price"] == 280

    duplicate = client.post("/api/v1/admin/pricing", json=payload, headers=admin_headers)
    assert duplicate.status_code == 400

    verified = client.post(f"/api/v1/admin/pricing/{record_id}/verify",
                           json={"action": "verify", "comment": "Counted at counter 2026-12-20"},
                           headers=admin_headers)
    assert verified.status_code == 200
    assert verified.json()["verification_status"] == "verified_official_web"
    assert verified.json()["last_verified_at"]

    history = client.get(f"/api/v1/admin/pricing/{record_id}/history", headers=admin_headers).json()
    actions = [h["action"] for h in history["history"]]
    assert "created" in actions and "verify" in actions


def test_price_requires_a_source_url(client, admin_headers):
    payload = {
        "provider_slug": "venus-mri-mdct", "service_key": "hba1c",
        "service_name_raw": "HbA1c", "standard_price": 500,
        "source_url": "pulseline://no-source", "source_type": "manual_entry",
    }
    assert client.post("/api/v1/admin/pricing", json=payload, headers=admin_headers).status_code == 400


def test_negative_price_is_rejected_by_validation(client, admin_headers):
    payload = {
        "provider_slug": "venus-mri-mdct", "service_key": "hba1c",
        "service_name_raw": "HbA1c", "standard_price": -5,
        "source_url": "https://example.org", "source_type": "manual_entry",
    }
    assert client.post("/api/v1/admin/pricing", json=payload, headers=admin_headers).status_code == 422


def test_expired_record_never_feeds_a_current_estimate(client, admin_headers):
    before = client.post("/api/v1/costs/estimate", json={"service_key": "hba1c", "city": "Bhopal"}).json()
    assert before["status"] == "insufficient_verified_data"

    payload = {
        "provider_slug": "sanket-mri-centre", "service_key": "hba1c",
        "service_name_raw": "HbA1c (expired card)", "standard_price": 480,
        "source_url": "https://www.medifee.com/dc/13697-sanket-mri-centre/",
        "source_type": "third_party_directory", "verification_status": "verified_official_web",
        "confidence": "high", "valid_until": "2025-01-01",
    }
    created = client.post("/api/v1/admin/pricing", json=payload, headers=admin_headers)
    assert created.status_code == 201
    after = client.post("/api/v1/costs/estimate", json={"service_key": "hba1c", "city": "Bhopal"}).json()
    assert after["status"] == "insufficient_verified_data"
    assert all(p["price"] != 480 for p in after["available_provider_prices"])


def test_quotation_workflow_produces_strongest_status(client, admin_headers):
    quote = client.post("/api/v1/admin/quotes", json={
        "provider_slug": "mediscan-centre", "service_key": "ecg",
        "amount": 350, "inclusions": "12-lead ECG with cardiologist report",
        "valid_until": "2027-03-31", "evidence_url": "https://example.org/quote/123",
        "contact_person": "Front desk",
    }, headers=admin_headers)
    assert quote.status_code == 201, quote.text
    approved = client.post(f"/api/v1/admin/quotes/{quote.json()['id']}/approve", headers=admin_headers)
    assert approved.status_code == 201
    assert approved.json()["status"] == "verified_quotation"

    estimate = client.post("/api/v1/costs/estimate", json={"service_key": "ecg", "city": "Bhopal"}).json()
    assert estimate["official_price_count"] >= 1


def test_sources_registry_lists_retrieval_dates(client, admin_headers):
    data = client.get("/api/v1/admin/sources", headers=admin_headers).json()
    assert len(data["sources"]) >= 11
    choice = next(s for s in data["sources"] if s["id"] == "src-choice-mri")
    assert choice["retrieved_at"] == "2026-12-20"
    assert choice["price_records"] > 0


def test_audit_log_records_admin_actions(client, admin_headers):
    logs = client.get("/api/v1/admin/audit-logs", headers=admin_headers, params={"action": "pricing"}).json()
    assert any(entry["action"].startswith("pricing.") for entry in logs["logs"])


def test_model_registry_reports_insufficient_training(client, admin_headers):
    data = client.get("/api/v1/admin/models", headers=admin_headers).json()
    assert data["current"]["status"] in {"insufficient_data", "not_trained"}
    # XGBoost is exercised as a benchmark even below the training threshold, and is
    # explicitly not served to patients.
    benchmark = data["current"]["metrics"].get("xgboost_benchmark")
    if benchmark:
        assert benchmark["mae"] > 0
        assert "used_for_predictions" not in data["current"] or data["current"]["used_for_predictions"] is False
    if data["versions"]:
        assert data["versions"][0]["sample_count"] >= 70


def test_ai_monitor_counts_escalations(client, admin_headers):
    client.post("/api/v1/assistant/chat", json={"message": "my father has chest pain and is unconscious"})
    data = client.get("/api/v1/admin/ai-monitor", headers=admin_headers).json()
    assert data["emergency_escalations"] >= 1
    assert "by_engine" in data


def test_feedback_queue_and_resolution(client, admin_headers):
    client.post("/api/v1/assistant/feedback", json={"message": "Price source link was broken", "rating": 3})
    items = client.get("/api/v1/admin/feedback", headers=admin_headers).json()["feedback"]
    assert items
    target = items[0]
    resolved = client.post(f"/api/v1/admin/feedback/{target['id']}/resolve", headers=admin_headers)
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"


def test_admin_user_directory_does_not_expose_password_hashes(client, admin_headers):
    data = client.get("/api/v1/admin/users", headers=admin_headers).json()
    assert data["users"]
    assert all("password" not in key.lower() for user in data["users"] for key in user)
