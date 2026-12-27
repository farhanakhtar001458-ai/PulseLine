from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select, text as sql_text
from sqlalchemy.orm import Session

from app.config import DATA_DIR, get_settings
from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import client_ip, get_optional_user
from app.core.errors import NotFound
from app.models import Feedback, PricingRecord, Provider, Service, User
from app.schemas.api import CatalogResponse, CostEstimateRequest, CostEstimateResponse, ServiceOut
from app.services import modelled_pricing_service, national_benchmark_service, pricing_service
from app.services.pricing_service import estimate, price_history, service_to_dict, sources_for

router = APIRouter(prefix="/costs", tags=["costs"])
settings = get_settings()

CATALOG_NOTES = [
    "Published provider prices are attributable public records (currently Bhopal and Nagpur). Nothing in this catalogue is invented.",
    "Protocols are kept separate: screening, plain, contrast and specialised scans are different services.",
    "Where a provider does not publish a price, the service is still listed but shows no price record.",
    "Third-party directory prices are labelled and never presented as provider quotations.",
    "Outside cities with published provider prices, the estimator shows CGHS/PM-JAY government benchmarks and "
    "labelled modelled estimates across India's 703 cities/districts.",
]

BENCHMARK_STATES_NOTE = (
    "Provider-published prices cover Bhopal and Nagpur today. For other cities/states PulseLine shows "
    "the closest CGHS/PM-JAY government reference rate plus directory facility counts — always "
    "labelled and never merged into a provider-price range."
)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/catalog", response_model=CatalogResponse)
def catalog(db: Session = Depends(get_db)):
    services = db.scalars(select(Service)).all()
    categories = sorted({s.category for s in services})
    priced_provider_ids = select(PricingRecord.provider_id).distinct()
    providers = db.scalars(select(Provider).where(Provider.id.in_(priced_provider_ids))).all()
    locations = sorted({p.locality for p in providers if p.locality})
    return CatalogResponse(
        categories=categories,
        services=[ServiceOut.model_validate(s) for s in services],
        locations=locations,
        currency="INR",
        dataset_version="india-2026-12-26",
        notes=CATALOG_NOTES,
        states=national_benchmark_service.state_counts(db),
        specialities=national_benchmark_service.speciality_counts(db),
        benchmark_states_note=BENCHMARK_STATES_NOTE,
    )


@router.post("/estimate", response_model=CostEstimateResponse)
def cost_estimate(payload: CostEstimateRequest, db: Session = Depends(get_db)):
    result = estimate(
        db,
        payload.model_dump(exclude_none=True),
        min_providers=settings.min_providers_for_range,
        freshness_days=settings.price_freshness_days,
    )
    return CostEstimateResponse(**{k: v for k, v in result.items()
                                   if k in CostEstimateResponse.model_fields})


@router.get("/benchmark")
def national_benchmark(
    service_key: str | None = Query(default=None, max_length=80),
    state: str | None = Query(default=None, max_length=80),
    scope: str = Query(default="national", pattern="^(national|state)$"),
    limit: int = Query(default=3, ge=1, le=5),
    db: Session = Depends(get_db),
):
    """Government benchmark + directory counts for a state or for all of India.

    Where PulseLine has no attributable provider prices, this endpoint answers
    with the closest CGHS/PM-JAY schedule rate (labelled, with source) and the number of
    directory facilities in the requested state. It never computes a market range.
    """
    service = None
    if service_key:
        service = db.scalar(select(Service).where(Service.key == service_key))
        if not service:
            raise NotFound("Unknown service")
    state_clean = (state or "").strip() or None
    if scope == "national":
        state_clean = None
    return national_benchmark_service.context(
        db,
        service=service_to_dict(service) if service else None,
        state=state_clean,
        scope=scope,
        limit=limit,
    )


@router.get("/modelled")
def modelled_estimate(
    service_key: str = Query(..., max_length=80),
    state: str | None = Query(default=None, max_length=80),
    city: str | None = Query(default=None, max_length=120),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=12, ge=1, le=30),
    db: Session = Depends(get_db),
):
    """Indicative per-facility cost for every city/state, derived from the government schedule.

    The national directory publishes no prices, so this is explicitly a *model*:
    CGHS/PM-JAY schedule amount × city-tier factor × facility-type factor, with a ±18% band.
    It never writes or reads a provider price record and is labelled ``modelled_estimate``.
    """
    service = db.scalar(select(Service).where(Service.key == service_key))
    if not service:
        raise NotFound("Unknown service")
    return modelled_pricing_service.estimate(
        db, service,
        state=(state or "").strip() or None,
        city=(city or "").strip() or None,
        q=(q or "").strip() or None,
        limit=limit,
    )


@router.get("/providers")
def providers_for_service(service_key: str = Query(...), db: Session = Depends(get_db)):
    service = db.scalar(select(Service).where(Service.key == service_key))
    if not service:
        raise NotFound("Unknown service")
    records = pricing_service.load_records(db, service.id)
    providers = pricing_service.load_providers(db, {r["provider_id"] for r in records})
    prices = pricing_service.build_provider_prices(records, providers, __import__("datetime").date.today(),
                                                    settings.price_freshness_days)
    return {
        "service": pricing_service.service_to_dict(service),
        "providers": [p.as_dict() for p in prices],
        "note": "One current price per provider. Third-party listings are labelled.",
    }


@router.get("/reference-rates")
def reference_rates(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    db: Session = Depends(get_db),
):
    """Paginated read-only view of the imported CGHS/PM-JAY reference-rate catalogue."""
    conditions = []
    filter_params: dict = {}
    if q and q.strip():
        conditions.append(
            "(LOWER(procedure_name) LIKE LOWER(:pattern) ESCAPE '\\' "
            "OR LOWER(code) LIKE LOWER(:pattern) ESCAPE '\\' "
            "OR LOWER(specialty) LIKE LOWER(:pattern) ESCAPE '\\' "
            "OR LOWER(source_name) LIKE LOWER(:pattern) ESCAPE '\\')"
        )
        filter_params["pattern"] = f"%{_escape_like(q.strip())}%"
    if category and category.strip():
        conditions.append("LOWER(category) = LOWER(:category)")
        filter_params["category"] = category.strip()
    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    total = int(db.execute(
        sql_text("SELECT COUNT(*) FROM medical_rates" + where_sql), filter_params
    ).scalar_one())
    rows = db.execute(
        sql_text(
            "SELECT id, source_name, source_url, code, procedure_name, category, specialty, "
            "base_amount, amount, currency, unit, city_tier, accreditation, ward, "
            "tier_multiplier, accreditation_multiplier, ward_multiplier, multiplier_policy, "
            "source_amounts, inclusions, notes, is_indicative "
            "FROM medical_rates" + where_sql +
            " ORDER BY category, procedure_name, code LIMIT :limit OFFSET :offset"
        ),
        {**filter_params, "limit": limit, "offset": offset},
    ).mappings().all()
    categories = db.execute(
        sql_text("SELECT category, COUNT(*) AS records FROM medical_rates "
                 "GROUP BY category ORDER BY category")
    ).mappings().all()
    total_records = total if not conditions else int(sum(int(r["records"]) for r in categories))
    return {
        "results": [dict(row) for row in rows],
        "count": len(rows),
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
        "total_records": total_records,
        "categories": [{"category": row["category"], "records": int(row["records"])} for row in categories],
        "note": (
            "CGHS/PM-JAY amounts are government reference/package rates, not a confirmed quote from "
            "a particular hospital. Check source, category, unit, ward and inclusions before comparing."
        ),
    }


@router.get("/provider-records")
def all_provider_records(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    db: Session = Depends(get_db),
):
    """Paginated read-only view of every provider-attributed price record."""
    conditions = []
    filter_params: dict = {}
    if q and q.strip():
        conditions.append(
            "(LOWER(p.name) LIKE LOWER(:pattern) ESCAPE '\\' "
            "OR LOWER(s.name) LIKE LOWER(:pattern) ESCAPE '\\' "
            "OR LOWER(pr.service_name_raw) LIKE LOWER(:pattern) ESCAPE '\\')"
        )
        filter_params["pattern"] = f"%{_escape_like(q.strip())}%"
    if category and category.strip():
        conditions.append("LOWER(pr.service_category) = LOWER(:category)")
        filter_params["category"] = category.strip()
    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    from_sql = (
        " FROM pricing_records pr JOIN providers p ON p.id = pr.provider_id "
        "JOIN services s ON s.id = pr.service_id"
    )
    total = int(db.execute(
        sql_text("SELECT COUNT(*)" + from_sql + where_sql), filter_params
    ).scalar_one())
    rows = db.execute(
        sql_text(
            "SELECT pr.id, pr.service_name_raw, pr.service_category, pr.standard_price, "
            "pr.discounted_price, pr.currency, pr.price_nature, pr.source_type, "
            "pr.verification_status, pr.confidence, pr.source_url, pr.collected_at, "
            "pr.last_verified_at, pr.valid_until, pr.notes, p.name AS provider_name, "
            "p.city, p.locality, p.address, p.phone, s.name AS canonical_service_name, s.key AS service_key"
            + from_sql + where_sql +
            " ORDER BY pr.service_category, s.name, p.name LIMIT :limit OFFSET :offset"
        ),
        {**filter_params, "limit": limit, "offset": offset},
    ).mappings().all()
    categories = db.execute(
        sql_text("SELECT service_category AS category, COUNT(*) AS records FROM pricing_records "
                 "GROUP BY service_category ORDER BY service_category")
    ).mappings().all()
    total_records = total if not conditions else int(sum(int(r["records"]) for r in categories))
    return {
        "results": [dict(row) for row in rows],
        "count": len(rows),
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
        "total_records": total_records,
        "categories": [{"category": row["category"], "records": int(row["records"])} for row in categories],
        "note": (
            "These are provider-attributed published/listed prices. Verification status and source type "
            "are shown per row; third-party directory entries are not provider-confirmed quotations."
        ),
    }


@router.get("/history")
def history(service_key: str = Query(...), db: Session = Depends(get_db)):
    return price_history(db, service_key)


@router.get("/sources")
def sources(service_key: str = Query(...), db: Session = Depends(get_db)):
    rows = sources_for(db, service_key)
    if not rows:
        raise NotFound("No price records for this service yet")
    return {"service_key": service_key, "sources": rows,
            "note": "Every price in PulseLine is traceable to one of these URLs."}


@router.get("/data-quality")
def data_quality(db: Session = Depends(get_db)):
    catalog = json.loads((Path(DATA_DIR) / "seed" / "service_catalog.json").read_text())
    records = db.scalars(select(PricingRecord)).all()
    priced = {r.service_id for r in records}
    services = db.scalars(select(Service)).all()
    return {
        "dataset_version": "bhopal-2026-12-20",
        "catalog_services": len(catalog["services"]),
        "services_with_any_price": len(priced),
        "services_without_price": len(services) - len(priced),
        "price_records": len(records),
        "official_records": sum(1 for r in records if r.source_type == "official_website"),
        "third_party_records": sum(1 for r in records if r.source_type == "third_party_directory"),
        "verified_records": sum(1 for r in records if r.verification_status == "verified_official_web"),
        "min_providers_for_range": settings.min_providers_for_range,
        "freshness_window_days": settings.price_freshness_days,
        "known_gaps": [
            "Procedure package prices (surgery, delivery, dialysis, chemotherapy) are not published by "
            "the providers researched, so no procedure estimate is produced.",
            "RKMCHRC publishes no rate table on its department pages (re-checked 2026-12-20).",
            "Pathology coverage is currently one provider's official list, so city-wide lab ranges are "
            "reported as insufficient data.",
            "Coordinates are approximate locality centroids until each facility is surveyed.",
        ],
    }


@router.post("/quote-request", status_code=201)
def request_quote(service_key: str = Query(...), message: str = Query(default=""), request: Request = None,
                  user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    service = db.scalar(select(Service).where(Service.key == service_key))
    if not service:
        raise NotFound("Unknown service")
    feedback = Feedback(user_id=user.id if user else None, kind="provider_price",
                        reference_id=service.key,
                        message=(message or f"User requested an authorised price quotation for {service.name}"))
    db.add(feedback)
    write_audit(db, actor_id=user.id if user else None, action="cost.quote_requested",
                entity="service", entity_id=service.key, ip=client_ip(request) if request else None)
    db.commit()
    return {
        "status": "recorded",
        "message": "Your quotation request is in the verification queue. PulseLine only publishes a price "
                   "after an administrator records the provider's own confirmation and source.",
        "reference_id": service.key,
    }
