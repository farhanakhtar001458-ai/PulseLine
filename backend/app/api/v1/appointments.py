from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import NotFound
from app.models import Appointment, Notification, User
from app.schemas.api import AppointmentIn, AppointmentOut, AppointmentUpdate
from app.services import notification_service

router = APIRouter(prefix="/appointments", tags=["appointments"])


@router.get("")
def list_appointments(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Appointment).where(Appointment.user_id == user.id)
                      .order_by(Appointment.scheduled_for)).all()
    return {"appointments": [AppointmentOut.model_validate(r) for r in rows]}


@router.post("", status_code=201)
def create_appointment(payload: AppointmentIn, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    appointment = Appointment(user_id=user.id, **payload.model_dump())
    db.add(appointment)
    db.flush()
    if payload.reminder_at:
        db.add(Notification(user_id=user.id, title="Appointment reminder",
                            body=f"{payload.title} is scheduled for "
                                 f"{payload.scheduled_for:%d %b %Y, %H:%M}.",
                            kind="appointment"))
    db.commit()
    db.refresh(appointment)
    return AppointmentOut.model_validate(appointment)


@router.put("/{appointment_id}")
def update_appointment(appointment_id: str, payload: AppointmentUpdate,
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    appointment = db.get(Appointment, appointment_id)
    if not appointment or appointment.user_id != user.id:
        raise NotFound("Appointment not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(appointment, field, value)
    db.commit()
    db.refresh(appointment)
    return AppointmentOut.model_validate(appointment)


@router.delete("/{appointment_id}", status_code=204)
def delete_appointment(appointment_id: str, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    appointment = db.get(Appointment, appointment_id)
    if not appointment or appointment.user_id != user.id:
        raise NotFound("Appointment not found")
    db.delete(appointment)
    db.commit()
    return None


notifications_router = APIRouter(prefix="/notifications", tags=["appointments"])


@notifications_router.get("")
def list_notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)
                      .order_by(Notification.created_at.desc()).limit(50)).all()
    return {
        "notifications": [
            {"id": n.id, "title": n.title, "body": n.body, "kind": n.kind,
             "is_read": n.is_read, "created_at": n.created_at.isoformat()}
            for n in rows
        ],
        "push": notification_service.push_status(),
    }


@notifications_router.post("/{notification_id}/read", status_code=204)
def mark_read(notification_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    notification = db.get(Notification, notification_id)
    if not notification or notification.user_id != user.id:
        raise NotFound("Notification not found")
    notification.is_read = True
    db.commit()
    return None
