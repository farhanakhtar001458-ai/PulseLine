from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Provider
from app.services import maps_service

router = APIRouter(prefix="/emergency", tags=["emergency"])

GUIDANCE = {
    "numbers": [
        {"label": "Ambulance (national)", "number": "108", "note": "Free emergency ambulance service in Madhya Pradesh."},
        {"label": "National emergency helpline", "number": "112", "note": "Police, fire and medical emergency response."},
        {"label": "Mental health helpline (Tele-MANAS)", "number": "14416", "note": "Government tele-mental health support."},
    ],
    "steps": [
        "Call 108 or 112 immediately for chest pain, breathlessness, unconsciousness, heavy bleeding, stroke signs or a serious injury.",
        "Go to the nearest hospital emergency department if transport is faster than waiting for an ambulance.",
        "Do not delay emergency care to search for prices in this app.",
    ],
    "limits": [
        "PulseLine does not have a live feed of bed or ICU availability, so it never claims a hospital has a free bed.",
        "Emergency capability shown for government hospitals comes from general public knowledge and has not been verified against an official page in this release.",
    ],
}


@router.get("/guidance")
def guidance():
    return GUIDANCE


@router.get("/nearby")
def emergency_nearby(
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    locality: str | None = None,
    radius_km: float = Query(default=15, gt=0, le=60),
    db: Session = Depends(get_db),
):
    providers = db.scalars(select(Provider).where(Provider.emergency_capability != "unknown")).all()
    result = maps_service.nearby(db, lat=lat, lon=lon, locality=locality, radius_km=radius_km)
    emergency_ids = {p.id for p in providers}
    facilities = [r for r in result["results"] if r["id"] in emergency_ids]
    if not facilities:
        facilities = result["results"][:5]
    return {
        "facilities": facilities,
        "guidance": GUIDANCE,
        "availability_disclaimer": ("No live bed or ICU availability is available. Call the facility or 108 to "
                                   "confirm before travelling."),
        "origin": result["origin"],
    }
