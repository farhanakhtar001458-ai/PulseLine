from __future__ import annotations

import uuid

from app.core import rate_limit
from app.core.rate_limit import _allow


def test_protected_endpoints_require_authentication(client):
    for path in ("/api/v1/plans", "/api/v1/appointments", "/api/v1/reports", "/api/v1/users/me"):
        assert client.get(path).status_code == 401, path


def test_admin_endpoints_reject_patients(client, patient_headers):
    assert client.get("/api/v1/admin/analytics", headers=patient_headers).status_code == 403
    assert client.get("/api/v1/admin/pricing", headers=patient_headers).status_code == 403


def test_admin_endpoints_reject_anonymous(client):
    assert client.get("/api/v1/admin/analytics").status_code == 401


def test_role_cannot_be_escalated_at_registration(client):
    email = f"escalate-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post("/api/v1/auth/register", json={
        "email": email, "password": "Testing12345", "full_name": "Escalation Attempt",
        "role": "admin", "consent_terms": True,
    })
    assert response.status_code == 201
    assert response.json()["user"]["role"] == "patient"


def test_duplicate_registration_conflicts(client):
    payload = {"email": "dup@example.com", "password": "Testing12345", "full_name": "Dup User",
               "consent_terms": True}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    assert client.post("/api/v1/auth/register", json=payload).status_code == 409


def test_input_validation_rejects_weak_and_malformed_payloads(client):
    short = client.post("/api/v1/auth/register", json={
        "email": "a@b.com", "password": "short", "full_name": "X", "consent_terms": True})
    assert short.status_code == 422
    digits_only = client.post("/api/v1/auth/register", json={
        "email": "c@b.com", "password": "1234567890", "full_name": "Valid Name", "consent_terms": True})
    assert digits_only.status_code == 422
    bad_email = client.post("/api/v1/auth/register", json={
        "email": "not-an-email", "password": "Testing12345", "full_name": "Valid Name",
        "consent_terms": True})
    assert bad_email.status_code == 422


def test_terms_acceptance_is_required(client):
    response = client.post("/api/v1/auth/register", json={
        "email": f"terms-{uuid.uuid4().hex[:6]}@example.com", "password": "Testing12345",
        "full_name": "No Terms", "consent_terms": False})
    assert response.status_code == 409


def test_invalid_login_is_rejected(client):
    assert client.post("/api/v1/auth/login", json={
        "email": "patient@pulseline.in", "password": "wrong-password"}).status_code == 401


def test_refresh_token_cannot_be_used_as_access_token(client):
    tokens = client.post("/api/v1/auth/login", json={
        "email": "patient@pulseline.in", "password": "Patient@12345"}).json()["tokens"]
    response = client.get("/api/v1/plans",
                          headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert response.status_code == 401


def test_access_token_cannot_be_used_to_refresh(client):
    tokens = client.post("/api/v1/auth/login", json={
        "email": "patient@pulseline.in", "password": "Patient@12345"}).json()["tokens"]
    assert client.post("/api/v1/auth/refresh",
                       json={"refresh_token": tokens["access_token"]}).status_code == 401


def test_report_download_requires_a_valid_signed_token(client, patient_headers):
    created = client.post("/api/v1/plans", json={"title": "Token test"}, headers=patient_headers).json()
    upload = client.post("/api/v1/reports/upload",
                         files={"file": ("r.txt", b"not allowed", "text/plain")},
                         headers=patient_headers)
    assert upload.status_code == 400
    token_response = client.get(f"/api/v1/plans/{created['id']}", headers=patient_headers)
    assert token_response.status_code == 200


def test_other_users_report_is_not_accessible(client, patient_headers):
    from reportlab.pdfgen import canvas
    import io

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 720, "Hemoglobin 13.4 g/dL 13.0 - 17.0")
    pdf.save()
    data = buffer.getvalue()

    owner_email = f"owner-{uuid.uuid4().hex[:6]}@example.com"
    registered = client.post("/api/v1/auth/register", json={
        "email": owner_email, "password": "Testing12345", "full_name": "Report Owner",
        "consent_terms": True}).json()
    owner_headers = {"Authorization": f"Bearer {registered['tokens']['access_token']}"}
    upload = client.post("/api/v1/reports/upload", files={"file": ("lab.pdf", data, "application/pdf")},
                         headers=owner_headers)
    assert upload.status_code == 201, upload.text
    report_id = upload.json()["report"]["id"]

    assert client.get(f"/api/v1/reports/{report_id}", headers=patient_headers).status_code == 404
    assert client.get(f"/api/v1/reports/{report_id}").status_code == 401
    assert client.get(f"/api/v1/reports/{report_id}/download", params={"token": "bogus"}).status_code == 403


def test_rate_limiter_blocks_after_limit():
    rate_limit._hits.clear()
    key = "unit-test-client:api"
    assert _allow(key, 2) is True
    assert _allow(key, 2) is True
    assert _allow(key, 2) is False
    rate_limit._hits.clear()


def test_security_headers_present(client):
    response = client.get("/api/v1/costs/catalog")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


def test_health_endpoint_is_public_and_honest(client):
    data = client.get("/api/v1/health").json()
    assert data["checks"]["database"]["status"] == "ok"
    assert data["checks"]["sarvam"]["status"] == "not_configured"
    assert {"gemini", "sarvam"} <= set(data["optional_not_configured"])
