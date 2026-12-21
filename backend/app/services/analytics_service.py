from __future__ import annotations

import statistics
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AIConversation,
    AIMessage,
    Appointment,
    Feedback,
    HealthcarePlan,
    MedicalReport,
    ModelVersion,
    PricingRecord,
    PricingSource,
    Provider,
    Service,
    User,
)


def admin_analytics(db: Session) -> dict:
    # Directory-only imports are counted separately: they carry no price and must not change
    # the curated-provider or coverage numbers the admin dashboard reports.
    providers = db.scalars(
        select(Provider).where(Provider.listing_status != "directory_listing")
    ).all()
    directory_providers = db.scalar(
        select(func.count()).select_from(Provider)
        .where(Provider.listing_status == "directory_listing")
    ) or 0
    records = db.scalars(select(PricingRecord)).all()
    services = db.scalars(select(Service)).all()
    sources = db.scalars(select(PricingSource)).all()

    status_counts = Counter(r.verification_status for r in records)
    source_counts = Counter(r.source_type for r in records)
    provider_counts = Counter(p.provider_type for p in providers)
    listing_counts = Counter(p.listing_status for p in providers)

    by_category: dict[str, list[float]] = {}
    for rec in records:
        price = rec.discounted_price or rec.standard_price
        by_category.setdefault(rec.service_category, []).append(price)

    category_summary = [
        {
            "category": cat,
            "records": len(values),
            "min": min(values),
            "median": statistics.median(values),
            "max": max(values),
        }
        for cat, values in sorted(by_category.items())
    ]

    priced_service_ids = {r.service_id for r in records}
    catalogue_coverage = {
        "services_in_catalog": len(services),
        "services_with_price": len(priced_service_ids),
        "services_without_price": len(services) - len(priced_service_ids),
        "coverage_percent": round(100 * len(priced_service_ids) / len(services), 1) if services else 0.0,
    }

    return {
        "generated_at": None,
        "providers": {
            "total": len(providers),
            "directory_listings": int(directory_providers),
            "by_type": dict(provider_counts),
            "by_listing_status": dict(listing_counts),
            "with_published_price": len({r.provider_id for r in records}),
        },
        "pricing_records": {
            "total": len(records),
            "by_verification_status": dict(status_counts),
            "by_source_type": dict(source_counts),
            "official_share": round(
                sum(1 for r in records if r.source_type == "official_website") / len(records), 3
            ) if records else 0.0,
        },
        "sources": {"total": len(sources),
                    "by_type": dict(Counter(s.source_type for s in sources))},
        "categories": category_summary,
        "catalog_coverage": catalogue_coverage,
        "users": {
            "total": db.scalar(select(func.count()).select_from(User)) or 0,
            "patients": db.scalar(select(func.count()).select_from(User).where(User.role == "patient")) or 0,
            "admins": db.scalar(select(func.count()).select_from(User).where(User.role == "admin")) or 0,
        },
        "activity": {
            "appointments": db.scalar(select(func.count()).select_from(Appointment)) or 0,
            "plans": db.scalar(select(func.count()).select_from(HealthcarePlan)) or 0,
            "reports": db.scalar(select(func.count()).select_from(MedicalReport)) or 0,
            "ai_conversations": db.scalar(select(func.count()).select_from(AIConversation)) or 0,
            "ai_messages": db.scalar(select(func.count()).select_from(AIMessage)) or 0,
            "open_feedback": db.scalar(select(func.count()).select_from(Feedback).where(Feedback.status == "open")) or 0,
        },
        "models": [
            {"name": m.name, "version": m.version, "algorithm": m.algorithm, "status": m.status,
             "sample_count": m.sample_count, "metrics": m.metrics,
             "trained_at": m.trained_at.isoformat() if m.trained_at else None}
            for m in db.scalars(select(ModelVersion).order_by(ModelVersion.trained_at.desc())).all()
        ],
        "note": ("All figures are computed from the live dataset. PulseLine does not display "
                 "synthetic or illustrative analytics."),
    }


def ai_monitor(db: Session) -> dict:
    messages = db.scalars(select(AIMessage).where(AIMessage.role == "assistant")).all()
    flags = Counter(flag for m in messages for flag in (m.safety_flags or []))
    engines = Counter(m.engine for m in messages)
    return {
        "assistant_messages": len(messages),
        "by_engine": dict(engines),
        "safety_flags": dict(flags),
        "emergency_escalations": flags.get("emergency_escalation", 0),
        "refusals": flags.get("refused_diagnosis_or_prescription", 0),
        "fallback_answers": flags.get("llm_not_configured", 0) + flags.get("llm_unavailable_fallback", 0),
        "note": "Counts come from stored assistant messages; no message content is exposed here.",
    }
