"""Family sharing: a patient invites a relative to read part of their account.

Design rules enforced here:

* Sharing is **read-only and one-directional**. A link grants the member no write access; every
  mutation endpoint in the app still scopes on ``user_id == current user``.
* Permissions are per data class (reports / plans / appointments) and can be changed or revoked at
  any time by the owner. Revoking a permission takes effect on the next request, not on the next
  login.
* Invitations are single-use, expire after seven days, and only a SHA-256 digest of the token is
  stored. The plaintext token is returned exactly once, by the request that created it.
* Accepting an invitation never merges accounts: the invited relative gets their own account and
  keeps ownership of their own data.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.v1.plans import _plan_payload
from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import client_ip, get_current_user, get_optional_user
from app.core.errors import Conflict, Forbidden, NotFound
from app.core.security import create_access_token, create_refresh_token, hash_password
from app.models import (
    Appointment,
    ConsentRecord,
    FamilyInvite,
    FamilyLink,
    HealthcarePlan,
    User,
)
from app.schemas.api import (
    AppointmentOut,
    FamilyAcceptOut,
    FamilyInviteAccept,
    FamilyInviteCreated,
    FamilyInviteIn,
    FamilyMemberOut,
    FamilyOverviewOut,
    FamilyPermissions,
    PendingInviteOut,
    TokenPair,
    UserOut,
)
from app.services import report_service

router = APIRouter(prefix="/family", tags=["family"])

INVITE_TTL_DAYS = 7
MAX_ACTIVE_INVITES = 5
MAX_MEMBERS = 8

SHARED_KINDS = {
    "reports": ("can_view_reports", "reports"),
    "plans": ("can_view_plans", "care plans"),
    "appointments": ("can_view_appointments", "appointments"),
}


# ------------------------------------------------------------------------------- helpers
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC so comparisons never raise."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _permissions(link: FamilyLink) -> FamilyPermissions:
    return FamilyPermissions(
        can_view_reports=bool(link.can_view_reports),
        can_view_plans=bool(link.can_view_plans),
        can_view_appointments=bool(link.can_view_appointments),
    )


def _member_out(link: FamilyLink, person: User) -> FamilyMemberOut:
    return FamilyMemberOut(
        link_id=link.id,
        user_id=person.id,
        full_name=person.full_name,
        email=person.email,
        can_view_reports=bool(link.can_view_reports),
        can_view_plans=bool(link.can_view_plans),
        can_view_appointments=bool(link.can_view_appointments),
        since=link.created_at,
    )


def _link_for(db: Session, owner_id: str, member_id: str) -> FamilyLink | None:
    return db.scalar(select(FamilyLink).where(FamilyLink.owner_id == owner_id,
                                              FamilyLink.member_id == member_id))


def _require_shared(db: Session, owner_id: str, member: User, kind: str) -> tuple[FamilyLink, User]:
    link = _link_for(db, owner_id, member.id)
    owner = db.get(User, owner_id)
    if not link or not owner or not owner.is_active:
        raise Forbidden("This account has not shared anything with you")
    permission, label = SHARED_KINDS[kind]
    if not getattr(link, permission):
        raise Forbidden(f"The account owner has not granted access to {label}.")
    return link, owner


# --------------------------------------------------------------------------- overview
@router.get("", response_model=FamilyOverviewOut)
def family_overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owned = db.scalars(select(FamilyLink).where(FamilyLink.owner_id == user.id)
                       .order_by(FamilyLink.created_at)).all()
    members = []
    for link in owned:
        person = db.get(User, link.member_id)
        if person and person.is_active:
            members.append(_member_out(link, person))

    incoming = db.scalars(select(FamilyLink).where(FamilyLink.member_id == user.id)
                          .order_by(FamilyLink.created_at)).all()
    shared_with_me = []
    for link in incoming:
        person = db.get(User, link.owner_id)
        if person and person.is_active:
            shared_with_me.append(_member_out(link, person))

    return FamilyOverviewOut(members=members, shared_with_me=shared_with_me)


# ---------------------------------------------------------------------------- invites
@router.get("/invites", response_model=dict)
def list_invites(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(FamilyInvite).where(FamilyInvite.owner_id == user.id,
                                                 FamilyInvite.revoked_at.is_(None))
                      .order_by(FamilyInvite.created_at.desc())).all()
    now = _now()
    invites = [
        PendingInviteOut(
            id=row.id,
            email=row.email,
            created_at=row.created_at,
            expires_at=row.expires_at,
            expired=(row.accepted_at is None and (_aware(row.expires_at) or now) < now),
            accepted=row.accepted_at is not None,
        )
        for row in rows
    ]
    return {
        "invites": invites,
        "expires_in_days": INVITE_TTL_DAYS,
        "note": "Invitation links are single-use and are never stored in a readable form.",
    }


@router.post("/invites", response_model=FamilyInviteCreated, status_code=201)
def create_invite(payload: FamilyInviteIn, request: Request,
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    if email == user.email.lower():
        raise Conflict("You cannot invite your own account")

    member = db.scalar(select(User).where(User.email == email))
    if member and _link_for(db, user.id, member.id):
        raise Conflict("That person is already in your family")
    if member and member.id == user.id:
        raise Conflict("You cannot invite your own account")

    members = db.scalars(select(FamilyLink).where(FamilyLink.owner_id == user.id)).all()
    if len(members) >= MAX_MEMBERS:
        raise Conflict(f"A family can hold at most {MAX_MEMBERS} members")

    now = _now()
    open_invites = db.scalars(select(FamilyInvite).where(FamilyInvite.owner_id == user.id,
                                                         FamilyInvite.accepted_at.is_(None),
                                                         FamilyInvite.revoked_at.is_(None))).all()
    active = [row for row in open_invites if (_aware(row.expires_at) or now) > now]
    if any(row.email == email for row in active):
        raise Conflict("An active invite for this email already exists. Revoke it to send a new link.")
    if len(active) >= MAX_ACTIVE_INVITES:
        raise Conflict("Too many pending invitations. Revoke one before sending another.")

    token = secrets.token_urlsafe(32)
    invite = FamilyInvite(
        owner_id=user.id,
        email=email,
        token_hash=_digest(token),
        expires_at=now + timedelta(days=INVITE_TTL_DAYS),
    )
    db.add(invite)
    db.flush()
    write_audit(db, actor_id=user.id, action="family.invite", entity="family_invite",
                entity_id=invite.id, meta={"email": email}, ip=client_ip(request))
    db.commit()
    db.refresh(invite)
    return FamilyInviteCreated(
        invite_id=invite.id,
        email=invite.email,
        token=token,
        invite_path=f"/accept-invite?token={token}",
        expires_at=invite.expires_at,
    )


@router.delete("/invites/{invite_id}", status_code=204)
def revoke_invite(invite_id: str, request: Request, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    invite = db.get(FamilyInvite, invite_id)
    if not invite or invite.owner_id != user.id:
        raise NotFound("Invitation not found")
    if invite.revoked_at is None:
        invite.revoked_at = _now()
        write_audit(db, actor_id=user.id, action="family.invite_revoke", entity="family_invite",
                    entity_id=invite.id, ip=client_ip(request))
        db.commit()
    return None


# ---------------------------------------------------------------------------- members
@router.patch("/members/{link_id}", response_model=FamilyMemberOut)
def set_permissions(link_id: str, payload: FamilyPermissions, request: Request,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    link = db.get(FamilyLink, link_id)
    if not link or link.owner_id != user.id:
        raise NotFound("Family member not found")
    link.can_view_reports = payload.can_view_reports
    link.can_view_plans = payload.can_view_plans
    link.can_view_appointments = payload.can_view_appointments
    write_audit(db, actor_id=user.id, action="family.permissions", entity="family_link",
                entity_id=link.id, meta=payload.model_dump(), ip=client_ip(request))
    db.commit()
    db.refresh(link)
    member = db.get(User, link.member_id)
    if not member:
        raise NotFound("Family member not found")
    return _member_out(link, member)


@router.delete("/members/{link_id}", status_code=204)
def remove_member(link_id: str, request: Request, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    link = db.get(FamilyLink, link_id)
    # The owner can remove a member; a member can also leave. Nobody else can touch the link.
    if not link or user.id not in (link.owner_id, link.member_id):
        raise NotFound("Family member not found")
    removed_by = "owner" if user.id == link.owner_id else "member"
    db.delete(link)
    write_audit(db, actor_id=user.id, action="family.remove", entity="family_link",
                entity_id=link_id, meta={"removed_by": removed_by}, ip=client_ip(request))
    db.commit()
    return None


# ----------------------------------------------------------------------------- accept
@router.post("/invites/accept", response_model=FamilyAcceptOut)
def accept_invite(payload: FamilyInviteAccept, request: Request,
                  user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    invite = db.scalar(select(FamilyInvite).where(FamilyInvite.token_hash == _digest(payload.token)))
    if not invite:
        raise NotFound("This invitation link is not valid")
    if invite.revoked_at is not None:
        raise Conflict("This invitation was revoked by the account owner")
    if invite.accepted_at is not None:
        raise Conflict("This invitation has already been used")
    if (_aware(invite.expires_at) or _now()) < _now():
        raise Conflict("This invitation link has expired. Ask for a new one.")

    owner = db.get(User, invite.owner_id)
    if not owner or not owner.is_active:
        raise NotFound("This invitation link is not valid")

    tokens: TokenPair | None = None
    created = False

    if user is not None:
        if user.id == invite.owner_id:
            raise Conflict("This invitation was created by your own account")
        if user.email.lower() != invite.email:
            raise Forbidden("This invitation is for a different email address. "
                            "Sign in with that account, then reopen the link.")
    else:
        if not payload.full_name or not payload.password:
            raise Conflict("Enter your full name and a password to create your account")
        if db.scalar(select(User).where(User.email == invite.email)):
            raise Conflict("An account with this email already exists. Log in first, "
                           "then reopen this invite link.")
        user = User(
            email=invite.email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            role="patient",
        )
        db.add(user)
        db.flush()
        db.add(ConsentRecord(user_id=user.id, consent_type="ai_processing", granted=False))
        db.add(ConsentRecord(user_id=user.id, consent_type="report_analysis", granted=False))
        created = True
        from app.config import get_settings
        tokens = TokenPair(
            access_token=create_access_token(user.id, user.role),
            refresh_token=create_refresh_token(user.id, user.role),
            expires_in=get_settings().access_token_minutes * 60,
        )

    existing_link = _link_for(db, owner.id, user.id)
    if existing_link is None:
        current_count = int(
            db.scalar(
                select(func.count()).select_from(FamilyLink).where(FamilyLink.owner_id == owner.id)
            )
            or 0
        )
        if current_count >= MAX_MEMBERS:
            raise Conflict(f"This account already has the maximum of {MAX_MEMBERS} family members")
        link = FamilyLink(owner_id=owner.id, member_id=user.id)
        db.add(link)
        db.flush()
    else:
        link = existing_link

    claimed = db.execute(
        update(FamilyInvite)
        .where(
            FamilyInvite.id == invite.id,
            FamilyInvite.accepted_at.is_(None),
            FamilyInvite.revoked_at.is_(None),
        )
        .values(accepted_at=_now(), accepted_by=user.id)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise Conflict("This invitation has already been used or revoked")
    write_audit(db, actor_id=user.id, action="family.accept", entity="family_invite",
                entity_id=invite.id, meta={"owner_id": owner.id, "created_account": created},
                ip=client_ip(request))
    db.commit()
    db.refresh(link)
    db.refresh(user)

    return FamilyAcceptOut(
        status="created" if created else "linked",
        user=UserOut.model_validate(user),
        owner=UserOut.model_validate(owner),
        permissions=_permissions(link),
        tokens=tokens,
    )


# ----------------------------------------------------------------------------- shared
@router.get("/shared/{owner_id}/reports", response_model=dict)
def shared_reports(owner_id: str, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    _, owner = _require_shared(db, owner_id, user, "reports")
    reports = report_service.user_reports(db, owner.id)
    return {
        "owner": {"user_id": owner.id, "full_name": owner.full_name},
        "read_only": True,
        "shared": True,
        "reports": [
            {
                "id": report.id,
                "filename": report.filename,
                "status": report.status,
                "content_type": report.content_type,
                "ocr_engine": report.ocr_engine,
                "created_at": report.created_at.isoformat(),
            }
            for report in reports
        ],
    }


@router.get("/shared/{owner_id}/plans", response_model=dict)
def shared_plans(owner_id: str, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    _, owner = _require_shared(db, owner_id, user, "plans")
    plans = db.scalars(select(HealthcarePlan).where(HealthcarePlan.user_id == owner.id)
                       .order_by(HealthcarePlan.created_at.desc())).all()
    payload = []
    for plan in plans:
        item = _plan_payload(db, plan)
        item["created_at"] = plan.created_at.isoformat() if plan.created_at else None
        payload.append(item)
    return {
        "owner": {"user_id": owner.id, "full_name": owner.full_name},
        "read_only": True,
        "shared": True,
        "plans": payload,
    }


@router.get("/shared/{owner_id}/appointments", response_model=dict)
def shared_appointments(owner_id: str, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    _, owner = _require_shared(db, owner_id, user, "appointments")
    rows = db.scalars(select(Appointment).where(Appointment.user_id == owner.id)
                      .order_by(Appointment.scheduled_for)).all()
    return {
        "owner": {"user_id": owner.id, "full_name": owner.full_name},
        "read_only": True,
        "shared": True,
        "appointments": [AppointmentOut.model_validate(row) for row in rows],
    }
