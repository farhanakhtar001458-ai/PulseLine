from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import client_ip, require_admin
from app.core.errors import AppError, Conflict, NotFound
from app.ml.predict_cost import model_status
from app.ml.train_cost_model import train as train_model
from app.models import (
    AuditLog,
    Feedback,
    ModelVersion,
    PriceQuote,
    PriceVerification,
    PricingRecord,
    PricingSource,
    Provider,
    Service,
    User,
)
from app.schemas.api import PricingRecordIn, PricingRecordUpdate, QuoteIn, VerifyRequest
from app.services import analytics_service
from app.services.pricing_service import effective_price

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

VERIFICATION_MEANING = {
    "lead_unverified": "Collected from a lead or an indirect mention — never used as a current price.",
    "unverified_third_party": "Published by a directory, not confirmed by the provider. Shown, labelled, weighted low.",
    "provider_published_indicative": "Provider published it as an 'estimated/starting' figure rather than a quotation.",
    "verified_official_web": "Read directly from the provider's own published price list on the retrieval date.",
    "admin_verified": "An administrator confirmed the amount against the provider's current published source.",
    "verified_quotation": "Provider-authorised quotation captured with evidence — the strongest status.",
    "expired": "Past its validity date; excluded from current estimates but kept for history.",
}


def _price_nature_for(source_type: str, discounted_price: float | None) -> str:
    if discounted_price is not None:
        return "published_discounted_price"
    if source_type == "provider_quotation":
        return "quotation"
    if source_type in ("government_rate_list", "cghs"):
        return "government_reference"
    if source_type == "third_party_directory":
        return "third_party_listing"
    return "published_price_list"


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _record_payload(rec: PricingRecord, provider: Provider | None, service: Service | None) -> dict:
    return {
        "id": rec.id,
        "provider": provider.name if provider else rec.provider_id,
        "provider_slug": provider.slug if provider else None,
        "service_key": service.key if service else None,
        "service_name": service.name if service else rec.service_name_raw,
        "published_name": rec.service_name_raw,
        "category": rec.service_category,
        "standard_price": rec.standard_price,
        "discounted_price": rec.discounted_price,
        "effective_price": effective_price({"standard_price": rec.standard_price,
                                            "discounted_price": rec.discounted_price}),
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
        "reviewed_by": rec.reviewed_by,
        "reviewed_at": rec.reviewed_at.isoformat() if rec.reviewed_at else None,
    }


@router.get("/analytics")
def analytics(db: Session = Depends(get_db)):
    data = analytics_service.admin_analytics(db)
    data["generated_at"] = datetime.now(timezone.utc).isoformat()
    return data


@router.get("/ai-monitor")
def ai_monitor(db: Session = Depends(get_db)):
    return analytics_service.ai_monitor(db)


@router.get("/verification-statuses")
def verification_statuses():
    return {"statuses": VERIFICATION_MEANING,
            "rule": "Only verified_official_web, admin_verified, verified_quotation and "
                    "provider_published_indicative records count towards confidence at full weight."}


@router.get("/pricing")
def list_pricing(
    verification_status: str | None = None,
    provider_slug: str | None = None,
    query: str | None = None,
    category: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(PricingRecord)
    if verification_status:
        stmt = stmt.where(PricingRecord.verification_status == verification_status)
    if category:
        stmt = stmt.where(PricingRecord.service_category == category)
    if provider_slug:
        provider = db.scalar(select(Provider).where(Provider.slug == provider_slug))
        if not provider:
            raise NotFound("Provider not found")
        stmt = stmt.where(PricingRecord.provider_id == provider.id)
    if query:
        stmt = stmt.where(PricingRecord.service_name_raw.ilike(f"%{_escape_like(query)}%", escape="\\"))
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    records = db.scalars(stmt.offset(offset).limit(limit)).all()
    p_ids = {r.provider_id for r in records}
    s_ids = {r.service_id for r in records}
    providers = {p.id: p for p in db.scalars(select(Provider).where(Provider.id.in_(p_ids))).all()} if p_ids else {}
    services = {s.id: s for s in db.scalars(select(Service).where(Service.id.in_(s_ids))).all()} if s_ids else {}
    return {"total": total, "records": [
        _record_payload(r, providers.get(r.provider_id), services.get(r.service_id)) for r in records
    ]}


@router.get("/pricing/queue")
def verification_queue(db: Session = Depends(get_db)):
    pending = db.scalars(select(PricingRecord).where(PricingRecord.verification_status.in_(
        ["lead_unverified", "unverified_third_party", "provider_published_indicative"]
    ))).all()
    p_ids = {r.provider_id for r in pending}
    s_ids = {r.service_id for r in pending}
    providers = {p.id: p for p in db.scalars(select(Provider).where(Provider.id.in_(p_ids))).all()} if p_ids else {}
    services = {s.id: s for s in db.scalars(select(Service).where(Service.id.in_(s_ids))).all()} if s_ids else {}
    return {
        "pending": len(pending),
        "records": [_record_payload(r, providers.get(r.provider_id), services.get(r.service_id))
                    for r in pending],
        "workflow": [
            "Open the source URL and confirm the amount, protocol and branch.",
            "Verify the record if the provider still publishes that exact service at that price.",
            "Reject (mark lead_unverified) if the page no longer supports it.",
            "Expire records that are past their validity date.",
        ],
    }


@router.post("/pricing", status_code=201)
def create_pricing(payload: PricingRecordIn, request: Request,
                   admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    provider = db.scalar(select(Provider).where(Provider.slug == payload.provider_slug))
    service = db.scalar(select(Service).where(Service.key == payload.service_key))
    if not provider or not service:
        raise AppError("Unknown provider or service")
    if not payload.source_url.startswith(("http://", "https://")):
        raise AppError("A source URL is mandatory for every price record")
    if payload.discounted_price is not None and payload.discounted_price > payload.standard_price:
        raise AppError("Discounted price cannot exceed the standard price")

    existing_same_source = db.scalar(select(PricingRecord).where(
        PricingRecord.provider_id == provider.id,
        PricingRecord.service_id == service.id,
        PricingRecord.source_url == payload.source_url,
    ))
    if existing_same_source:
        raise AppError("A price for this provider, service and source URL already exists — update it "
                       "instead so the price history stays intact.")

    source_id = payload.source_id
    if not source_id:
        source_id = f"src-admin-{re.sub(r'[^a-z0-9]+', '-', provider.slug)[:28]}-{uuid.uuid4().hex[:8]}"
        db.add(PricingSource(id=source_id, publisher=provider.name, title="Administrator entry",
                             url=payload.source_url, source_type=payload.source_type,
                             retrieved_at=(payload.last_verified_at or date.today().isoformat()),
                             notes="Created through the admin pricing workflow."))
        db.flush()
    if not db.get(PricingSource, source_id):
        raise AppError("Unknown source_id")

    exists = db.scalar(select(PricingRecord).where(
        PricingRecord.provider_id == provider.id,
        PricingRecord.service_id == service.id,
        PricingRecord.source_id == source_id,
    ))
    if exists:
        raise AppError("A price for this provider, service and source already exists — update it instead "
                       "so the history stays intact.")

    record = PricingRecord(
        provider_id=provider.id, service_id=service.id, service_name_raw=payload.service_name_raw,
        service_category=service.category, standard_price=payload.standard_price,
        discounted_price=payload.discounted_price,
        price_nature=_price_nature_for(payload.source_type, payload.discounted_price),
        source_id=source_id, source_url=payload.source_url, source_type=payload.source_type,
        verification_status=payload.verification_status, confidence=payload.confidence,
        collected_at=date.today().isoformat(),
        last_verified_at=payload.last_verified_at or date.today().isoformat(),
        valid_until=payload.valid_until, room_category=payload.room_category,
        inclusions=payload.inclusions, notes=payload.notes, reviewed_by=admin.id,
        reviewed_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.flush()
    db.add(PriceVerification(pricing_record_id=record.id, action="created", previous_status=None,
                             new_status=record.verification_status, actor_id=admin.id,
                             comment="Initial entry"))
    write_audit(db, actor_id=admin.id, action="pricing.create", entity="pricing_record",
                entity_id=record.id, ip=client_ip(request),
                meta={"provider": provider.slug, "service": service.key, "price": payload.standard_price})
    db.commit()
    return _record_payload(record, provider, service)


@router.put("/pricing/{record_id}")
def update_pricing(record_id: str, payload: PricingRecordUpdate, request: Request,
                   admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    record = db.get(PricingRecord, record_id)
    if not record:
        raise NotFound("Pricing record not found")
    previous_status = record.verification_status
    changes = payload.model_dump(exclude_unset=True)
    if "source_url" in changes and changes["source_url"] is not None:
        if not str(changes["source_url"]).startswith(("http://", "https://")):
            raise AppError("A valid http(s) source URL is required")
    for field, value in changes.items():
        setattr(record, field, value)
    if record.discounted_price is not None and record.discounted_price > record.standard_price:
        raise AppError("Discounted price cannot exceed the standard price")
    record.reviewed_by = admin.id
    record.reviewed_at = datetime.now(timezone.utc)
    db.add(PriceVerification(pricing_record_id=record.id, action="updated",
                             previous_status=previous_status,
                             new_status=record.verification_status, actor_id=admin.id,
                             comment=str(changes)[:1000]))
    write_audit(db, actor_id=admin.id, action="pricing.update", entity="pricing_record",
                entity_id=record.id, ip=client_ip(request), meta=changes)
    db.commit()
    provider = db.get(Provider, record.provider_id)
    service = db.get(Service, record.service_id)
    return _record_payload(record, provider, service)


@router.post("/pricing/{record_id}/verify")
def verify_pricing(record_id: str, payload: VerifyRequest, request: Request,
                   admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    record = db.get(PricingRecord, record_id)
    if not record:
        raise NotFound("Pricing record not found")
    previous = record.verification_status
    if payload.action == "verify":
        new_status = "verified_official_web" if record.source_type == "official_website" else "admin_verified"
        record.last_verified_at = date.today().isoformat()
        record.confidence = "high"
    elif payload.action == "reject":
        new_status = "lead_unverified"
        record.confidence = "low"
    elif payload.action == "expire":
        new_status = "expired"
    else:
        new_status = "unverified_third_party"
        record.confidence = "low"
    record.verification_status = new_status
    record.reviewed_by = admin.id
    record.reviewed_at = datetime.now(timezone.utc)
    db.add(PriceVerification(pricing_record_id=record.id, action=payload.action,
                             previous_status=previous, new_status=new_status, actor_id=admin.id,
                             comment=payload.comment))
    write_audit(db, actor_id=admin.id, action=f"pricing.{payload.action}", entity="pricing_record",
                entity_id=record.id, ip=client_ip(request),
                meta={"previous": previous, "new": new_status})
    db.commit()
    return _record_payload(record, db.get(Provider, record.provider_id), db.get(Service, record.service_id))


@router.get("/pricing/{record_id}/history")
def pricing_history(record_id: str, db: Session = Depends(get_db)):
    record = db.get(PricingRecord, record_id)
    if not record:
        raise NotFound("Pricing record not found")
    rows = db.scalars(select(PriceVerification).where(PriceVerification.pricing_record_id == record_id)
                      .order_by(PriceVerification.created_at)).all()
    return {"record_id": record_id, "history": [
        {"action": r.action, "previous_status": r.previous_status, "new_status": r.new_status,
         "comment": r.comment, "actor_id": r.actor_id,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]}


@router.get("/sources")
def list_sources(db: Session = Depends(get_db)):
    sources = db.scalars(select(PricingSource)).all()
    rows = db.execute(
        select(PricingRecord.source_id, func.count()).group_by(PricingRecord.source_id)
    ).all()
    counts = {src_id: int(cnt) for src_id, cnt in rows}
    return {"sources": [
        {"id": s.id, "publisher": s.publisher, "title": s.title, "url": s.url,
         "source_type": s.source_type, "retrieved_at": s.retrieved_at, "notes": s.notes,
         "price_records": counts.get(s.id, 0)}
        for s in sources
    ]}


@router.get("/providers")
def list_providers(include_directory: bool = False,
                   limit: int = Query(default=200, ge=1, le=1000),
                   offset: int = Query(default=0, ge=0),
                   db: Session = Depends(get_db)):
    stmt = select(Provider)
    if not include_directory:
        stmt = stmt.where(Provider.listing_status != "directory_listing")
    providers = db.scalars(stmt.offset(offset).limit(limit)).all()
    rows = db.execute(
        select(PricingRecord.provider_id, func.count()).group_by(PricingRecord.provider_id)
    ).all()
    price_counts = {pid: int(cnt) for pid, cnt in rows}
    return {"providers": [
        {"id": p.id, "slug": p.slug, "name": p.name, "provider_type": p.provider_type,
         "category": p.category, "locality": p.locality, "address": p.address, "phone": p.phone,
         "listing_status": p.listing_status, "price_records": price_counts.get(p.id, 0),
         "source_url": p.source_url, "retrieved_at": p.retrieved_at, "notes": p.notes}
        for p in providers
    ]}


@router.get("/users")
def list_users(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    users = db.scalars(select(User).order_by(User.created_at.desc()).offset(offset).limit(limit)).all()
    return {"users": [
        {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role,
         "is_active": u.is_active, "created_at": u.created_at.isoformat(),
         "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}
        for u in users
    ]}


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    action: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{_escape_like(action)}%", escape="\\"))
    logs = db.scalars(stmt.offset(offset).limit(limit)).all()
    return {"logs": [
        {"id": l.id, "actor_id": l.actor_id, "action": l.action, "entity": l.entity,
         "entity_id": l.entity_id, "meta": l.meta, "ip": l.ip,
         "created_at": l.created_at.isoformat() if l.created_at else None}
        for l in logs
    ]}


@router.get("/feedback")
def list_feedback(
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Feedback).order_by(Feedback.created_at.desc()).offset(offset).limit(limit)
    ).all()
    return {"feedback": [
        {"id": f.id, "kind": f.kind, "message": f.message, "rating": f.rating, "status": f.status,
         "reference_id": f.reference_id, "created_at": f.created_at.isoformat()}
        for f in rows
    ]}


@router.post("/feedback/{feedback_id}/resolve")
def resolve_feedback(feedback_id: str, request: Request, admin: User = Depends(require_admin),
                     db: Session = Depends(get_db)):
    item = db.get(Feedback, feedback_id)
    if not item:
        raise NotFound("Feedback not found")
    item.status = "resolved"
    write_audit(db, actor_id=admin.id, action="feedback.resolve", entity="feedback",
                entity_id=item.id, ip=client_ip(request))
    db.commit()
    return {"id": item.id, "status": item.status}


@router.get("/models")
def list_models(db: Session = Depends(get_db)):
    rows = db.scalars(select(ModelVersion).order_by(ModelVersion.trained_at.desc())).all()
    return {
        "current": model_status(db),
        "versions": [
            {"id": m.id, "name": m.name, "version": m.version, "algorithm": m.algorithm,
             "status": m.status, "dataset_version": m.dataset_version, "sample_count": m.sample_count,
             "metrics": m.metrics, "artifact_path": m.artifact_path,
             "trained_at": m.trained_at.isoformat() if m.trained_at else None, "notes": m.notes}
            for m in rows
        ],
    }


@router.post("/models/train")
def train_models(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    result = train_model()
    write_audit(db, actor_id=admin.id, action="model.train", entity="model_version",
                ip=client_ip(request),
                meta={"status": result.get("status"), "samples": result.get("samples")})
    db.commit()
    return {"result": result,
            "note": "Training completed synchronously. Status 'insufficient_data' means the model was not "
                    "used for estimates.",
            "audit": {"actor": admin.id, "status": result.get("status"), "samples": result.get("samples")}}


@router.get("/quotes")
def list_quotes(db: Session = Depends(get_db)):
    rows = db.scalars(select(PriceQuote).order_by(PriceQuote.created_at.desc())).all()
    p_ids = {q.provider_id for q in rows}
    s_ids = {q.service_id for q in rows}
    providers = {p.id: p for p in db.scalars(select(Provider).where(Provider.id.in_(p_ids))).all()} if p_ids else {}
    services = {s.id: s for s in db.scalars(select(Service).where(Service.id.in_(s_ids))).all()} if s_ids else {}
    return {"quotes": [
        {"id": q.id, "provider": providers[q.provider_id].name if q.provider_id in providers else None,
         "service": services[q.service_id].name if q.service_id in services else None,
         "amount": q.amount, "inclusions": q.inclusions, "exclusions": q.exclusions,
         "valid_until": q.valid_until, "status": q.status, "evidence_url": q.evidence_url,
         "created_at": q.created_at.isoformat()}
        for q in rows
    ]}


@router.post("/quotes", status_code=201)
def create_quote(payload: QuoteIn, request: Request, admin: User = Depends(require_admin),
                 db: Session = Depends(get_db)):
    provider = db.scalar(select(Provider).where(Provider.slug == payload.provider_slug))
    service = db.scalar(select(Service).where(Service.key == payload.service_key))
    if not provider or not service:
        raise AppError("Unknown provider or service")
    quote = PriceQuote(provider_id=provider.id, service_id=service.id, amount=payload.amount,
                       inclusions=payload.inclusions, exclusions=payload.exclusions,
                       valid_until=payload.valid_until, contact_person=payload.contact_person,
                       evidence_url=payload.evidence_url, created_by=admin.id)
    db.add(quote)
    write_audit(db, actor_id=admin.id, action="quote.create", entity="price_quote",
                meta={"provider": provider.slug, "service": service.key, "amount": payload.amount},
                ip=client_ip(request))
    db.commit()
    return {"id": quote.id, "status": quote.status}


@router.post("/quotes/{quote_id}/approve", status_code=201)
def approve_quote(quote_id: str, request: Request, admin: User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    quote = db.get(PriceQuote, quote_id)
    if not quote:
        raise NotFound("Quote not found")
    if quote.status == "approved":
        raise AppError("Quote already approved")
    service = db.get(Service, quote.service_id)
    provider = db.get(Provider, quote.provider_id)
    if not service or not provider:
        raise NotFound("Associated provider or service no longer exists")
    source_id = f"src-quote-{quote.id}"
    if db.get(PricingSource, source_id):
        raise Conflict("A pricing source for this quotation already exists")
    db.add(PricingSource(id=source_id, publisher=provider.name,
                         title="Provider quotation", url=quote.evidence_url or f"pulseline://quote/{quote.id}",
                         source_type="provider_quotation",
                         retrieved_at=date.today().isoformat(),
                         notes=f"Authorised quotation recorded by administrator {admin.id}."))
    db.flush()
    record = PricingRecord(
        provider_id=quote.provider_id, service_id=quote.service_id,
        service_name_raw=service.name, service_category=service.category,
        standard_price=quote.amount, price_nature="quotation",
        source_id=source_id, source_url=quote.evidence_url or f"pulseline://quote/{quote.id}",
        source_type="provider_quotation", verification_status="verified_quotation", confidence="high",
        collected_at=date.today().isoformat(), last_verified_at=date.today().isoformat(),
        valid_until=quote.valid_until, inclusions=quote.inclusions, notes=quote.exclusions,
        reviewed_by=admin.id, reviewed_at=datetime.now(timezone.utc),
    )
    try:
        db.add(record)
        db.flush()
        db.add(PriceVerification(pricing_record_id=record.id, action="quotation_approved",
                                 previous_status=None, new_status="verified_quotation", actor_id=admin.id,
                                 comment="Converted from provider quotation"))
        quote.status = "approved"
        write_audit(db, actor_id=admin.id, action="quote.approve", entity="price_quote",
                    entity_id=quote.id, ip=client_ip(request), meta={"pricing_record": record.id})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("A pricing record for this quotation already exists") from exc
    return {"pricing_record_id": record.id, "status": record.verification_status}
