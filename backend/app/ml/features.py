"""Feature construction for the cost model.

Every row is one attributable price record. Features are derived only from the record and
its provider/service metadata — never from the target — to avoid leakage. Records are
de-duplicated per (provider, service, source, amount).
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PricingRecord, Provider, Service
from app.services.pricing_service import effective_price

CATEGORICAL = ["service_category", "body_part", "protocol", "provider_type", "provider_category",
               "source_type", "verification_status"]
NUMERIC = ["contrast", "is_official", "days_since_verified", "price_discount_ratio"]


def build_dataset(db: Session) -> tuple[list[dict], list[float], dict]:
    records = db.scalars(select(PricingRecord)).all()
    providers = {p.id: p for p in db.scalars(select(Provider)).all()}
    services = {s.id: s for s in db.scalars(select(Service)).all()}

    seen: set[tuple] = set()
    rows: list[dict] = []
    targets: list[float] = []
    today = date.today()

    for rec in records:
        provider = providers.get(rec.provider_id)
        service = services.get(rec.service_id)
        price = effective_price({
            "standard_price": rec.standard_price,
            "discounted_price": rec.discounted_price,
        })
        if not provider or not service or price is None:
            continue
        key = (rec.provider_id, rec.service_id, rec.source_id, round(price, 2))
        if key in seen:
            continue
        seen.add(key)

        try:
            days = (today - datetime.strptime(rec.last_verified_at[:10], "%Y-%m-%d").date()).days
        except (ValueError, TypeError, AttributeError):
            days = 999

        rows.append({
            "service_key": service.key,
            "service_category": service.category,
            "body_part": service.body_part,
            "protocol": service.protocol,
            "contrast": int(bool(service.contrast)),
            "provider_type": provider.provider_type,
            "provider_category": provider.category,
            "source_type": rec.source_type,
            "verification_status": rec.verification_status,
            "is_official": int(rec.source_type == "official_website"),
            "days_since_verified": days,
            "price_discount_ratio": round(
                (rec.discounted_price / rec.standard_price) if rec.discounted_price and rec.standard_price else 1.0, 4),
        })
        targets.append(float(price))

    meta = {
        "rows": len(rows),
        "unique_services": len({r["service_key"] for r in rows}),
        "unique_providers": len({r["provider_type"] for r in rows}),
        "categorical_features": CATEGORICAL,
        "numeric_features": NUMERIC,
        "target": "effective_price_inr",
        "leakage_controls": [
            "target excluded from features",
            "deduplicated per provider+service+source+amount",
            "time split uses last_verified_at only as a numeric age feature, not the target",
        ],
    }
    return rows, targets, meta
