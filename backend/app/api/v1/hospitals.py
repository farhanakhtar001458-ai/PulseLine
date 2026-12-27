from __future__ import annotations

from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import NotFound
from app.models import Hospital, PricingRecord, Provider, Service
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
    include_directory: bool = False,
    limit: int = Query(default=50, le=100),
    db: Session = Depends(get_db),
):
    stmt = select(Provider).where(Provider.listing_status != "directory_listing")
    if include_directory:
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


def _hospital_payload(hospital: Hospital) -> dict:
    """One national-directory row, with provenance kept visible to the client."""
    if hospital.lat is not None and hospital.lon is not None:
        directions = f"https://www.google.com/maps/dir/?api=1&destination={hospital.lat},{hospital.lon}"
    else:
        query = " ".join(filter(None, [hospital.name, hospital.city, hospital.state]))
        directions = f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"
    return {
        "id": hospital.id,
        "external_id": hospital.external_id,
        "name": hospital.name,
        "hospital_category": hospital.hospital_category,
        "care_type": hospital.care_type,
        "ownership": hospital.ownership,
        "address": hospital.address,
        "city": hospital.city,
        "district": hospital.district,
        "state": hospital.state,
        "pincode": hospital.pincode,
        "phone": hospital.phone,
        "emergency_phone": hospital.emergency_phone,
        "website": hospital.website,
        "lat": hospital.lat,
        "lon": hospital.lon,
        "geo_precision": hospital.geo_precision,
        "specialties": hospital.specialties or [],
        "facilities": hospital.facilities or [],
        "accreditation": hospital.accreditation,
        "beds": hospital.beds,
        "source_name": hospital.source_name,
        "source_url": hospital.source_url,
        "verification_status": hospital.verification_status,
        "is_verified": False,
        "verification_label": "Unverified directory listing",
        "directions_url": directions,
    }


@router.get("/search")
def search_directory(
    q: str | None = Query(default=None, max_length=80),
    city: str | None = Query(default=None, max_length=80),
    state: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=100000),
    db: Session = Depends(get_db),
):
    """Search the ingested all-India hospital directory, not just curated Bhopal providers.

    ``q`` matches name, city, district, state and pincode. ``city``/``state`` are exact
    case-insensitive filters for the chips shown in the web directory. Results are paginated
    because the national directory has ~30k rows and the API must stay light.
    """
    conditions = []
    term = (q or "").strip()
    if term:
        pattern = f"%{term}%"
        conditions.append(or_(
            Hospital.name.ilike(pattern),
            Hospital.city.ilike(pattern),
            Hospital.district.ilike(pattern),
            Hospital.state.ilike(pattern),
            Hospital.pincode.ilike(pattern),
        ))
    if city and city.strip():
        conditions.append(func.lower(Hospital.city) == city.strip().lower())
    if state and state.strip():
        conditions.append(func.lower(Hospital.state) == state.strip().lower())

    total = db.scalar(select(func.count()).select_from(Hospital).where(*conditions)) or 0
    rows = db.scalars(
        select(Hospital).where(*conditions)
        .order_by(Hospital.name.asc(), Hospital.id.asc())
        .offset(offset).limit(limit)
    ).all()
    return {
        "results": [_hospital_payload(row) for row in rows],
        "count": len(rows),
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
        "filters": {"q": term or None, "city": city or None, "state": state or None},
        "note": ("National hospital directory (AIKosh/NIHFW as published). A listing here is not a "
                 "price quote, quality ranking or availability check. Coordinates and contact "
                 "details are reproduced from the source and may be incomplete or misplaced."),
    }


@router.get("/search/cities")
def search_cities(
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=24, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    """City/district labels and row counts for the directory and estimator selectors."""
    conditions = [Hospital.city.is_not(None), Hospital.city != ""]
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        conditions.append(or_(Hospital.city.ilike(pattern), Hospital.state.ilike(pattern)))
    rows = db.execute(
        select(Hospital.city, Hospital.state, func.count().label("hospitals"))
        .where(*conditions)
        .group_by(Hospital.city, Hospital.state)
        .order_by(func.count().desc(), Hospital.city.asc())
        .limit(limit)
    ).all()
    total_cities = db.scalar(
        select(func.count(func.distinct(Hospital.city))).where(Hospital.city.is_not(None))
    ) or 0
    total_hospitals = db.scalar(select(func.count()).select_from(Hospital)) or 0
    return {
        "cities": [
            {"city": row.city, "state": row.state, "hospitals": row.hospitals}
            for row in rows
        ],
        "total_cities": total_cities,
        "total_hospitals": total_hospitals,
        "note": ("City labels are reproduced from the source; some are district names "
                 "(for example 'Bengaluru Urban'). Counts are directory rows, not verified "
                 "operational facilities."),
    }


@router.get("/search/states")
def search_states(
    limit: int = Query(default=60, ge=1, le=60),
    db: Session = Depends(get_db),
):
    """State/UT labels and row counts for the directory state selector."""
    rows = db.execute(
        select(Hospital.state, func.count().label("hospitals"))
        .where(Hospital.state.is_not(None), Hospital.state != "")
        .group_by(Hospital.state)
        .order_by(func.count().desc(), Hospital.state.asc())
        .limit(limit)
    ).all()
    total_states = db.scalar(
        select(func.count(func.distinct(Hospital.state))).where(Hospital.state.is_not(None))
    ) or 0
    total_hospitals = db.scalar(select(func.count()).select_from(Hospital)) or 0
    return {
        "states": [{"state": row.state, "hospitals": int(row.hospitals)} for row in rows],
        "total_states": total_states,
        "total_hospitals": total_hospitals,
        "note": ("State labels are reproduced from the AIKosh/NIHFW source. Counts are directory "
                 "rows, not verified operational facilities, and carry no price information."),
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
    provider = db.get(Provider, provider_id) or db.scalar(select(Provider).where(Provider.slug == provider_id))
    if not provider:
        raise NotFound("Provider not found")
    return {
        "provider_id": provider.id,
        "doctors": [],
        "status": "no_verified_doctor_directory",
        "message": ("PulseLine has not verified any individual doctor profiles for this facility. Rather than "
                    "invent names, qualifications or availability, the doctor directory stays empty until "
                    "attributable sources are onboarded."),
    }


@router.get("/{provider_id}/recommendation")
def provider_recommendation(provider_id: str, service_key: str, locality: str | None = None,
                            db: Session = Depends(get_db)):
    provider = db.get(Provider, provider_id) or db.scalar(select(Provider).where(Provider.slug == provider_id))
    if not provider:
        raise NotFound("Provider not found")
    return recommendation_service.rank_providers(db, service_key=service_key, locality=locality, limit=10)
