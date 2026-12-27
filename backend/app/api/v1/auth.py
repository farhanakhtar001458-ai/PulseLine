from __future__ import annotations

from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import client_ip, get_current_user
from app.core.errors import AppError, Conflict, Unauthorized
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import ConsentRecord, User
from app.schemas.api import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def check_strength(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes.")
        if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must include at least one letter and one number.")
        return v


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


def _tokens(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_access_token(user.id, user.role),
        refresh_token=create_refresh_token(user.id, user.role),
        expires_in=settings.access_token_minutes * 60,
    )


@router.post("/register", response_model=AuthResponse, status_code=201)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    if not payload.consent_terms:
        raise Conflict("Terms acceptance is required to create an account")
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise Conflict("An account with this email already exists")
    if payload.phone and db.scalar(select(User).where(User.phone == payload.phone)):
        raise Conflict("An account with this phone number already exists")

    user = User(
        email=payload.email.lower(),
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role="patient",  # role escalation is never accepted from a public endpoint
        preferred_language=payload.preferred_language,
    )
    try:
        db.add(user)
        db.flush()
        db.add(ConsentRecord(user_id=user.id, consent_type="terms", granted=True, policy_version="2026-12"))
        db.add(ConsentRecord(user_id=user.id, consent_type="ai_processing",
                             granted=payload.consent_ai_processing, policy_version="2026-12"))
        db.add(ConsentRecord(user_id=user.id, consent_type="report_analysis",
                             granted=False, policy_version="2026-12"))
        write_audit(db, actor_id=user.id, action="auth.register", entity="user", entity_id=user.id,
                    ip=client_ip(request))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("An account with this email or phone number already exists") from exc
    db.refresh(user)
    return AuthResponse(user=UserOut.model_validate(user), tokens=_tokens(user))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        write_audit(db, actor_id=None, action="auth.login_failed", entity="user",
                    ip=client_ip(request))
        db.commit()
        raise Unauthorized("Email or password is incorrect")
    if not user.is_active:
        raise Unauthorized("This account has been disabled")
    user.last_login_at = datetime.now(timezone.utc)
    write_audit(db, actor_id=user.id, action="auth.login", entity="user", entity_id=user.id,
                ip=client_ip(request))
    db.commit()
    return AuthResponse(user=UserOut.model_validate(user), tokens=_tokens(user))


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    try:
        decoded = decode_token(payload.refresh_token, "refresh")
    except jwt.InvalidTokenError:
        raise Unauthorized("Refresh token is invalid or expired")
    user = db.get(User, decoded.get("sub"))
    if not user or not user.is_active:
        raise Unauthorized("Account not available")
    return _tokens(user)


@router.post("/change-password")
def change_password(payload: ChangePasswordRequest, request: Request,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise AppError("Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise AppError("New password must differ from your current password")
    user.password_hash = hash_password(payload.new_password)
    write_audit(db, actor_id=user.id, action="auth.password_changed", entity="user",
                entity_id=user.id, ip=client_ip(request))
    db.commit()
    return {"status": "ok", "message": "Password updated. Sign in again on other devices."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    """Always returns the same non-enumerating status message.

    No outbound SMTP provider is wired in this deployment, so reset requests are logged
    safely for administrator follow-up without disclosing whether the email exists.
    """
    _ = payload.email.lower()
    write_audit(db, actor_id=None, action="auth.password_reset_requested", entity="user",
                ip=client_ip(request))
    db.commit()
    return {
        "status": "email_not_configured",
        "message": (
            "If an account exists for that email, reset support requires email delivery which is "
            "not configured on this deployment. Please contact your PulseLine administrator."
        ),
    }


@router.post("/logout", status_code=204)
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Stateless JWT logout: the client discards its tokens; the event is audited.

    Short-lived access tokens keep the exposure window small. For immediate server-side
    revocation, enable the token deny-list table described in docs/SECURITY.md.
    """
    write_audit(db, actor_id=user.id, action="auth.logout", entity="user", entity_id=user.id,
                ip=client_ip(request))
    db.commit()
    return None


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)
