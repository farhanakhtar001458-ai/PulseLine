"""Medical cost estimation engine.

Design rules enforced here (and covered by tests):

1. A price is only ever returned if it exists in an attributable pricing record.
2. Protocols are never merged: plain / contrast / screening / specialised protocols are
   different services with different prices.
3. Third-party directory prices are shown, but labelled and weighted down.
4. With fewer than ``min_providers_for_range`` providers the engine returns
   ``insufficient_verified_data`` and *no* min/expected/max — it still lists the prices
   that do exist so nothing is hidden.
5. Expired records (``valid_until`` in the past) never feed a current estimate.
6. A single provider's price is never presented as a city average.
"""
from __future__ import annotations

import re
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PricingRecord, PricingSource, Provider, Service

OFFICIAL_SOURCE_TYPES = {"official_website", "government_rate_list", "provider_quotation", "cghs", "pmjay"}
OFFICIAL_VERIFICATION = {
    "verified_official_web",
    "provider_published_indicative",
    "admin_verified",
    "verified_quotation",
}
THIRD_PARTY_VERIFICATION = {"unverified_third_party", "lead_unverified"}

PROMOTIONAL_NATURES = {"published_discounted_price", "published_starting_price"}

DISCLAIMER = (
    "Indicative estimate based only on attributable provider price records collected "
    "for Bhopal. Charges can change and may exclude contrast, reporting, consultation or "
    "consumables. Always confirm the final payable amount with the provider."
)

CONFIDENCE_LABEL = {
    "high": "High",
    "medium": "Medium",
    "low": "Low",
    "insufficient": "Insufficient verified data",
}


def normalize_text(value: str) -> str:
    value = (value or "").lower()
    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def effective_price(record: dict) -> float | None:
    """Price a patient would actually be quoted today, where published."""
    for key in ("discounted_price", "standard_price"):
        value = record.get(key)
        if value is not None and value > 0:
            return float(value)
    return None


def is_official(record: dict) -> bool:
    return (
        record.get("source_type") in OFFICIAL_SOURCE_TYPES
        and record.get("verification_status") in OFFICIAL_VERIFICATION
    )


def is_fresh(record: dict, today: date, freshness_days: int) -> bool:
    verified = _parse_date(record.get("last_verified_at")) or _parse_date(record.get("collected_at"))
    if not verified:
        return False
    return (today - verified).days <= freshness_days


def is_expired(record: dict, today: date) -> bool:
    valid_until = _parse_date(record.get("valid_until"))
    return bool(valid_until and valid_until < today)


@dataclass
class ProviderPrice:
    provider_id: str
    provider_slug: str
    provider_name: str
    provider_type: str
    provider_category: str
    locality: str | None
    address: str | None
    phone: str | None
    lat: float | None
    lon: float | None
    geo_precision: str
    price: float
    standard_price: float
    discounted_price: float | None
    price_nature: str
    verification_status: str
    source_url: str
    source_type: str
    last_verified_at: str
    confidence: str
    notes: str | None
    service_name_raw: str
    record_id: str
    flags: list[str]

    def as_dict(self) -> dict:
        return {
            "provider_id": self.provider_id,
            "provider_slug": self.provider_slug,
            "provider_name": self.provider_name,
            "provider_type": self.provider_type,
            "provider_category": self.provider_category,
            "locality": self.locality,
            "address": self.address,
            "phone": self.phone,
            "lat": self.lat,
            "lon": self.lon,
            "geo_precision": self.geo_precision,
            "price": round(self.price, 2),
            "standard_price": round(self.standard_price, 2),
            "discounted_price": self.discounted_price,
            "price_nature": self.price_nature,
            "verification_status": self.verification_status,
            "source_url": self.source_url,
            "source_type": self.source_type,
            "last_verified_at": self.last_verified_at,
            "confidence": self.confidence,
            "notes": self.notes,
            "service_name_raw": self.service_name_raw,
            "record_id": self.record_id,
            "flags": self.flags,
        }


def _flags_for(record: dict, today: date, freshness_days: int) -> list[str]:
    flags: list[str] = []
    if record.get("verification_status") == "unverified_third_party":
        flags.append("third_party_directory_not_confirmed_by_provider")
    if record.get("verification_status") == "provider_published_indicative":
        flags.append("provider_labelled_estimated_price")
    if record.get("discounted_price") is not None:
        flags.append("discounted_list_price_used")
    if record.get("match_method", "exact_alias") not in {"exact_alias", "exact_name"}:
        flags.append("name_matched_by_normalisation")
    if not is_fresh(record, today, freshness_days):
        flags.append("price_older_than_freshness_window")
    if record.get("notes"):
        flags.append("has_provenance_note")
    return flags


def build_provider_prices(records: list[dict], providers: dict[str, dict], today: date,
                          freshness_days: int) -> list[ProviderPrice]:
    """Collapse records to one usable price per provider, preferring official sources."""
    by_provider: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        if is_expired(rec, today):
            continue
        if effective_price(rec) is None:
            continue
        by_provider[rec["provider_id"]].append(rec)

    out: list[ProviderPrice] = []
    for provider_id, recs in by_provider.items():
        recs.sort(key=lambda r: (
            0 if is_official(r) else 1,
            0 if is_fresh(r, today, freshness_days) else 1,
            -float(r.get("component_count") or 0),
            r.get("last_verified_at") or "",
        ))
        rec = recs[0]
        provider = providers.get(provider_id)
        if not provider:
            continue
        price = effective_price(rec)
        assert price is not None
        out.append(
            ProviderPrice(
                provider_id=provider_id,
                provider_slug=provider["slug"],
                provider_name=provider["name"],
                provider_type=provider["provider_type"],
                provider_category=provider["category"],
                locality=provider.get("locality"),
                address=provider.get("address"),
                phone=provider.get("phone"),
                lat=provider.get("lat"),
                lon=provider.get("lon"),
                geo_precision=provider.get("geo_precision", "unknown"),
                price=price,
                standard_price=float(rec["standard_price"]),
                discounted_price=rec.get("discounted_price"),
                price_nature=rec.get("price_nature", "published_price_list"),
                verification_status=rec.get("verification_status", "unverified_third_party"),
                source_url=rec.get("source_url", ""),
                source_type=rec.get("source_type", ""),
                last_verified_at=rec.get("last_verified_at") or rec.get("collected_at") or "",
                confidence=rec.get("confidence", "low"),
                notes=rec.get("notes"),
                service_name_raw=rec.get("service_name_raw", ""),
                record_id=rec.get("id", ""),
                flags=_flags_for(rec, today, freshness_days),
            )
        )
    out.sort(key=lambda p: p.price)
    return out


def compute_confidence(prices: list[ProviderPrice], *, min_providers: int, today: date,
                       freshness_days: int) -> dict:
    coverage = len(prices)
    if coverage < min_providers:
        return {
            "level": "insufficient",
            "label": CONFIDENCE_LABEL["insufficient"],
            "score": None,
            "basis": [
                f"Only {coverage} provider(s) have an attributable published price for this exact "
                f"service; at least {min_providers} are required before any range is calculated."
            ],
        }

    official = [p for p in prices if p.verification_status in OFFICIAL_VERIFICATION]
    third_party = [p for p in prices if p.verification_status in THIRD_PARTY_VERIFICATION]
    fresh = [
        p for p in prices
        if (_parse_date(p.last_verified_at) and (today - _parse_date(p.last_verified_at)).days <= freshness_days)
    ]
    official_share = len(official) / coverage
    fresh_share = len(fresh) / coverage
    score = 0.45 * min(coverage / 4, 1.0) + 0.35 * official_share + 0.20 * fresh_share

    if score >= 0.80 and official_share >= 0.6:
        level = "high"
    elif score >= 0.55:
        level = "medium"
    else:
        level = "low"

    basis = [
        f"{coverage} providers have an attributable price for this exact service.",
        f"{len(official)} of {coverage} prices come from the provider's own published source.",
    ]
    if third_party:
        basis.append(f"{len(third_party)} price(s) come from a third-party directory and are not "
                     "confirmed by the provider.")
    basis.append(f"{len(fresh)} of {coverage} prices were verified within the last "
                 f"{freshness_days} days.")
    if any(p.discounted_price is not None for p in prices):
        basis.append("Some providers publish a discounted list price; the discounted amount is used.")
    return {"level": level, "label": CONFIDENCE_LABEL[level], "score": round(score, 3), "basis": basis}


def estimate_from_records(
    *,
    service: dict,
    request: dict,
    records: list[dict],
    providers: dict[str, dict],
    today: date,
    min_providers: int = 3,
    freshness_days: int = 180,
) -> dict:
    prices = build_provider_prices(records, providers, today, freshness_days)
    confidence = compute_confidence(prices, min_providers=min_providers, today=today,
                                    freshness_days=freshness_days)
    values = [p.price for p in prices]
    usable = confidence["level"] != "insufficient"

    warnings: list[str] = []
    if any(p.verification_status == "unverified_third_party" for p in prices):
        warnings.append("Some listed prices are third-party directory entries, not provider quotations.")
    if any(p.verification_status == "provider_published_indicative" for p in prices):
        warnings.append("One or more prices are provider-published indicative ('estimated') figures.")
    if any(p.discounted_price is not None for p in prices):
        warnings.append("Where a provider publishes a discounted list price, the discounted amount is used "
                        "for comparison. Ask for the final bill estimate.")
    if len({p.price for p in prices}) == 1 and len(prices) > 1:
        warnings.append("Several providers list the same figure; that does not make it a verified market rate.")

    estimate = None
    if usable:
        estimate = {
            "minimum": round(min(values), 2),
            "expected": round(float(statistics.median(values)), 2),
            "maximum": round(max(values), 2),
            "method": "provider_median_of_effective_published_prices",
        }

    result = {
        "status": "ok" if usable else "insufficient_verified_data",
        "service": service,
        "city": request.get("city", "Bhopal"),
        "currency": "INR",
        "estimate": estimate,
        "confidence": confidence["label"],
        "confidence_level": confidence["level"],
        "confidence_score": confidence["score"],
        "confidence_basis": confidence["basis"],
        "providers_compared": len(prices),
        "official_price_count": sum(1 for p in prices if p.verification_status in OFFICIAL_VERIFICATION),
        "third_party_price_count": sum(1 for p in prices if p.verification_status in THIRD_PARTY_VERIFICATION),
        "providers": [p.as_dict() for p in prices],
        "comparability_warnings": warnings,
        "data_source": "Attributed provider price records (choicepathlab.com, mribhopal.com, "
                       "medifee.com listings) — see sources.",
        "last_updated": max((p.last_verified_at for p in prices), default=None),
        "disclaimer": DISCLAIMER,
        "requested": request,
    }
    if not usable:
        result["insufficient_data_reason"] = (
            f"{len(prices)} attributable provider price(s) found; at least {min_providers} are required "
            "before PulseLine will calculate a city range. The available provider prices are listed "
            "below — they are not a city average."
        )
        result["available_provider_prices"] = [p.as_dict() for p in prices]
    return result


# --------------------------------------------------------------------------------------
# DB-backed helpers
# --------------------------------------------------------------------------------------

def record_to_dict(rec: PricingRecord) -> dict:
    return {
        "id": rec.id,
        "provider_id": rec.provider_id,
        "service_id": rec.service_id,
        "service_name_raw": rec.service_name_raw,
        "service_category": rec.service_category,
        "standard_price": rec.standard_price,
        "discounted_price": rec.discounted_price,
        "currency": rec.currency,
        "price_nature": rec.price_nature,
        "source_url": rec.source_url,
        "source_type": rec.source_type,
        "verification_status": rec.verification_status,
        "confidence": rec.confidence,
        "collected_at": rec.collected_at,
        "last_verified_at": rec.last_verified_at,
        "valid_until": rec.valid_until,
        "match_method": rec.match_method,
        "notes": rec.notes,
    }


def provider_to_dict(p: Provider) -> dict:
    return {
        "id": p.id,
        "slug": p.slug,
        "name": p.name,
        "provider_type": p.provider_type,
        "category": p.category,
        "branch": p.branch,
        "address": p.address,
        "locality": p.locality,
        "city": p.city,
        "phone": p.phone,
        "website": p.website,
        "lat": p.lat,
        "lon": p.lon,
        "geo_precision": p.geo_precision,
    }


def service_to_dict(s: Service) -> dict:
    return {
        "id": s.id,
        "key": s.key,
        "category": s.category,
        "name": s.name,
        "body_part": s.body_part,
        "protocol": s.protocol,
        "contrast": s.contrast,
        "department": s.department,
    }


def resolve_service(
    db: Session,
    *,
    service_key: str | None = None,
    query: str | None = None,
    category: str | None = None,
    body_part: str | None = None,
    protocol: str | None = None,
    contrast: bool | None = None,
) -> tuple[Service | None, str]:
    """Resolve a user request to exactly one canonical service. Never guesses protocols."""
    if service_key:
        svc = db.scalar(select(Service).where(Service.key == service_key))
        return svc, "service_key" if svc else "not_found"

    services = db.scalars(select(Service)).all()
    if query:
        q = normalize_text(query)
        exact = [s for s in services if normalize_text(s.name) == q]
        if exact:
            return exact[0], "exact_name"
        alias = [s for s in services if any(normalize_text(a) == q for a in (s.aliases or []))]
        if alias:
            return alias[0], "exact_alias"
        contains = [s for s in services if q and q in normalize_text(s.name)]
        if len(contains) == 1:
            return contains[0], "name_contains"
        candidates = [s for s in services if category and s.category == category.upper()]
        if len(candidates) == 1:
            return candidates[0], "category_only"
        return None, "ambiguous_or_not_found"

    candidates = [s for s in services if category and s.category == category.upper()]
    if body_part:
        candidates = [s for s in candidates if normalize_text(s.body_part) == normalize_text(body_part)]
    if protocol:
        candidates = [s for s in candidates if s.protocol == protocol]
    if contrast is not None:
        candidates = [s for s in candidates if s.contrast == contrast]
    if len(candidates) == 1:
        return candidates[0], "filtered"
    return None, "ambiguous_or_not_found"


def load_records(db: Session, service_id: str) -> list[dict]:
    recs = db.scalars(select(PricingRecord).where(PricingRecord.service_id == service_id)).all()
    return [record_to_dict(r) for r in recs]


def load_providers(db: Session, provider_ids: set[str]) -> dict[str, dict]:
    if not provider_ids:
        return {}
    rows = db.scalars(select(Provider).where(Provider.id.in_(provider_ids))).all()
    return {p.id: provider_to_dict(p) for p in rows}


def estimate(db: Session, request: dict, *, today: date | None = None,
             min_providers: int = 3, freshness_days: int = 180) -> dict:
    service, method = resolve_service(
        db,
        service_key=request.get("service_key"),
        query=request.get("query"),
        category=request.get("test_type"),
        body_part=request.get("body_part"),
        protocol=request.get("protocol"),
        contrast=request.get("contrast"),
    )
    if not service:
        return {
            "status": "service_not_recognised",
            "message": "PulseLine could not map that request to a single test or procedure. "
                       "Protocols are never merged, so please pick a specific test.",
            "requested": request,
        }

    records = load_records(db, service.id)
    if not records:
        return {
            "status": "no_price_data",
            "service": service_to_dict(service),
            "city": request.get("city", "Bhopal"),
            "currency": "INR",
            "estimate": None,
            "confidence": CONFIDENCE_LABEL["insufficient"],
            "message": "Price not publicly available for this service in our verified dataset - "
                       "contact the provider. PulseLine does not invent prices.",
            "requested": request,
            "providers": [],
            "disclaimer": DISCLAIMER,
        }

    providers = load_providers(db, {r["provider_id"] for r in records})

    # Prices are scoped to one city. A Nagpur government tariff must never become the floor of a
    # Bhopal private range, so records are filtered by the requested city before any statistics run.
    requested_city = (request.get("city") or "Bhopal").strip()
    city_key = normalize_text(requested_city)
    in_city = {pid: p for pid, p in providers.items()
               if normalize_text(p.get("city") or "") == city_key}
    records = [r for r in records if r["provider_id"] in in_city]

    if not in_city:
        return {
            "status": "no_price_data",
            "service": service_to_dict(service),
            "city": requested_city,
            "currency": "INR",
            "estimate": None,
            "confidence": CONFIDENCE_LABEL["insufficient"],
            "confidence_level": "insufficient",
            "providers": [],
            "providers_compared": 0,
            "comparability_warnings": [
                f"No provider price record for {service.name} is held for {requested_city}."
            ],
            "city_scope": {
                "requested": requested_city,
                "matched_providers": 0,
                "excluded_other_cities": len(providers),
                "note": "City-scoped: prices from other cities are never merged into this answer.",
            },
            "message": (f"PulseLine holds no published price record for {service.name} in "
                        f"{requested_city}. Prices are only compared inside one city; no figure from "
                        "another city is substituted here."),
            "requested": {**request, "resolved_by": method},
            "disclaimer": DISCLAIMER,
        }

    result = estimate_from_records(
        service=service_to_dict(service),
        request={**request, "resolved_by": method, "city": requested_city},
        records=records,
        providers=in_city,
        today=today or date.today(),
        min_providers=min_providers,
        freshness_days=freshness_days,
    )
    if result.get("status") != "ok" and not result.get("message"):
        result["message"] = (
            result.get("insufficient_data_reason")
            or "Not enough attributable prices in this city to publish a range."
        )
    result["city_scope"] = {
        "requested": requested_city,
        "matched_providers": len(in_city),
        "excluded_other_cities": len(providers) - len(in_city),
        "note": "City-scoped: prices from other cities are never merged into this answer.",
    }
    return result


def sources_for(db: Session, service_key: str) -> list[dict]:
    rows = db.execute(
        select(PricingSource, PricingRecord)
        .join(PricingRecord, PricingRecord.source_id == PricingSource.id)
        .join(Service, Service.id == PricingRecord.service_id)
        .where(Service.key == service_key)
    ).all()
    seen: dict[str, dict] = {}
    for source, rec in rows:
        entry = seen.setdefault(source.id, {
            "source_id": source.id,
            "publisher": source.publisher,
            "title": source.title,
            "url": source.url,
            "source_type": source.source_type,
            "retrieved_at": source.retrieved_at,
            "verification_status": rec.verification_status,
        })
    return list(seen.values())


def price_history(db: Session, service_key: str) -> dict:
    service = db.scalar(select(Service).where(Service.key == service_key))
    if not service:
        return {"service_key": service_key, "history": [], "provider_series": {}}
    records = load_records(db, service.id)
    providers = load_providers(db, {r["provider_id"] for r in records})
    series: dict[str, list] = defaultdict(list)
    for rec in records:
        provider = providers.get(rec["provider_id"], {})
        series[provider.get("name", rec["provider_id"])].append({
            "date": rec["last_verified_at"],
            "standard_price": rec["standard_price"],
            "discounted_price": rec["discounted_price"],
            "verification_status": rec["verification_status"],
            "source_url": rec["source_url"],
        })
    for values in series.values():
        values.sort(key=lambda v: v["date"])
    return {"service_key": service_key, "history": records, "provider_series": series}


def procedure_breakdown(service: dict, prices: list[dict]) -> dict:
    """Component view for inpatient procedures.

    Components are only filled where an attributable price exists. Anything else is
    reported as missing rather than estimated.
    """
    components = ["consultation", "diagnostics", "procedure", "room", "medicines", "follow_up", "additional_charges"]
    available = {
        "procedure": prices[0]["price"] if prices else None,
    }
    missing = [c for c in components if available.get(c) is None]
    total = available.get("procedure")
    return {
        "service": service,
        "components": available,
        "missing_components": missing,
        "total_estimated_cost": total,
        "currency": "INR",
        "notes": [
            "Only the procedure component has an attributable published figure in the current dataset.",
            "Room category, surgeon fee, anaesthesia, implants, consumables, ICU and length of stay are "
            "not published by the providers researched, so they are left blank instead of estimated.",
        ],
        "disclaimer": DISCLAIMER,
    }
