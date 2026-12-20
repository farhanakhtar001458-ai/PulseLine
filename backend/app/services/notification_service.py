"""In-app notifications plus an optional Firebase Cloud Messaging push hook.

FCM is only attempted when FIREBASE_SERVICE_ACCOUNT is configured; the response says
plainly whether a push was actually sent, so the UI never implies a delivery that did
not happen.
"""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Notification, User

settings = get_settings()


def push_status() -> dict:
    return {
        "configured": bool(settings.firebase_service_account_json),
        "status": "configured" if settings.firebase_service_account_json else "not_configured",
        "detail": ("FCM credentials present. Device-token registration is handled by the mobile app."
                   if settings.firebase_service_account_json else
                   "No FCM credentials: reminders are delivered in-app only."),
    }


def create_notification(db: Session, user: User, *, title: str, body: str,
                        kind: str = "reminder") -> Notification:
    notification = Notification(user_id=user.id, title=title, body=body, kind=kind)
    db.add(notification)
    db.commit()
    return notification


def try_send_push(user: User, title: str, body: str) -> dict:
    if not settings.firebase_service_account_json:
        return {"sent": False, "reason": "fcm_not_configured"}
    try:  # pragma: no cover - requires device tokens and network
        import firebase_admin  # type: ignore
        from firebase_admin import credentials, messaging

        if not firebase_admin._apps:
            creds = credentials.Certificate(json.loads(settings.firebase_service_account_json))
            firebase_admin.initialize_app(creds)
        # Device tokens are registered per user by the mobile client (see docs).
        return {"sent": False, "reason": "no_registered_device_token"}
    except Exception as exc:  # pragma: no cover
        return {"sent": False, "reason": f"fcm_error:{type(exc).__name__}"}
