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
from app.services import pricing_service
from app.services.pricing_service import estimate, price_history, sources_for

router = APIRouter(prefix="/costs", tags=["costs"])
settings = get_settings()

CATALOG_NOTES = [
    "Prices are attributable public records collected for Bhopal. Nothing in this catalogue is estimated.",
    "Protocols are kept separate: screening, plain, contrast and specialised scans are different services.",
    "Where a provider does not publish a price, the service is still listed but shows no price record.",
    "Third-party directory prices are labelled and never presented as provider quotations.",
]


@router.get("/catalog", response_model=CatalogResponse)
def catalog(db: Session = Depends(get_db)):
    services = db.scalars(select(Service)).all()
    categories = sorted({s.category for s in services})
    providers = db.scalars(select(Provider)).all()
    locations = sorted({p.locality for p in providers if p.locality})
    return CatalogResponse(
        categories=categories,
        services=[ServiceOut.model_validate(s) for s in services],
        locations=locations,
        currency="INR",
        dataset_version="bhopal-2026-12-20",
        notes=CATALOG_NOTES,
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
            "(procedure_name ILIKE :pattern OR code ILIKE :pattern OR specialty ILIKE :pattern "
            "OR source_name ILIKE :pattern)"
        )
        filter_params["pattern"] = f"%{q.strip()}%"
    if category and category.strip():
        conditions.append("LOWER(category) = LOWER(:category)")
        filter_params["category"] = category.strip()
    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    total = db.execute(
        sql_text("SELECT COUNT(*) FROM medical_rates" + where_sql), filter_params
    ).scalar_one()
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
    return {
        "results": [dict(row) for row in rows],
        "count": len(rows),
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
        "total_records": int(db.execute(sql_text("SELECT COUNT(*) FROM medical_rates")).scalar_one()),
        "categories": [{"category": row["category"], "records": int(row["records"])} for row in categories],
        "note": (
            "CGHS/PM-JAY amounts are government reference/package rates, not a confirmed quote from "
            "a particular hospital. Check source, category, unit, ward and inclusions before comparing."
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
