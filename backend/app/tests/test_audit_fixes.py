from __future__ import annotations

import io
from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.config import Settings
from app.models import (
    AIConversation,
    Appointment,
    ConsentRecord,
    Feedback,
    HealthcarePlan,
    HealthcarePlanItem,
    PricingRecord,
    PricingSource,
    Provider,
    Service,
    User,
    UserExpense,
)


def test_production_settings_reject_default_secret_and_sqlite():
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret="dev-only-insecure-secret-change-me", database_url="postgresql://u:p@h/db")
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret="x" * 40, database_url="sqlite:///tmp/test.db")
    valid = Settings(environment="production", jwt_secret="x" * 40, database_url="postgresql://u:p@h/db")
    assert not valid.is_sqlite


def test_costs_search_works_on_sqlite_with_wildcards(client):
    r1 = client.get("/api/v1/costs/provider-records", params={"q": "MRI"})
    assert r1.status_code == 200
    assert "results" in r1.json()

    # Escaped SQL LIKE wildcard must not throw 500 or match everything unexpectedly
    r2 = client.get("/api/v1/costs/provider-records", params={"q": "%_"})
    assert r2.status_code == 200
    assert r2.json()["total"] == 0

    r3 = client.get("/api/v1/costs/reference-rates", params={"q": "MRI"})
    assert r3.status_code == 200


def test_admin_verify_assigns_accurate_status_and_tracks_previous(client, admin_headers, db):
    provider = db.scalar(select(Provider).limit(1))
    service = db.scalar(select(Service).limit(1))
    src = PricingSource(
        id="src-audit-third-party",
        publisher="Directory Test",
        title="Directory",
        url="https://example.org/dir",
        source_type="third_party_directory",
        retrieved_at=date.today().isoformat(),
    )
    db.add(src)
    db.flush()
    rec = PricingRecord(
        provider_id=provider.id,
        service_id=service.id,
        service_name_raw="Audit Test Scan",
        service_category=service.category,
        standard_price=1500,
        price_nature="third_party_listing",
        source_id=src.id,
        source_url="https://example.org/dir",
        source_type="third_party_directory",
        verification_status="unverified_third_party",
        confidence="low",
        collected_at=date.today().isoformat(),
        last_verified_at=date.today().isoformat(),
    )
    db.add(rec)
    db.commit()

    # Verify non-official source MUST become admin_verified, NOT verified_official_web
    res = client.post(
        f"/api/v1/admin/pricing/{rec.id}/verify",
        headers=admin_headers,
        json={"action": "verify", "comment": "Checked"},
    )
    assert res.status_code == 200
    assert res.json()["verification_status"] == "admin_verified"

    # Reject should record accurate previous_status in history
    upd = client.put(
        f"/api/v1/admin/pricing/{rec.id}",
        headers=admin_headers,
        json={"verification_status": "expired"},
    )
    assert upd.status_code == 200
    hist = client.get(f"/api/v1/admin/pricing/{rec.id}/history", headers=admin_headers)
    assert hist.status_code == 200
    entries = hist.json()["history"]
    assert entries[-1]["previous_status"] == "admin_verified"
    assert entries[-1]["new_status"] == "expired"


def test_comparison_prefers_official_over_third_party(client, db):
    service = db.scalar(select(Service).where(Service.key == "mri_brain_plain"))
    two_providers = db.scalars(select(Provider).limit(2)).all()
    assert service and len(two_providers) == 2
    provider, other_provider = two_providers
    # Remove existing records for this provider+service to isolate the ranking check
    for existing in db.scalars(
        select(PricingRecord).where(
            PricingRecord.provider_id == provider.id,
            PricingRecord.service_id == service.id,
        )
    ).all():
        db.delete(existing)
    db.flush()

    s_off = PricingSource(
        id="src-rank-official",
        publisher="Official",
        title="Official",
        url="https://example.org/official",
        source_type="official_website",
        retrieved_at="2026-12-01",
    )
    s_tp = PricingSource(
        id="src-rank-tp",
        publisher="ThirdParty",
        title="ThirdParty",
        url="https://example.org/tp",
        source_type="third_party_directory",
        retrieved_at="2026-12-20",
    )
    db.add_all([s_off, s_tp])
    db.flush()
    db.add_all([
        PricingRecord(
            provider_id=provider.id, service_id=service.id, service_name_raw="MRI Brain Plain",
            service_category=service.category, standard_price=4200, price_nature="published_price_list",
            source_id=s_off.id, source_url=s_off.url, source_type="official_website",
            verification_status="verified_official_web", confidence="high",
            collected_at="2026-12-01", last_verified_at="2026-12-01",
        ),
        PricingRecord(
            provider_id=provider.id, service_id=service.id, service_name_raw="MRI Brain Plain",
            service_category=service.category, standard_price=6900, price_nature="third_party_listing",
            source_id=s_tp.id, source_url=s_tp.url, source_type="third_party_directory",
            verification_status="unverified_third_party", confidence="low",
            collected_at="2026-12-20", last_verified_at="2026-12-20",
        ),
    ])
    db.commit()

    res = client.post(
        "/api/v1/comparison/hospitals",
        json={"service_key": service.key, "provider_ids": [provider.id, other_provider.id]},
    )
    assert res.status_code == 200
    row = next(r for r in res.json()["providers"] if r["id"] == provider.id)
    assert row["price"]["type"] == "official"
    assert row["price"]["price"] == 4200


def test_plan_totals_do_not_double_count_linked_expense(client, patient_headers, db):
    plan_res = client.post("/api/v1/plans", headers=patient_headers, json={"title": "Test Plan", "budget": 0})
    assert plan_res.status_code == 201
    plan = plan_res.json()
    assert plan["totals"]["remaining"] == 0

    item_res = client.post(
        f"/api/v1/plans/{plan['id']}/items",
        headers=patient_headers,
        json={"kind": "test", "title": "CBC", "estimated_cost": 500, "actual_cost": 450},
    )
    assert item_res.status_code == 201
    item_id = item_res.json()["items"][0]["id"]

    exp_res = client.post(
        "/api/v1/expenses",
        headers=patient_headers,
        json={"label": "CBC bill", "category": "test", "amount": 450, "kind": "actual", "plan_item_id": item_id},
    )
    assert exp_res.status_code == 201

    get_plan = client.get(f"/api/v1/plans/{plan['id']}", headers=patient_headers)
    assert get_plan.json()["totals"]["actual"] == 450


def test_report_upload_rejects_bad_magic_bytes(client, patient_headers):
    fake_pdf = io.BytesIO(b"not actually a pdf file")
    res = client.post(
        "/api/v1/reports/upload",
        headers=patient_headers,
        files={"file": ("fake.pdf", fake_pdf, "application/pdf")},
    )
    assert res.status_code in (400, 422)


def test_account_deletion_removes_orphaned_conversations_and_feedback(client, db):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "delete-audit@example.com",
            "password": "Password123",
            "full_name": "Delete Audit",
            "consent_terms": True,
        },
    )
    assert reg.status_code == 201
    uid = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {reg.json()['tokens']['access_token']}"}

    db.add(AIConversation(user_id=uid, title="Private chat"))
    db.add(Feedback(user_id=uid, kind="bug", message="Hello"))
    db.commit()

    # Check terms consent was persisted
    consents = client.get("/api/v1/users/me/consents", headers=headers).json()["consents"]
    assert any(c["consent_type"] == "terms" and c["granted"] for c in consents)

    # Update profile name via new PATCH /users/me
    patch = client.patch("/api/v1/users/me", headers=headers, json={"full_name": "Updated Name"})
    assert patch.status_code == 200
    assert patch.json()["full_name"] == "Updated Name"

    del_res = client.delete("/api/v1/users/me", headers=headers)
    assert del_res.status_code == 204
    db.expire_all()
    assert db.scalars(select(AIConversation).where(AIConversation.user_id == uid)).all() == []
    assert db.scalars(select(Feedback).where(Feedback.user_id == uid)).all() == []
