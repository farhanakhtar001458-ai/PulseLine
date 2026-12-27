from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError, NotFound
from app.models import PricingRecord, Provider, Service
from app.schemas.api import CompareRequest
from app.services import maps_service
from app.services.pricing_service import (
    effective_price,
    record_to_dict,
    provider_to_dict,
)

router = APIRouter(prefix="/comparison", tags=["comparison"])

SOURCE_TRUST_RANK = case(
    (PricingRecord.source_type == "provider_quotation", 1),
    (PricingRecord.source_type == "official_website", 2),
    (PricingRecord.source_type == "government_rate_list", 3),
    (PricingRecord.source_type == "cghs", 3),
    (PricingRecord.source_type == "third_party_directory", 4),
    else_=5,
)


@router.post("/hospitals")
def compare_hospitals(payload: CompareRequest, db: Session = Depends(get_db)):
    service = db.scalar(select(Service).where(Service.key == payload.service_key))
    if not service:
        raise NotFound("Unknown service")
    if len(set(payload.provider_ids)) != len(payload.provider_ids):
        raise AppError("Select distinct providers")

    providers = db.scalars(select(Provider).where(Provider.id.in_(payload.provider_ids))).all()
    if len(providers) != len(payload.provider_ids):
        raise NotFound("One or more providers were not found")

    o_lat, o_lon, origin = maps_service.resolve_origin(lat=payload.lat, lon=payload.lon,
                                                       locality=payload.locality)
    rows = []
    for provider in providers:
        record = db.scalar(
            select(PricingRecord)
            .where(
                PricingRecord.provider_id == provider.id,
                PricingRecord.service_id == service.id,
            )
            .order_by(SOURCE_TRUST_RANK.asc(), PricingRecord.last_verified_at.desc())
            .limit(1)
        )
        data = record_to_dict(record) if record else None
        price = effective_price(data) if data else None
        distance = None
        if o_lat is not None and o_lon is not None and provider.lat is not None and provider.lon is not None:
            distance = maps_service.haversine_km(o_lat, o_lon, provider.lat, provider.lon)

        if data is None:
            price_block = {
                "type": "unavailable",
                "label": "Price not publicly available — contact provider",
                "price": None,
            }
            reason = "No attributable price for this exact service was found for this provider."
        elif data["source_type"] == "official_website" and data["discounted_price"]:
            price_block = {
                "type": "discounted_official",
                "label": "Provider's own discounted list price",
                "price": price,
                "standard_price": data["standard_price"],
            }
            reason = ("This provider publishes the price on its own website and lists the discounted "
                      "amount as its current rate.")
        elif data["source_type"] == "official_website" and data["price_nature"] == "published_estimated_price":
            price_block = {
                "type": "official_indicative",
                "label": "Provider-published indicative ('estimated') price",
                "price": price,
            }
            reason = "The provider labels this figure as an estimate rather than a fixed quotation."
        elif data["source_type"] == "official_website":
            price_block = {"type": "official", "label": "Provider's own published price", "price": price}
            reason = "Published on the provider's own website."
        else:
            price_block = {
                "type": "third_party",
                "label": "Third-party directory listing (not confirmed by the provider)",
                "price": price,
            }
            reason = "This figure appears only in a third-party directory, so treat it as unverified."

        rows.append({
            **provider_to_dict(provider),
            "distance_km": distance,
            "price": price_block,
            "verification_status": data["verification_status"] if data else None,
            "source_url": data["source_url"] if data else None,
            "last_verified_at": data["last_verified_at"] if data else None,
            "notes": data["notes"] if data else None,
            "why_this_provider": reason,
            "directions_url": maps_service.directions_url(provider),
        })

    rows.sort(key=lambda r: (r["price"]["price"] is None, r["price"]["price"] or 10**9))
    return {
        "service": {"key": service.key, "name": service.name, "protocol": service.protocol,
                    "contrast": service.contrast},
        "origin": {"source": origin, "lat": o_lat, "lon": o_lon},
        "providers": rows,
        "legend": {
            "official": "Price published by the provider on its own website",
            "official_indicative": "Provider-published estimate, not a fixed quotation",
            "discounted_official": "Provider's discounted list price",
            "third_party": "Third-party directory price, unconfirmed by the provider",
            "unavailable": "No attributable price — contact the provider",
        },
        "guidance": ("PulseLine does not recommend a provider purely because it is cheapest. Compare what "
                     "each price includes, who reports the study, and how quickly you need the result."),
    }
