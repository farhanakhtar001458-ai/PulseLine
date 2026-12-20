from __future__ import annotations

import jwt
from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_token
from app.models import User


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip()


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    token = _bearer(authorization)
    if not token:
        raise Unauthorized("Authentication required")
    try:
        payload = decode_token(token, "access")
    except jwt.ExpiredSignatureError:
        raise Unauthorized("Session expired, please sign in again")
    except jwt.InvalidTokenError:
        raise Unauthorized("Invalid credentials")
    user = db.get(User, payload.get("sub"))
    if not user or not user.is_active:
        raise Unauthorized("Account not available")
    return user


def get_optional_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    if not _bearer(authorization):
        return None
    try:
        return get_current_user(authorization, db)
    except (Unauthorized, Forbidden):
        return None


def require_roles(*roles: str):
    def _guard(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise Forbidden("Your role does not permit this action")
        return user

    return _guard


require_admin = require_roles("admin")
require_staff = require_roles("admin", "provider")


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
