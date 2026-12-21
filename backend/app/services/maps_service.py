"""Location helpers.

Google Maps Platform is used when GOOGLE_MAPS_API_KEY is configured (Geocoding +
Places Text Search). Without a key the service falls back to the provider coordinates
already stored in the dataset — which are labelled locality centroids, not surveyed
provider coordinates — and never invents a location.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DATA_DIR, get_settings
from app.models import Provider, PricingRecord, Service

settings = get_settings()


@lru_cache(maxsize=1)
def localities() -> list[dict]:
    path = Path(DATA_DIR / "seed" / "providers.json")
    return json.loads(path.read_text())["localities"] if path.exists() else []


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2)
    return round(2 * radius * math.asin(math.sqrt(a)), 2)


def locality_center(name: str) -> dict | None:
    target = (name or "").strip().lower()
    for loc in localities():
        if loc["name"].lower() == target:
            return loc
    return None


def resolve_origin(*, lat: float | None, lon: float | None, locality: str | None) -> tuple[float | None, float | None, str]:
    if lat is not None and lon is not None:
        return lat, lon, "user_coordinates"
    if locality:
        loc = locality_center(locality)
        if loc:
            return loc["lat"], loc["lon"], "locality_centroid"
    return None, None, "unknown"


def directions_url(provider: Provider) -> str:
    if provider.lat is not None and provider.lon is not None:
        return f"https://www.google.com/maps/dir/?api=1&destination={provider.lat},{provider.lon}"
    query = " ".join(filter(None, [provider.name, provider.branch, "Bhopal"]))
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"


def nearby(
    db: Session,
    *,
    lat: float | None = None,
    lon: float | None = None,
    locality: str | None = None,
    radius_km: float = 10.0,
    service_key: str | None = None,
    provider_type: str | None = None,
) -> dict:
    o_lat, o_lon, origin_source = resolve_origin(lat=lat, lon=lon, locality=locality)
    stmt = select(Provider).where(Provider.listing_status != "directory_listing")
    if provider_type:
        stmt = stmt.where(Provider.provider_type == provider_type)
    providers = db.scalars(stmt).all()

    priced_service_ids: set[str] = set()
    service = None
    if service_key:
        service = db.scalar(select(Service).where(Service.key == service_key))
        if service:
            priced_service_ids = {
                pid for pid in db.scalars(
                    select(PricingRecord.provider_id).where(PricingRecord.service_id == service.id)
                ).all()
            }

    results = []
    for provider in providers:
        distance = None
        if o_lat is not None and o_lon is not None and provider.lat is not None and provider.lon is not None:
            distance = haversine_km(o_lat, o_lon, provider.lat, provider.lon)
        if distance is not None and radius_km and distance > radius_km:
            continue
        results.append({
            "id": provider.id,
            "slug": provider.slug,
            "name": provider.name,
            "provider_type": provider.provider_type,
            "category": provider.category,
            "branch": provider.branch,
            "address": provider.address,
            "locality": provider.locality,
            "phone": provider.phone,
            "website": provider.website,
            "lat": provider.lat,
            "lon": provider.lon,
            "geo_precision": provider.geo_precision,
            "distance_km": distance,
            "has_price_for_requested_service": provider.id in priced_service_ids if service_key else None,
            "listing_status": provider.listing_status,
            "emergency_capability": provider.emergency_capability,
            "directions_url": directions_url(provider),
        })

    results.sort(key=lambda r: (r["distance_km"] is None, r["distance_km"] or 0, r["name"]))
    return {
        "origin": {"lat": o_lat, "lon": o_lon, "source": origin_source,
                   "precision": "approximate" if origin_source == "locality_centroid" else "user_supplied"},
        "radius_km": radius_km,
        "results": results,
        "note": ("Distances use approximate locality centroids because surveyed provider coordinates "
                 "are not yet verified for every facility. Treat them as estimates."
                 if origin_source != "unknown" else
                 "Set a locality or coordinates to compute distances."),
    }


def geocode(query: str) -> dict:
    if not settings.google_maps_api_key:
        loc = locality_center(query)
        if loc:
            return {"query": query, "lat": loc["lat"], "lon": loc["lon"],
                    "source": "local_locality_table", "precision": loc["precision"],
                    "note": "Google Maps is not configured; using the local Bhopal locality table."}
        return {"query": query, "lat": None, "lon": None, "source": "none",
                "note": "Google Maps is not configured and the locality is not in the local table."}
    try:  # pragma: no cover - network dependent
        resp = httpx.get("https://maps.googleapis.com/maps/api/geocode/json",
                         params={"address": f"{query}, Bhopal, Madhya Pradesh, India",
                                 "key": settings.google_maps_api_key}, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if data.get("results"):
            location = data["results"][0]["geometry"]["location"]
            return {"query": query, "lat": location["lat"], "lon": location["lng"],
                    "source": "google_geocoding", "precision": "rooftop_or_interpolated",
                    "formatted_address": data["results"][0].get("formatted_address")}
        return {"query": query, "lat": None, "lon": None, "source": "google_geocoding_no_result"}
    except httpx.HTTPError as exc:
        return {"query": query, "lat": None, "lon": None, "source": "error",
                "note": f"Geocoding request failed: {type(exc).__name__}"}


def health() -> dict:
    return {
        "configured": bool(settings.google_maps_api_key),
        "status": "configured" if settings.google_maps_api_key else "local_fallback",
        "detail": ("GOOGLE_MAPS_API_KEY is configured." if settings.google_maps_api_key else
                   "No Google Maps key: discovery uses stored coordinates, locality centroids and "
                   "public Google Maps deep links for directions."),
    }
