from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import client_ip, get_current_user
from app.core.errors import Conflict
from app.models import (
    AIConversation,
    ConsentRecord,
    CostPrediction,
    Feedback,
    HealthProfile,
    User,
)
from app.schemas.api import ConsentIn, HealthProfileIn, HealthProfileOut, UserOut

router = APIRouter(prefix="/users", tags=["users"])


class UserUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=24)
    preferred_language: str | None = Field(default=None, pattern="^(en|hi|hinglish)$")


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut)
def update_me(payload: UserUpdateIn, request: Request,
              user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    if "phone" in changes and changes["phone"]:
        phone = changes["phone"].strip()
        other = db.scalar(select(User).where(User.phone == phone, User.id != user.id))
        if other:
            raise Conflict("An account with this phone number already exists")
        user.phone = phone
    elif "phone" in changes:
        user.phone = None
    if "full_name" in changes and changes["full_name"] is not None:
        user.full_name = changes["full_name"].strip()
    if "preferred_language" in changes and changes["preferred_language"] is not None:
        user.preferred_language = changes["preferred_language"]
    write_audit(db, actor_id=user.id, action="user.update", entity="user",
                entity_id=user.id, ip=client_ip(request), meta={"fields": sorted(changes.keys())})
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/me/health-profile", response_model=HealthProfileOut | None)
def get_health_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = db.scalar(select(HealthProfile).where(HealthProfile.user_id == user.id))
    return HealthProfileOut.model_validate(profile) if profile else None


@router.put("/me/health-profile", response_model=HealthProfileOut)
def upsert_health_profile(payload: HealthProfileIn, request: Request,
                          user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = db.scalar(select(HealthProfile).where(HealthProfile.user_id == user.id))
    if not profile:
        profile = HealthProfile(user_id=user.id)
        db.add(profile)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)
    write_audit(db, actor_id=user.id, action="health_profile.update", entity="health_profile",
                entity_id=profile.user_id, ip=client_ip(request))
    db.commit()
    db.refresh(profile)
    return HealthProfileOut.model_validate(profile)


@router.get("/me/consents")
def list_consents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ConsentRecord).where(ConsentRecord.user_id == user.id)
                      .order_by(ConsentRecord.created_at.desc())).all()
    latest: dict[str, dict] = {}
    for row in rows:
        latest.setdefault(row.consent_type, {
            "consent_type": row.consent_type, "granted": row.granted,
            "policy_version": row.policy_version,
            "updated_at": row.created_at.isoformat() if row.created_at else None,
        })
    return {"consents": list(latest.values()),
            "note": "Consents are additive records: every change is kept for audit purposes."}


@router.post("/me/consents", status_code=201)
def record_consent(payload: ConsentIn, request: Request, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    policy_version = getattr(payload, "policy_version", None) or "2026-12"
    record = ConsentRecord(
        user_id=user.id,
        consent_type=payload.consent_type,
        granted=payload.granted,
        policy_version=policy_version,
    )
    db.add(record)
    write_audit(db, actor_id=user.id, action="consent.update", entity="consent",
                meta={"type": payload.consent_type, "granted": payload.granted,
                      "policy_version": policy_version},
                ip=client_ip(request))
    db.commit()
    return {
        "consent_type": record.consent_type,
        "granted": record.granted,
        "policy_version": record.policy_version,
        "created_at": record.created_at.isoformat(),
    }


@router.delete("/me", status_code=204)
def delete_account(request: Request, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Data-deletion workflow.

    Cascades remove plans, appointments, reports, conversations, predictions and expenses.
    Feedback rows are anonymised (user_id set to NULL). Report files on disk are removed by
    the reports service. Kept: audit log entries (needed for security accountability) with
    only a one-way SHA-256 digest of the account id.
    """
    from app.services import report_service

    for report in report_service.user_reports(db, user.id):
        report_service.delete_file(db, report)
    for convo in db.scalars(select(AIConversation).where(AIConversation.user_id == user.id)).all():
        db.delete(convo)
    for pred in db.scalars(select(CostPrediction).where(CostPrediction.user_id == user.id)).all():
        db.delete(pred)
    for fb in db.scalars(select(Feedback).where(Feedback.user_id == user.id)).all():
        fb.user_id = None
    db.flush()
    user_digest = hashlib.sha256(user.id.encode("utf-8")).hexdigest()[:16]
    write_audit(db, actor_id=None, action="account.delete", entity="user",
                meta={"account_sha256": user_digest}, ip=client_ip(request))
    db.delete(user)
    db.commit()
    return None
