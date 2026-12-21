"""Weighted provider ranking and rule-based specialty navigation.

Ranking is transparent and explainable. It is NOT a medical quality ranking: reviews and
ratings are deliberately excluded, and no provider is called "best" or "superior".
"""
from __future__ import annotations

import json
import statistics
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DATA_DIR
from app.models import PricingRecord, Provider, Service
from app.services import maps_service
from app.services.pricing_service import (
    OFFICIAL_VERIFICATION,
    effective_price,
    provider_to_dict,
    record_to_dict,
)

WEIGHTS = {
    "availability": 0.25,
    "price": 0.25,
    "proximity": 0.20,
    "source_quality": 0.20,
    "freshness": 0.10,
}


@lru_cache(maxsize=1)
def specialty_rules() -> list[dict]:
    catalog = json.loads((Path(DATA_DIR) / "seed" / "service_catalog.json").read_text())
    return catalog["specialty_rules"]


def _freshness_score(date_str: str | None) -> float:
    if not date_str:
        return 0.0
    try:
        days = (date.today() - datetime.strptime(date_str[:10], "%Y-%m-%d").date()).days
    except ValueError:
        return 0.0
    if days <= 90:
        return 1.0
    if days <= 180:
        return 0.8
    if days <= 365:
        return 0.5
    return 0.2


def rank_providers(
    db: Session,
    *,
    service_key: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    locality: str | None = None,
    max_distance_km: float | None = None,
    max_price: float | None = None,
    prefer_official_only: bool = False,
    limit: int = 8,
) -> dict:
    service = db.scalar(select(Service).where(Service.key == service_key)) if service_key else None
    providers = db.scalars(
        select(Provider).where(Provider.listing_status != "directory_listing")
    ).all()

    prices_by_provider: dict[str, dict] = {}
    if service:
        for rec in db.scalars(select(PricingRecord).where(PricingRecord.service_id == service.id)).all():
            data = record_to_dict(rec)
            price = effective_price(data)
            if price is None:
                continue
            existing = prices_by_provider.get(rec.provider_id)
            if existing is None or (data["source_type"] == "official_website"
                                    and existing["source_type"] != "official_website"):
                prices_by_provider[rec.provider_id] = {**data, "price": price}

    priced = [p["price"] for p in prices_by_provider.values()]
    median_price = statistics.median(priced) if priced else None
    min_price = min(priced) if priced else None
    max_price_data = max(priced) if priced else None

    o_lat, o_lon, origin_source = maps_service.resolve_origin(lat=lat, lon=lon, locality=locality)

    ranked = []
    for provider in providers:
        record = prices_by_provider.get(provider.id)
        if prefer_official_only and record and record["source_type"] != "official_website":
            continue
        if max_price is not None:
            if record is None or record["price"] > max_price:
                continue

        distance = None
        if o_lat is not None and o_lon is not None and provider.lat is not None and provider.lon is not None:
            distance = maps_service.haversine_km(o_lat, o_lon, provider.lat, provider.lon)
        if max_distance_km is not None and distance is not None and distance > max_distance_km:
            continue

        availability = 1.0 if record else 0.0
        if record and min_price is not None and max_price_data is not None and max_price_data > min_price:
            price_score = 1 - (record["price"] - min_price) / (max_price_data - min_price)
        else:
            price_score = 0.5 if record else 0.0
        if distance is not None:
            proximity = max(0.0, 1 - min(distance, 15) / 15)
        else:
            proximity = 0.35  # unknown distance is neutral-negative, never a bonus
        if record:
            if record["verification_status"] in OFFICIAL_VERIFICATION:
                source_quality = 1.0
            else:
                source_quality = 0.35
        else:
            source_quality = 0.0
        freshness = _freshness_score(record["last_verified_at"]) if record else 0.0

        score = (WEIGHTS["availability"] * availability + WEIGHTS["price"] * price_score
                 + WEIGHTS["proximity"] * proximity + WEIGHTS["source_quality"] * source_quality
                 + WEIGHTS["freshness"] * freshness)

        reasons: list[str] = []
        if record:
            reasons.append(f"Publishes a price for this exact service: ₹{record['price']:,.0f}")
            if median_price and record["price"] < median_price * 0.9:
                reasons.append(f"Below the median of the providers we track for this service "
                               f"(₹{record['price']:,.0f} vs ₹{median_price:,.0f})")
            if record["source_type"] == "official_website":
                reasons.append("Price taken from the provider's own published price list")
            else:
                reasons.append("Price comes from a third-party directory — confirm it with the provider")
            if record.get("notes"):
                reasons.append(record["notes"])
        else:
            reasons.append("No published price for this service in our dataset — price not publicly "
                           "available, contact the provider")
        if distance is not None:
            reasons.append(f"About {distance} km away ({origin_source.replace('_', ' ')})")
        if provider.emergency_capability != "unknown":
            reasons.append(f"Emergency capability: {provider.emergency_capability}")

        ranked.append({
            "provider": provider_to_dict(provider),
            "price": record["price"] if record else None,
            "standard_price": record["standard_price"] if record else None,
            "discounted_price": record["discounted_price"] if record else None,
            "price_nature": record["price_nature"] if record else None,
            "verification_status": record["verification_status"] if record else None,
            "source_url": record["source_url"] if record else None,
            "last_verified_at": record["last_verified_at"] if record else None,
            "distance_km": distance,
            "score": round(score, 4),
            "score_breakdown": {
                "availability": round(availability, 3),
                "price": round(price_score, 3),
                "proximity": round(proximity, 3),
                "source_quality": round(source_quality, 3),
                "freshness": round(freshness, 3),
            },
            "reasons": reasons,
            "directions_url": maps_service.directions_url(provider),
        })

    ranked.sort(key=lambda item: (-item["score"], item["price"] or 10**9))
    return {
        "service": {"key": service.key, "name": service.name} if service else None,
        "weights": WEIGHTS,
        "origin": {"source": origin_source, "lat": o_lat, "lon": o_lon},
        "price_context": {"minimum": min_price, "median": median_price, "maximum": max_price_data,
                          "providers_with_price": len(priced)},
        "results": ranked[:limit],
        "explanation": ("Ranking uses service availability, published price competitiveness, approximate "
                        "distance, source quality and data freshness. Reviews, brand size and ratings are "
                        "not used, and this is not a medical quality ranking."),
    }


def recommend_specialty(text: str, *, language: str = "en") -> dict:
    normalized = (text or "").lower()
    matches = []
    for rule in specialty_rules():
        hits = [c for c in rule["concerns"] if c in normalized]
        if hits:
            matches.append({
                "specialty": rule["specialty"],
                "matched_terms": hits,
                "urgency": rule.get("urgency", "routine"),
                "score": round(len(hits) / max(len(rule["concerns"]), 1), 3),
            })
    matches.sort(key=lambda m: (-len(m["matched_terms"]), -m["score"]))

    emergency_terms = ["chest pain", "seene mein dard", "unconscious", "behosh", "can't breathe",
                       "saans nahi", "heavy bleeding", "stroke", "paralysis", "suicide", "fit",
                       "seizure", "heart attack"]
    is_emergency = any(term in normalized for term in emergency_terms)

    if not matches:
        return {
            "matched": False,
            "specialties": [{"specialty": "General Medicine", "matched_terms": [],
                             "urgency": "routine", "score": 0.0}],
            "note": ("PulseLine could not match those words to a specialty. General Medicine is a "
                     "reasonable first point of contact. This is navigation guidance, not a diagnosis."),
            "is_emergency": is_emergency,
        }
    return {
        "matched": True,
        "specialties": matches[:3],
        "note": ("These are possible departments to consult based on the words you used. This is not a "
                 "diagnosis. If symptoms are severe or worsening, seek urgent care."),
        "is_emergency": is_emergency,
    }
