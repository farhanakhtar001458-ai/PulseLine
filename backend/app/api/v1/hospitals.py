from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import NotFound
from app.models import PricingRecord, Provider, Service
from app.services import maps_service, recommendation_service
from app.services.pricing_service import record_to_dict, effective_price

router = APIRouter(prefix="/hospitals", tags=["hospitals"])


def _provider_payload(provider: Provider, distance: float | None = None) -> dict:
    return {
        "id": provider.id,
        "slug": provider.slug,
        "name": provider.name,
        "provider_type": provider.provider_type,
        "category": provider.category,
        "branch": provider.branch,
        "address": provider.address,
        "locality": provider.locality,
        "city": provider.city,
        "phone": provider.phone,
        "website": provider.website,
        "lat": provider.lat,
        "lon": provider.lon,
        "geo_precision": provider.geo_precision,
        "services_summary": provider.services_summary,
        "listing_status": provider.listing_status,
        "emergency_capability": provider.emergency_capability,
        "notes": provider.notes,
        "source_url": provider.source_url,
        "retrieved_at": provider.retrieved_at,
        "distance_km": distance,
        "directions_url": maps_service.directions_url(provider),
    }


@router.get("")
def list_providers(
    q: str | None = Query(default=None, max_length=80),
    provider_type: str | None = None,
    locality: str | None = None,
    emergency_only: bool = False,
    limit: int = Query(default=50, le=100),
    db: Session = Depends(get_db),
):
    stmt = select(Provider)
    if q:
        pattern = f"%{q.lower()}%"
        stmt = stmt.where(or_(Provider.name.ilike(pattern), Provider.services_summary.ilike(pattern)))
    if provider_type:
        stmt = stmt.where(Provider.provider_type == provider_type)
    if locality:
        stmt = stmt.where(Provider.locality == locality)
    if emergency_only:
        stmt = stmt.where(Provider.emergency_capability != "unknown")
    providers = db.scalars(stmt.limit(limit)).all()
    return {
        "providers": [_provider_payload(p) for p in providers],
        "count": len(providers),
        "note": ("Directory entries marked 'research_target_no_verified_source' have no verified address "
                 "or price yet and are shown so the gap is visible rather than hidden."),
    }


@router.get("/nearby")
def nearby(
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    locality: str | None = None,
    radius_km: float = Query(default=10, gt=0, le=50),
    service_key: str | None = None,
    provider_type: str | None = None,
    db: Session = Depends(get_db),
):
    return maps_service.nearby(db, lat=lat, lon=lon, locality=locality, radius_km=radius_km,
                               service_key=service_key, provider_type=provider_type)


@router.get("/localities")
def localities():
    return {"localities": maps_service.localities(),
            "note": "Approximate locality centroids used for distance estimates, not survey data."}


@router.get("/{provider_id}")
def provider_detail(provider_id: str, db: Session = Depends(get_db)):
    provider = db.get(Provider, provider_id) or db.scalar(select(Provider).where(Provider.slug == provider_id))
    if not provider:
        raise NotFound("Provider not found")
    records = db.scalars(select(PricingRecord).where(PricingRecord.provider_id == provider.id)).all()
    services = db.scalars(select(Service).where(Service.id.in_({r.service_id for r in records}))).all() if records else []
    name_by_id = {s.id: s.name for s in services}
    return {
        "provider": _provider_payload(provider),
        "published_prices": [
            {
                **record_to_dict(r),
                "service_name": name_by_id.get(r.service_id),
                "effective_price": effective_price(record_to_dict(r)),
            }
            for r in records
        ],
        "data_note": ("Only prices this provider (or a directory that lists it) actually published are shown. "
                      "No price means the provider has not published one in our dataset."),
    }


@router.get("/{provider_id}/services")
def provider_services(provider_id: str, db: Session = Depends(get_db)):
    provider = db.get(Provider, provider_id) or db.scalar(select(Provider).where(Provider.slug == provider_id))
    if not provider:
        raise NotFound("Provider not found")
    records = db.scalars(select(PricingRecord).where(PricingRecord.provider_id == provider.id)).all()
    services = {s.id: s for s in db.scalars(select(Service)).all()}
    return {
        "provider_id": provider.id,
        "services": [
            {
                "service_key": services[r.service_id].key if r.service_id in services else None,
                "service_name": services[r.service_id].name if r.service_id in services else r.service_name_raw,
                "category": r.service_category,
                "published_name": r.service_name_raw,
                "standard_price": r.standard_price,
                "discounted_price": r.discounted_price,
                "price_nature": r.price_nature,
                "verification_status": r.verification_status,
                "source_url": r.source_url,
                "last_verified_at": r.last_verified_at,
            }
            for r in records
        ],
        "unavailable_note": "Services not listed here have no attributable published price for this provider.",
    }


@router.get("/{provider_id}/doctors")
def provider_doctors(provider_id: str, db: Session = Depends(get_db)):
    provider = db.get(Provider, Provider.id == provider_id) if False else db.get(Provider, provider_id)
    if not provider:
        raise NotFound("Provider not found")
    return {
        "provider_id": provider_id,
        "doctors": [],
        "status": "no_verified_doctor_directory",
        "message": ("PulseLine has not verified any individual doctor profiles for this facility. Rather than "
                    "invent names, qualifications or availability, the doctor directory stays empty until "
                    "providers or the MP Medical Council data are onboarded."),
    }


@router.get("/{provider_id}/recommendation")
def provider_recommendation(provider_id: str, service_key: str, locality: str | None = None,
                            db: Session = Depends(get_db)):
    return recommendation_service.rank_providers(db, service_key=service_key, locality=locality, limit=10)
