from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import client_ip, get_current_user
from app.models import ConsentRecord, HealthProfile, User
from app.schemas.api import ConsentIn, HealthProfileIn, HealthProfileOut, UserOut

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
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
    record = ConsentRecord(user_id=user.id, consent_type=payload.consent_type, granted=payload.granted)
    db.add(record)
    write_audit(db, actor_id=user.id, action="consent.update", entity="consent",
                meta={"type": payload.consent_type, "granted": payload.granted}, ip=client_ip(request))
    db.commit()
    return {"consent_type": record.consent_type, "granted": record.granted,
            "created_at": record.created_at.isoformat()}


@router.delete("/me", status_code=204)
def delete_account(request: Request, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Data-deletion workflow.

    Cascades remove plans, appointments, reports, conversations and expenses. Report files
    on disk are removed by the reports service. Kept: audit log entries (needed for
    security accountability) with the account reference anonymised.
    """
    from app.services import report_service

    for report in report_service.user_reports(db, user.id):
        report_service.delete_file(db, report)
    db.flush()
    write_audit(db, actor_id=None, action="account.delete", entity="user", meta={"user_id": user.id},
                ip=client_ip(request))
    db.delete(user)
    db.commit()
    return None
