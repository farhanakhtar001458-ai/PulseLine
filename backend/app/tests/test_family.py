"""Family sharing: invite lifecycle, permissions, and read-only guarantees.

Every test creates its own accounts: invites are single-use and per-email, so shared fixtures
would make the suite order-dependent.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import FamilyInvite, FamilyLink, MedicalReport, User


def _register(client, name: str = "Family Tester", password: str = "Family@12345") -> dict:
    email = f"family-{uuid.uuid4().hex[:10]}@example.in"
    response = client.post("/api/v1/auth/register", json={
        "email": email, "password": password, "full_name": name, "consent_terms": True,
    })
    assert response.status_code == 201, response.text
    body = response.json()
    return {"email": email, "password": password,
            "headers": {"Authorization": f"Bearer {body['tokens']['access_token']}"},
            "id": body["user"]["id"]}


def _invite(client, owner: dict, email: str) -> dict:
    response = client.post("/api/v1/family/invites", json={"email": email},
                           headers=owner["headers"])
    assert response.status_code == 201, response.text
    return response.json()


def _link(client, owner: dict, relative: dict) -> dict:
    """Invite ``relative`` and accept while signed in; returns the member's link row."""
    token = _invite(client, owner, relative["email"])["token"]
    accepted = client.post("/api/v1/family/invites/accept", json={"token": token},
                           headers=relative["headers"])
    assert accepted.status_code == 200, accepted.text
    overview = client.get("/api/v1/family", headers=owner["headers"]).json()
    return next(member for member in overview["members"] if member["user_id"] == relative["id"])


def _pair(client) -> tuple[dict, dict]:
    return _register(client, "Owner Account"), _register(client, "Relative Account")


# --------------------------------------------------------------------------- invites
def test_invite_returns_a_one_time_token_and_a_path(client):
    owner = _register(client)
    email = f"invitee-{uuid.uuid4().hex[:8]}@example.in"
    body = _invite(client, owner, email)
    assert body["email"] == email
    assert body["invite_path"] == f"/accept-invite?token={body['token']}"
    assert len(body["token"]) >= 32
    assert "shown once" in body["note"]

    expires = datetime.fromisoformat(body["expires_at"])
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    assert timedelta(days=6, hours=23) < expires - datetime.now(timezone.utc) <= timedelta(days=7)


def test_only_a_digest_of_the_token_is_stored(client, db):
    owner = _register(client)
    email = f"hashed-{uuid.uuid4().hex[:8]}@example.in"
    token = _invite(client, owner, email)["token"]
    row = db.scalar(select(FamilyInvite).where(FamilyInvite.email == email))
    assert row is not None
    assert row.token_hash != token
    assert len(row.token_hash) == 64
    assert token not in row.token_hash


def test_invites_are_listed_with_expiry_state(client):
    owner = _register(client)
    email = f"listed-{uuid.uuid4().hex[:8]}@example.in"
    _invite(client, owner, email)
    body = client.get("/api/v1/family/invites", headers=owner["headers"]).json()
    row = next(item for item in body["invites"] if item["email"] == email)
    assert row["expired"] is False
    assert row["accepted"] is False
    assert body["expires_in_days"] == 7


def test_inviting_yourself_is_refused(client):
    owner = _register(client)
    response = client.post("/api/v1/family/invites", json={"email": owner["email"]},
                           headers=owner["headers"])
    assert response.status_code == 409


def test_duplicate_active_invite_is_refused(client):
    owner = _register(client)
    email = f"dupe-{uuid.uuid4().hex[:8]}@example.in"
    _invite(client, owner, email)
    assert client.post("/api/v1/family/invites", json={"email": email},
                       headers=owner["headers"]).status_code == 409


def test_inviting_an_existing_member_is_refused(client):
    owner, relative = _pair(client)
    _link(client, owner, relative)
    response = client.post("/api/v1/family/invites", json={"email": relative["email"]},
                           headers=owner["headers"])
    assert response.status_code == 409
    assert "already in your family" in response.json()["error"]["message"]


def test_accept_with_an_unknown_token_is_not_found(client):
    response = client.post("/api/v1/family/invites/accept",
                           json={"token": "x" * 40, "full_name": "Nobody", "password": "Passw0rd1"})
    assert response.status_code == 404


def test_accept_requires_a_strong_password_for_a_new_account(client):
    owner = _register(client)
    email = f"weakpass-{uuid.uuid4().hex[:8]}@example.in"
    token = _invite(client, owner, email)["token"]
    same_as_email = client.post("/api/v1/family/invites/accept",
                                json={"token": token, "full_name": "Weak", "password": "12345678"})
    assert same_as_email.status_code == 422
    missing = client.post("/api/v1/family/invites/accept", json={"token": token})
    assert missing.status_code == 409


# ---------------------------------------------------------------------------- accept
def test_accept_creates_a_new_account_and_returns_tokens(client, db):
    owner = _register(client)
    email = f"newjoin-{uuid.uuid4().hex[:8]}@example.in"
    token = _invite(client, owner, email)["token"]

    response = client.post("/api/v1/family/invites/accept",
                           json={"token": token, "full_name": "New Relative",
                                 "password": "Relative1"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "created"
    assert body["user"]["email"] == email
    assert body["owner"]["id"] == owner["id"]
    assert body["permissions"] == {"can_view_reports": True, "can_view_plans": True,
                                   "can_view_appointments": True}
    assert body["tokens"]["access_token"]

    member = db.scalar(select(User).where(User.email == email))
    assert member is not None
    link = db.scalar(select(FamilyLink).where(FamilyLink.member_id == member.id,
                                              FamilyLink.owner_id == owner["id"]))
    assert link is not None

    member_headers = {"Authorization": f"Bearer {body['tokens']['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=member_headers).json()["email"] == email

    again = client.post("/api/v1/family/invites/accept", json={"token": token})
    assert again.status_code == 409
    assert "already been used" in again.json()["error"]["message"]


def test_signed_in_member_accepts_without_a_password(client):
    owner, relative = _pair(client)
    token = _invite(client, owner, relative["email"])["token"]
    response = client.post("/api/v1/family/invites/accept", json={"token": token},
                           headers=relative["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "linked"
    assert body["tokens"] is None
    assert body["user"]["email"] == relative["email"]


def test_a_different_signed_in_user_cannot_take_the_invite(client):
    owner, relative = _pair(client)
    token = _invite(client, owner, f"someone-else-{uuid.uuid4().hex[:8]}@example.in")["token"]
    response = client.post("/api/v1/family/invites/accept", json={"token": token},
                           headers=relative["headers"])
    assert response.status_code == 403
    assert "different email" in response.json()["error"]["message"]


def test_existing_account_must_log_in_instead_of_being_recreated(client):
    owner, relative = _pair(client)
    token = _invite(client, owner, relative["email"])["token"]
    response = client.post("/api/v1/family/invites/accept",
                           json={"token": token, "full_name": "Imposter", "password": "Imposter1"})
    assert response.status_code == 409
    assert "Log in first" in response.json()["error"]["message"]


def test_expired_and_revoked_invites_are_refused(client, db):
    owner = _register(client)
    email = f"expired-{uuid.uuid4().hex[:8]}@example.in"
    token = _invite(client, owner, email)["token"]
    row = db.scalar(select(FamilyInvite).where(FamilyInvite.email == email))
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    response = client.post("/api/v1/family/invites/accept",
                           json={"token": token, "full_name": "Late Person",
                                 "password": "Late12345"})
    assert response.status_code == 409
    assert "expired" in response.json()["error"]["message"]

    email2 = f"revoked-{uuid.uuid4().hex[:8]}@example.in"
    created = _invite(client, owner, email2)
    assert client.delete(f"/api/v1/family/invites/{created['invite_id']}",
                         headers=owner["headers"]).status_code == 204
    response = client.post("/api/v1/family/invites/accept",
                           json={"token": created["token"], "full_name": "Revoked Person",
                                 "password": "Revoked123"})
    assert response.status_code == 409
    assert "revoked" in response.json()["error"]["message"]


def test_revoke_requires_ownership(client):
    owner, relative = _pair(client)
    created = _invite(client, owner, f"revoke-owned-{uuid.uuid4().hex[:8]}@example.in")
    assert client.delete(f"/api/v1/family/invites/{created['invite_id']}",
                         headers=relative["headers"]).status_code == 404
    assert client.delete(f"/api/v1/family/invites/{created['invite_id']}",
                         headers=owner["headers"]).status_code == 204


# --------------------------------------------------------------------------- sharing
def test_shared_data_is_read_only_and_permission_scoped(client):
    owner, relative = _pair(client)
    link = _link(client, owner, relative)

    plan = client.post("/api/v1/plans", json={"title": "Annual check-up", "budget": 5000},
                       headers=owner["headers"]).json()
    appointment = client.post("/api/v1/appointments", json={
        "title": "Physiotherapy", "scheduled_for": "2027-01-14T10:30:00Z",
    }, headers=owner["headers"])
    assert appointment.status_code == 201, appointment.text

    member_view = client.get("/api/v1/family", headers=relative["headers"]).json()
    shared = next(item for item in member_view["shared_with_me"] if item["user_id"] == owner["id"])
    assert shared["link_id"] == link["link_id"]

    plans = client.get(f"/api/v1/family/shared/{owner['id']}/plans", headers=relative["headers"])
    assert plans.status_code == 200
    assert plans.json()["read_only"] is True
    assert plans.json()["plans"][0]["id"] == plan["id"]

    appointments = client.get(f"/api/v1/family/shared/{owner['id']}/appointments",
                              headers=relative["headers"]).json()
    assert appointments["appointments"][0]["title"] == "Physiotherapy"

    reports = client.get(f"/api/v1/family/shared/{owner['id']}/reports", headers=relative["headers"])
    assert reports.status_code == 200
    assert reports.json()["reports"] == []

    assert client.put(f"/api/v1/plans/{plan['id']}", json={"title": "Hijacked"},
                      headers=relative["headers"]).status_code == 404
    assert client.delete(f"/api/v1/appointments/{appointments['appointments'][0]['id']}",
                         headers=relative["headers"]).status_code == 404

    patched = client.patch(f"/api/v1/family/members/{link['link_id']}",
                           json={"can_view_reports": True, "can_view_plans": False,
                                 "can_view_appointments": True},
                           headers=owner["headers"])
    assert patched.status_code == 200
    assert patched.json()["can_view_plans"] is False

    blocked = client.get(f"/api/v1/family/shared/{owner['id']}/plans", headers=relative["headers"])
    assert blocked.status_code == 403
    assert "has not granted access to care plans" in blocked.json()["error"]["message"]
    assert client.get(f"/api/v1/family/shared/{owner['id']}/reports",
                      headers=relative["headers"]).status_code == 200

    assert client.delete(f"/api/v1/family/members/{link['link_id']}",
                         headers=owner["headers"]).status_code == 204
    for kind in ("reports", "plans", "appointments"):
        assert client.get(f"/api/v1/family/shared/{owner['id']}/{kind}",
                          headers=relative["headers"]).status_code == 403


def test_member_can_leave_and_outsiders_cannot_remove(client):
    owner, relative = _pair(client)
    link = _link(client, owner, relative)
    stranger = _register(client)
    assert client.delete(f"/api/v1/family/members/{link['link_id']}",
                         headers=stranger["headers"]).status_code == 404
    assert client.delete(f"/api/v1/family/members/{link['link_id']}",
                         headers=relative["headers"]).status_code == 204
    assert client.get(f"/api/v1/family/shared/{owner['id']}/reports",
                      headers=relative["headers"]).status_code == 403


def test_outsiders_and_anonymous_callers_get_nothing(client):
    owner = _register(client)
    stranger = _register(client)
    for kind in ("reports", "plans", "appointments"):
        assert client.get(f"/api/v1/family/shared/{owner['id']}/{kind}",
                          headers=stranger["headers"]).status_code == 403
        assert client.get(f"/api/v1/family/shared/{owner['id']}/{kind}").status_code == 401


def test_shared_report_listing_carries_the_real_file(client, db):
    owner, relative = _pair(client)
    _link(client, owner, relative)
    db.add(MedicalReport(user_id=owner["id"], filename="cbc-report.pdf",
                         content_type="application/pdf", status="processed",
                         storage_key=f"reports/{owner['id']}/cbc-report.pdf"))
    db.commit()

    body = client.get(f"/api/v1/family/shared/{owner['id']}/reports",
                      headers=relative["headers"]).json()
    assert [row["filename"] for row in body["reports"]] == ["cbc-report.pdf"]
    assert body["owner"]["user_id"] == owner["id"]
    assert body["shared"] is True


def test_family_endpoints_require_authentication(client):
    assert client.get("/api/v1/family").status_code == 401
    assert client.get("/api/v1/family/invites").status_code == 401
    assert client.post("/api/v1/family/invites",
                       json={"email": "x@example.in"}).status_code == 401
