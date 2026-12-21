"""Unified healthcare retrieval across all five PulseLine datasets.

This module is additive: the relational tables remain the source of truth and the existing
``rag_service``/``vector_store`` knowledge path is untouched. It maintains one searchable
index (``rag_records``) over:

* hospitals (national directory),
* medical rates (CGHS / PM-JAY / provider schedule rows),
* curated providers,
* provider-published prices,
* curated knowledge documents.

Retrieval combines pgvector cosine similarity, PostgreSQL full-text search, exact/partial
lexical matching and structured SQL filters (record type, city, state, category, service,
verification status). It returns at most 10 records, never the whole database. Government
reference rates and provider-published prices are labelled differently in both the record
text and the assistant sources.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from sqlalchemy import case, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import (
    Hospital,
    KnowledgeDocument,
    MedicalRate,
    PricingRecord,
    Provider,
    RAGIndexRun,
    RAGRecord,
    Service,
)
from app.services.embeddings import EMBED_DIM, cosine, embed_text, embed_texts

logger = logging.getLogger("pulseline.rag")

RECORD_TYPES = ("hospital", "medical_rate", "provider", "provider_price", "knowledge_document")
SOURCE_TABLES = {
    "hospital": "hospitals",
    "medical_rate": "medical_rates",
    "provider": "providers",
    "provider_price": "pricing_records",
    "knowledge_document": "knowledge_documents",
}
DEFAULT_LIMIT = 8
MIN_LIMIT = 5
MAX_LIMIT = 10
DEFAULT_MIN_SCORE = 0.10
CANDIDATE_LIMIT = 80
JSON_CANDIDATE_LIMIT = 2500

GOVERNMENT_RATE_TERMS = (
    "cghs", "pm-jay", "pmjay", "pm jay", "government rate", "government reference",
    "govt rate", "reference rate", "schedule rate", "sarkari rate", "sarkari dar",
    "सरकारी दर", "सरकारी रेट", "सीजीएचएस",
    "पीएम जय", "पीएमजय", "संदर्भ दर",
)
HOSPITAL_TERMS = (
    "hospital", "hospitals", "clinic", "nursing home", "medical college", "aiims",
    "aspatal", "haspatal", "aspataal",
    "अस्पताल", "हॉस्पिटल", "क्लिनिक", "नर्सिंग होम", "मेडिकल कॉलेज",
)
PROVIDER_TERMS = (
    "provider", "provider price", "diagnostic", "diagnostics", "pathlab", "path lab",
    "laboratory", "lab", "centre", "center", "scan centre", "scan center", "doctor",
    "प्रदाता", "डायग्नोस्टिक", "पैथलैब", "लैब", "केंद्र", "सेंटर", "डॉक्टर",
)
PRICE_TERMS = (
    "price", "prices", "cost", "costs", "charge", "charges", "rate", "rates", "fee",
    "fees", "kharcha", "kharch", "kimat", "keemat", "kitna", "kitne", "कीमत", "दाम",
    "खर्च", "शुल्क", "दर", "कितना", "कितने",
)
KNOWLEDGE_TERMS = (
    "prepare", "preparation", "what is", "how to", "why", "symptom", "symptoms",
    "guide", "meaning", "difference", "side effect", "after", "before", "report",
    "तैयारी", "क्या है", "कैसे", "लक्षण", "मतलब", "अंतर", "रिपोर्ट", "जानकारी",
)

# Query expansion for Hindi/Hinglish. The original query is always kept; these variants
# are added so a Devanagari question can match English source text (and vice versa).
_ALIASES: dict[str, tuple[str, ...]] = {
    "अस्पताल": ("hospital",), "अस्पतालों": ("hospital",), "हॉस्पिटल": ("hospital",),
    "aspatal": ("hospital",), "haspatal": ("hospital",), "aspataal": ("hospital",),
    "क्लिनिक": ("clinic",), "डॉक्टर": ("doctor",), "डायग्नोस्टिक": ("diagnostic",),
    "लैब": ("lab",), "पैथलैब": ("pathlab",), "केंद्र": ("centre", "center"),
    "सेंटर": ("centre", "center"), "कीमत": ("price",), "दाम": ("price",),
    "खर्च": ("cost",), "शुल्क": ("fee",), "दर": ("rate",), "कितना": ("cost", "price"),
    "कितने": ("cost", "price"), "जांच": ("test",), "जाँच": ("test",),
    "रिपोर्ट": ("report",), "तैयारी": ("prepare", "preparation"), "लक्षण": ("symptom",),
    "इलाज": ("treatment",), "सर्जरी": ("surgery",), "ऑपरेशन": ("operation",),
    "सरकारी": ("government",), "संदर्भ": ("reference",), "सत्यापित": ("verified",),
    "असत्यापित": ("unverified",), "प्रकाशित": ("published",), "भोपाल": ("bhopal",),
    "इंदौर": ("indore",), "दिल्ली": ("delhi",), "मुंबई": ("mumbai",),
    "एमआरआई": ("mri",), "सीटी": ("ct",), "अल्ट्रासाउंड": ("ultrasound", "usg"),
    "खून": ("blood",), "रक्त": ("blood",), "पैथोलॉजी": ("pathology",),
    "इमरजेंसी": ("emergency",), "आपातकाल": ("emergency",),
}
_CITY_ALIASES = {
    "bhopal": "Bhopal", "भोपाल": "Bhopal", "indore": "Indore", "इंदौर": "Indore",
    "delhi": "Delhi", "दिल्ली": "Delhi", "new delhi": "New Delhi", "mumbai": "Mumbai",
    "मुंबई": "Mumbai", "pune": "Pune", "पुणे": "Pune", "jaipur": "Jaipur",
    "जयपुर": "Jaipur", "lucknow": "Lucknow", "लखनऊ": "Lucknow", "nagpur": "Nagpur",
    "नागपुर": "Nagpur", "gwalior": "Gwalior", "ग्वालियर": "Gwalior", "jabalpur": "Jabalpur",
    "जबलपुर": "Jabalpur", "ujjain": "Ujjain", "उज्जैन": "Ujjain", "sagar": "Sagar",
    "सागर": "Sagar", "rewa": "Rewa", "रीवा": "Rewa", "satna": "Satna", "सतना": "Satna",
    "hyderabad": "Hyderabad", "हैदराबाद": "Hyderabad", "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru", "बेंगलुरु": "Bengaluru", "chennai": "Chennai",
    "चेन्नई": "Chennai", "kolkata": "Kolkata", "कोलकाता": "Kolkata",
    "ahmedabad": "Ahmedabad", "अहमदाबाद": "Ahmedabad", "surat": "Surat",
    "सूरत": "Surat", "patna": "Patna", "पटना": "Patna", "ranchi": "Ranchi",
    "रांची": "Ranchi", "raipur": "Raipur", "रायपुर": "Raipur",
}
_STATE_ALIASES = {
    "madhya pradesh": "Madhya Pradesh", "mp": "Madhya Pradesh",
    "मध्य प्रदेश": "Madhya Pradesh", "maharashtra": "Maharashtra",
    "महाराष्ट्र": "Maharashtra", "uttar pradesh": "Uttar Pradesh",
    "उत्तर प्रदेश": "Uttar Pradesh", "rajasthan": "Rajasthan", "राजस्थान": "Rajasthan",
    "delhi": "Delhi", "दिल्ली": "Delhi", "gujarat": "Gujarat", "गुजरात": "Gujarat",
    "karnataka": "Karnataka", "कर्नाटक": "Karnataka", "tamil nadu": "Tamil Nadu",
    "तमिलनाडु": "Tamil Nadu", "west bengal": "West Bengal", "पश्चिम बंगाल": "West Bengal",
}
_SERVICE_ALIASES = {
    "mri": "MRI", "magnetic resonance": "MRI", "एमआरआई": "MRI",
    "ct": "CT", "computed tomography": "CT", "सीटी": "CT",
    "usg": "USG", "ultrasound": "USG", "sonography": "USG", "अल्ट्रासाउंड": "USG",
    "x-ray": "X-Ray", "xray": "X-Ray", "एक्स-रे": "X-Ray",
    "blood test": "Blood Test", "pathology": "Pathology", "पैथोलॉजी": "Pathology",
    "ecg": "ECG", "echo": "Echo", "pet scan": "PET Scan", "pet-ct": "PET CT",
    "dialysis": "Dialysis", "सर्जरी": "Surgery", "surgery": "Surgery",
}
_STOPWORDS = {
    "a", "an", "and", "are", "at", "be", "by", "for", "from", "has", "have", "in", "is",
    "it", "me", "my", "of", "on", "or", "the", "to", "with", "what", "which", "who",
    "ka", "ki", "ke", "me", "mein", "hai", "hain", "kya", "kaun", "kahan", "kitna",
    "kitne", "aur", "ko", "se", "par", "kaise", "karo", "batao", "chahiye", "please",
    "क्या", "कौन", "कहाँ", "कहां", "में", "का", "की", "के", "है", "हैं", "और", "को",
    "से", "पर", "कैसे", "बताओ", "चाहिए",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean(value: object, limit: int | None = None) -> str:
    if value is None:
        return ""
    text_value = re.sub(r"\s+", " ", str(value)).strip()
    return text_value[:limit] if limit else text_value


def _json_safe(value: object) -> object:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _money(amount: float | None, currency: str = "INR") -> str:
    if amount is None:
        return "amount not published"
    symbol = "₹" if (currency or "INR").upper() == "INR" else f"{currency} "
    return f"{symbol}{amount:,.0f}"


def _stable_id(record_type: str, source_pk: str) -> str:
    return f"{record_type}:{source_pk}"


def _content_hash(payload: dict) -> str:
    canonical = json.dumps(_json_safe(payload), sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _source_updated(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _effective_date(notes: str | None) -> str | None:
    if not notes:
        return None
    match = re.search(
        r"(?:effective|w\.e\.f\.?|wef)\s*(?:from\s*)?([0-9]{1,2}[./-][0-9]{1,2}[./-][0-9]{2,4}"
        r"|[0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})",
        notes, re.IGNORECASE,
    )
    return match.group(1) if match else None


def _record(record_type: str, source_pk: str, source_table: str, *, text: str,
            metadata: dict, source_url: str | None, source_description: str | None,
            city: str | None = None, state: str | None = None,
            category: str | None = None, service: str | None = None,
            verification_status: str | None = None,
            source_updated_at: datetime | None = None) -> dict:
    fields = {
        "id": _stable_id(record_type, source_pk),
        "record_type": record_type,
        "source_table": source_table,
        "source_pk": str(source_pk),
        "searchable_text": _clean(text, 12000),
        "record_metadata": _json_safe(metadata),
        "source_url": source_url,
        "source_description": source_description,
        "city": _clean(city, 120) or None,
        "state": _clean(state, 120) or None,
        "category": _clean(category, 120) or None,
        "service": _clean(service, 240) or None,
        "verification_status": _clean(verification_status, 60) or None,
        "source_updated_at": source_updated_at,
    }
    fields["content_hash"] = _content_hash({
        key: value for key, value in fields.items() if key not in {"id", "source_updated_at"}
    })
    return fields


def hospital_record(row: Hospital) -> dict:
    specialties = ", ".join(_clean(item) for item in (row.specialties or []) if _clean(item))
    facilities = ", ".join(_clean(item) for item in (row.facilities or []) if _clean(item))
    lines = [
        "Hospital directory listing. अस्पताल. Not a priced or verified provider unless "
        "the verification field says so.",
        f"Hospital name: {row.name}",
        f"Address: {_clean(row.address) or 'not published'}",
        f"City: {_clean(row.city) or 'not published'} · District: {_clean(row.district) or 'not published'} "
        f"· State: {_clean(row.state) or 'not published'} · PIN: {_clean(row.pincode) or 'not published'}",
        f"Category: {_clean(row.hospital_category) or 'not published'} · Care type: "
        f"{_clean(row.care_type) or 'not published'} · Ownership: {_clean(row.ownership) or 'not published'}",
        f"Specialties: {specialties or 'not published'}",
        f"Facilities: {facilities or 'not published'}",
        f"Contact: {_clean(row.phone) or 'not published'} · Emergency: "
        f"{_clean(row.emergency_phone) or 'not published'} · Email: {_clean(row.email) or 'not published'}",
        f"Website: {_clean(row.website) or 'not published'} · Accreditation: "
        f"{_clean(row.accreditation) or 'not published'} · Beds: {row.beds or 'not published'}",
        f"Verification: {_clean(row.verification_status)}",
        ("Directory listing status: Unverified directory listing."
         if row.verification_status == "unverified_directory" else ""),
        f"Source: {_clean(row.source_name)} · {_clean(row.source_url)} · retrieved "
        f"{_clean(row.source_retrieved_at)}",
    ]
    metadata = {
        "name": row.name,
        "external_id": row.external_id,
        "hospital_category": row.hospital_category,
        "care_type": row.care_type,
        "ownership": row.ownership,
        "address": row.address,
        "city": row.city,
        "district": row.district,
        "state": row.state,
        "pincode": row.pincode,
        "phone": row.phone,
        "emergency_phone": row.emergency_phone,
        "email": row.email,
        "website": row.website,
        "specialties": row.specialties or [],
        "facilities": row.facilities or [],
        "accreditation": row.accreditation,
        "beds": row.beds,
        "source_name": row.source_name,
        "source_retrieved_at": row.source_retrieved_at,
        "verification_label": ("Unverified directory listing"
                               if row.verification_status == "unverified_directory"
                               else _clean(row.verification_status)),
    }
    return _record(
        "hospital", row.external_id, "hospitals", text="\n".join(lines), metadata=metadata,
        source_url=row.source_url,
        source_description=f"National hospital directory · {row.source_name}",
        city=row.city, state=row.state,
        category=row.hospital_category or row.care_type,
        verification_status=row.verification_status,
        source_updated_at=_source_updated(row.updated_at or row.created_at),
    )


def medical_rate_record(row: MedicalRate) -> dict:
    source_upper = (row.source_name or "").upper()
    is_government = ("CGHS" in source_upper or "PM-JAY" in source_upper
                     or "PMJAY" in source_upper or "GOVERNMENT" in source_upper)
    label = "Government reference rate" if is_government else "Published medical rate"
    effective = _effective_date(row.notes)
    lines = [
        f"{label}. This is not a confirmed quotation from a particular hospital.",
        f"Procedure: {row.procedure_name}",
        f"Code: {row.code} · Category: {row.category} · Specialty: {_clean(row.specialty) or 'not published'}",
        f"Amount: {_money(row.amount, row.currency)} per {_clean(row.unit) or 'unit'} "
        f"(published base {_money(row.base_amount, row.currency)}; Bhopal tier {row.city_tier}, "
        f"ward {row.ward}, accreditation {row.accreditation}).",
        f"Policy: {row.multiplier_policy} · Indicative: {'yes' if row.is_indicative else 'no'}",
        f"Effective date: {effective or 'see source notes'} · Source: {row.source_name} · {row.source_url}",
        f"Notes: {_clean(row.notes) or 'none'}",
        f"Inclusions: {_clean(row.inclusions) or 'not published'}",
    ]
    metadata = {
        "procedure_name": row.procedure_name,
        "code": row.code,
        "source_name": row.source_name,
        "category": row.category,
        "specialty": row.specialty,
        "amount": row.amount,
        "base_amount": row.base_amount,
        "currency": row.currency,
        "unit": row.unit,
        "city_tier": row.city_tier,
        "ward": row.ward,
        "accreditation": row.accreditation,
        "multiplier_policy": row.multiplier_policy,
        "is_indicative": row.is_indicative,
        "is_government_reference": is_government,
        "effective_date": effective,
        "notes": row.notes,
        "inclusions": row.inclusions,
        "label": label,
    }
    return _record(
        "medical_rate", row.id, "medical_rates", text="\n".join(lines), metadata=metadata,
        source_url=row.source_url,
        source_description=(f"{label} · {row.source_name} · not a hospital quote"),
        category=row.category, service=row.procedure_name,
        verification_status=("government_reference_rate" if is_government
                             else "published_medical_rate"),
        source_updated_at=_source_updated(row.updated_at or row.created_at),
    )


def provider_record(row: Provider) -> dict:
    lines = [
        "Curated provider listing for Bhopal. Not every listing has a published price.",
        f"Provider: {row.name} · Type: {row.provider_type} · Category: {row.category}",
        f"Branch/locality: {_clean(row.branch) or 'not published'} · Address: "
        f"{_clean(row.address) or 'not published'} · City: {_clean(row.city) or 'not published'} "
        f"· State: {_clean(row.state) or 'not published'}",
        f"Contact: {_clean(row.phone) or 'not published'} · Website: {_clean(row.website) or 'not published'}",
        f"Services: {_clean(row.services_summary) or 'not published'}",
        f"Listing status: {_clean(row.listing_status)} · Emergency capability: "
        f"{_clean(row.emergency_capability)}",
        f"Notes: {_clean(row.notes) or 'none'}",
        f"Source: {_clean(row.source_url) or 'not published'} · retrieved {_clean(row.retrieved_at)}",
    ]
    metadata = {
        "name": row.name,
        "slug": row.slug,
        "provider_type": row.provider_type,
        "category": row.category,
        "branch": row.branch,
        "address": row.address,
        "locality": row.locality,
        "city": row.city,
        "state": row.state,
        "phone": row.phone,
        "website": row.website,
        "services_summary": row.services_summary,
        "listing_status": row.listing_status,
        "emergency_capability": row.emergency_capability,
        "notes": row.notes,
        "source_url": row.source_url,
        "retrieved_at": row.retrieved_at,
    }
    return _record(
        "provider", row.id, "providers", text="\n".join(lines), metadata=metadata,
        source_url=row.source_url,
        source_description="Curated Bhopal provider record",
        city=row.city, state=row.state, category=row.category,
        verification_status=row.listing_status,
        source_updated_at=_source_updated(row.created_at),
    )


def provider_price_record(price: PricingRecord, provider: Provider, service: Service | None) -> dict:
    service_name = (service.name if service else None) or price.service_name_raw
    provider_published = (
        price.source_type in {"official_website", "provider_quotation"}
        and not (price.verification_status or "").startswith("unverified")
        and price.verification_status != "lead_unverified"
    )
    label = "Provider-published price" if provider_published else "Third-party listed price"
    lines = [
        f"{label}. This is a published/listed price, not a confirmed quotation.",
        f"Provider: {provider.name} · City: {_clean(provider.city) or 'not published'} "
        f"· Locality: {_clean(provider.locality) or 'not published'}",
        f"Service: {service_name} · Raw service name: {price.service_name_raw} "
        f"· Category: {_clean(price.service_category) or (service.category if service else 'not published')}",
        f"Standard price: {_money(price.standard_price, price.currency)} · Discounted price: "
        f"{_money(price.discounted_price, price.currency) if price.discounted_price else 'not published'} "
        f"· Price nature: {price.price_nature}",
        f"Verification: {price.verification_status} · Source type: {price.source_type} "
        f"· Confidence: {price.confidence}",
        f"Last verified: {price.last_verified_at} · Collected: {price.collected_at} "
        f"· Valid until: {_clean(price.valid_until) or 'not published'}",
        f"Source: {price.source_url}",
        f"Inclusions: {_clean(price.inclusions) or 'not published'} · Notes: {_clean(price.notes) or 'none'}",
    ]
    metadata = {
        "provider_id": provider.id,
        "provider_name": provider.name,
        "provider_slug": provider.slug,
        "provider_city": provider.city,
        "provider_phone": provider.phone,
        "service_id": price.service_id,
        "service_name": service_name,
        "service_name_raw": price.service_name_raw,
        "service_key": service.key if service else None,
        "category": price.service_category or (service.category if service else None),
        "standard_price": price.standard_price,
        "discounted_price": price.discounted_price,
        "currency": price.currency,
        "price_nature": price.price_nature,
        "source_type": price.source_type,
        "source_url": price.source_url,
        "verification_status": price.verification_status,
        "confidence": price.confidence,
        "collected_at": price.collected_at,
        "last_verified_at": price.last_verified_at,
        "valid_until": price.valid_until,
        "notes": price.notes,
        "inclusions": price.inclusions,
        "label": label,
        "provider_published": provider_published,
    }
    return _record(
        "provider_price", price.id, "pricing_records", text="\n".join(lines), metadata=metadata,
        source_url=price.source_url,
        source_description=(f"{label} · not a confirmed quotation"),
        city=provider.city, state=provider.state,
        category=price.service_category or (service.category if service else None),
        service=service_name, verification_status=price.verification_status,
        source_updated_at=_source_updated(price.created_at),
    )


def knowledge_record(row: KnowledgeDocument) -> dict:
    lines = [
        "Curated PulseLine knowledge document. General health education/navigation, not a diagnosis.",
        f"Title: {row.title}",
        f"Category: {row.category} · Language: {row.language}",
        f"Content: {row.content}",
        f"Source: {_clean(row.source_url) or 'not published'} · Note: {_clean(row.source_note) or 'none'}",
    ]
    metadata = {
        "slug": row.slug,
        "title": row.title,
        "category": row.category,
        "language": row.language,
        "source_note": row.source_note,
        "source_url": row.source_url,
    }
    return _record(
        "knowledge_document", row.slug, "knowledge_documents", text="\n".join(lines),
        metadata=metadata, source_url=row.source_url,
        source_description="Curated PulseLine knowledge document",
        category=row.category, verification_status="curated_knowledge",
        source_updated_at=_source_updated(row.embedded_at),
    )


def _source_count(db: Session, record_type: str) -> int:
    model = {"hospital": Hospital, "medical_rate": MedicalRate, "provider": Provider,
             "provider_price": PricingRecord, "knowledge_document": KnowledgeDocument}[record_type]
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


def _iter_batches(db: Session, record_type: str, after: str, batch_size: int) -> list[tuple[str, dict]]:
    """Return ``(cursor, record_dict)`` for the next batch of one source table."""
    if record_type == "hospital":
        rows = db.scalars(select(Hospital).where(Hospital.id > after).order_by(Hospital.id)
                          .limit(batch_size)).all()
        return [(row.id, hospital_record(row)) for row in rows]
    if record_type == "medical_rate":
        rows = db.scalars(select(MedicalRate).where(MedicalRate.id > after)
                          .order_by(MedicalRate.id).limit(batch_size)).all()
        return [(row.id, medical_rate_record(row)) for row in rows]
    if record_type == "provider":
        rows = db.scalars(select(Provider)
                          .where(Provider.id > after)
                          .where(Provider.listing_status != "directory_listing")
                          .order_by(Provider.id)
                          .limit(batch_size)).all()
        return [(row.id, provider_record(row)) for row in rows]
    if record_type == "knowledge_document":
        rows = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.id > after)
                          .order_by(KnowledgeDocument.id).limit(batch_size)).all()
        return [(row.id, knowledge_record(row)) for row in rows]
    if record_type == "provider_price":
        stmt = (select(PricingRecord, Provider, Service)
                .join(Provider, PricingRecord.provider_id == Provider.id)
                .outerjoin(Service, PricingRecord.service_id == Service.id)
                .where(PricingRecord.id > after).order_by(PricingRecord.id).limit(batch_size))
        return [(price.id, provider_price_record(price, provider, service))
                for price, provider, service in db.execute(stmt).all()]
    raise ValueError(f"unknown record type: {record_type}")


def _selected_types(record_types: Iterable[str] | None) -> list[str]:
    if not record_types:
        return list(RECORD_TYPES)
    selected = []
    for item in record_types:
        key = str(item).strip().lower()
        if key not in RECORD_TYPES:
            raise ValueError(f"unknown record type: {item}")
        if key not in selected:
            selected.append(key)
    return selected


def _existing(db: Session, ids: list[str]) -> dict[str, RAGRecord]:
    if not ids:
        return {}
    try:
        rows = db.scalars(select(RAGRecord).where(RAGRecord.id.in_(ids))).all()
    except Exception:
        # A dry run may legitimately happen before the additive migration.
        db.rollback()
        return {}
    return {row.id: row for row in rows}


def _pg_fts_column(db: Session) -> bool:
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return False
    try:
        return bool(db.execute(text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'rag_records' AND column_name = 'search_vector'"
        )).scalar())
    except Exception:
        return False


def _pg_vector_column(db: Session) -> bool:
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return False
    try:
        value = db.execute(text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'rag_records' AND column_name = 'embedding_vec'"
        )).scalar()
        return bool(value)
    except Exception:
        return False


def _write_pg_vectors(db: Session, rows: list[tuple[str, list[float]]]) -> None:
    if not rows or not _pg_vector_column(db):
        return
    payload = [{"id": record_id, "vec": json.dumps(vector)} for record_id, vector in rows
               if vector and len(vector) == EMBED_DIM]
    if not payload:
        return
    try:
        db.execute(
            text("UPDATE rag_records SET embedding_vec = CAST(:vec AS vector) WHERE id = :id"),
            payload,
        )
    except Exception as exc:  # do not fail the whole batch if pgvector DDL is partial
        logger.warning("pgvector write skipped: %s", type(exc).__name__)


def dry_run(db: Session, *, record_types: Iterable[str] | None = None,
            limit: int | None = None, usd_per_1k_chars: float = 0.000025) -> dict:
    """Measure what an index run would do without writing or calling an embedding API."""
    started = time.perf_counter()
    types = _selected_types(record_types)
    report: dict = {
        "mode": "dry_run",
        "writes_performed": False,
        "embedding_api_calls_made": 0,
        "record_types": {},
        "totals": {"source_rows": 0, "indexable": 0, "new": 0, "changed": 0,
                   "unchanged": 0, "missing_embeddings": 0, "estimated_chars": 0,
                   "estimated_tokens": 0, "estimated_embedding_requests": 0,
                   "estimated_cost_usd": 0.0},
        "embedding_model": "configured Gemini embedding model or local hash fallback",
        "usd_per_1k_chars": usd_per_1k_chars,
        "note": ("Dry run only. No rows were written and no embedding request was made. "
                 "Estimates use chars/4 for tokens and the supplied per-1K-character rate; "
                 "confirm current provider pricing before a production run."),
    }
    for record_type in types:
        source_rows = _source_count(db, record_type)
        after = ""
        examined = new = changed = unchanged = missing = 0
        chars = 0
        while True:
            batch = _iter_batches(db, record_type, after, 500)
            if not batch:
                break
            after = batch[-1][0]
            ids = [record["id"] for _, record in batch]
            existing = _existing(db, ids)
            for _, record in batch:
                examined += 1
                if limit is not None and examined > limit:
                    break
                chars += len(record["searchable_text"])
                current = existing.get(record["id"])
                if current is None:
                    new += 1
                elif current.content_hash != record["content_hash"]:
                    changed += 1
                elif not current.has_embedding:
                    missing += 1
                else:
                    unchanged += 1
            if limit is not None and examined >= limit:
                break
        if limit is not None:
            examined = min(examined, limit)
        indexable = examined
        to_embed = new + changed + missing
        report["record_types"][record_type] = {
            "source_rows": source_rows,
            "examined": examined,
            "indexable": indexable,
            "new": new,
            "changed": changed,
            "unchanged": unchanged,
            "missing_embeddings": missing,
            "estimated_chars": chars,
        }
        totals = report["totals"]
        totals["source_rows"] += source_rows
        totals["indexable"] += indexable
        totals["new"] += new
        totals["changed"] += changed
        totals["unchanged"] += unchanged
        totals["missing_embeddings"] += missing
        totals["estimated_chars"] += chars
        totals["estimated_tokens"] += math.ceil(chars / 4)
        totals["estimated_embedding_requests"] += math.ceil(to_embed / 100) if to_embed else 0
    totals = report["totals"]
    totals["estimated_cost_usd"] = round(totals["estimated_chars"] / 1000 * usd_per_1k_chars, 6)
    report["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return report


def index_records(db: Session, *, record_types: Iterable[str] | None = None,
                  execute: bool = False, provider: str = "auto", batch_size: int = 50,
                  limit: int | None = None, resume_run_id: str | None = None,
                  max_retries: int = 2, progress_cb=None) -> dict:
    """Idempotently index source rows with checkpoints and content-hash skipping.

    ``execute=False`` is a dry run. With ``execute=True`` the caller has explicitly asked for
    writes. A separate CLI process owns production runs, so request latency is unaffected.
    """
    if not execute:
        return dry_run(db, record_types=record_types, limit=limit)
    types = _selected_types(record_types)
    provider = (provider or "auto").lower()
    if provider not in {"auto", "gemini", "local"}:
        raise ValueError("provider must be auto, gemini or local")
    batch_size = max(1, min(int(batch_size), 500))

    run = None
    if resume_run_id:
        run = db.get(RAGIndexRun, resume_run_id)
        if run is None:
            raise ValueError("index run not found")
        if run.status not in {"running", "partial", "failed"}:
            raise ValueError(f"run is not resumable (status={run.status})")
        if record_types is None and run.record_types not in {None, "", "all"}:
            types = _selected_types(str(run.record_types).split(","))
    if run is None:
        run = RAGIndexRun(mode="bulk" if limit is None else "sample",
                          record_types=",".join(types), embedding_provider=provider,
                          status="running",
                          total=sum(_source_count(db, item) for item in types),
                          started_at=_now())
        db.add(run)
        db.commit()
    run.status = "running"
    run.embedding_provider = provider
    run.last_error = None
    run.updated_at = _now()
    db.commit()

    pg_vector = _pg_vector_column(db)
    details = dict(run.details or {})
    cursors = dict(details.get("cursors") or {})
    completed_types = set(details.get("completed_types") or [])
    failures: list[dict] = list(details.get("recent_failures") or [])
    started = time.perf_counter()

    try:
        for record_type in types:
            if record_type in completed_types:
                continue
            run.current_type = record_type
            after = str(cursors.get(record_type) or "")
            processed_this_type = 0
            while True:
                batch = _iter_batches(db, record_type, after, batch_size)
                if not batch:
                    completed_types.add(record_type)
                    cursors.pop(record_type, None)
                    details.update({"cursors": cursors, "completed_types": sorted(completed_types)})
                    run.details = details
                    db.commit()
                    break
                if limit is not None and processed_this_type >= limit:
                    break
                if limit is not None:
                    batch = batch[:max(0, limit - processed_this_type)]
                if not batch:
                    break
                after = batch[-1][0]
                processed_this_type += len(batch)

                existing = _existing(db, [record["id"] for _, record in batch])
                pending: list[dict] = []
                for _, record in batch:
                    current = existing.get(record["id"])
                    provider_mismatch = (
                        provider in {"gemini", "local"} and current is not None
                        and current.embedding_provider
                        and not current.embedding_provider.startswith(provider)
                    )
                    if (current is not None and current.content_hash == record["content_hash"]
                            and current.has_embedding and not provider_mismatch):
                        run.skipped += 1
                        continue
                    pending.append(record)
                run.processed += len(batch)

                vectors: dict[str, list[float] | None] = {}
                providers: dict[str, str] = {}
                if pending:
                    texts = [record["searchable_text"] for record in pending]
                    results = None
                    for attempt in range(max(0, max_retries) + 1):
                        try:
                            results = embed_texts(texts, provider=provider)
                            if results and any(vector is not None for vector, _ in results):
                                break
                        except Exception as exc:  # provider/network failure
                            run.last_error = f"{type(exc).__name__}: {exc}"[:500]
                        if attempt < max_retries:
                            time.sleep(0.5 * (2 ** attempt))
                    if not results:
                        results = [(None, "unavailable") for _ in pending]
                    for record, (vector, used_provider) in zip(pending, results):
                        vectors[record["id"]] = vector
                        providers[record["id"]] = used_provider
                        if vector is None:
                            run.failed += 1
                            failure = {"record_id": record["id"], "reason": "embedding_failed",
                                       "provider": used_provider}
                            failures.append(failure)
                            logger.warning("embedding failed for %s", record["id"])
                        else:
                            run.embedded += 1

                now = _now()
                pg_rows: list[tuple[str, list[float]]] = []
                for record in pending:
                    current = existing.get(record["id"])
                    vector = vectors.get(record["id"], current.embedding if current else None)
                    used_provider = providers.get(record["id"],
                                                  current.embedding_provider if current else None)
                    if current is None:
                        current = RAGRecord(id=record["id"], record_type=record["record_type"],
                                            source_table=record["source_table"],
                                            source_pk=record["source_pk"], created_at=now)
                        db.add(current)
                    for field in ("searchable_text", "record_metadata", "source_url",
                                  "source_description", "city", "state", "category", "service",
                                  "verification_status", "content_hash"):
                        setattr(current, field, record[field])
                    current.source_updated_at = record["source_updated_at"]
                    # On PostgreSQL with pgvector, keep the embedding only in the native
                    # vector column (saves the JSON duplicate); SQLite/pre-migration keeps
                    # the portable JSON vector.
                    current.embedding = None if pg_vector else vector
                    current.embedding_provider = used_provider
                    current.embedding_dimensions = len(vector) if vector else EMBED_DIM
                    current.has_embedding = bool(vector)
                    current.updated_at = now
                    current.indexed_at = now
                    if pg_vector and vector and len(vector) == EMBED_DIM:
                        pg_rows.append((record["id"], vector))
                    run.indexed += 1
                db.flush()
                _write_pg_vectors(db, pg_rows)
                run.cursor = after
                run.current_type = record_type
                cursors[record_type] = after
                if len(failures) > 20:
                    failures = failures[-20:]
                details["cursors"] = cursors
                details["completed_types"] = sorted(completed_types)
                details["recent_failures"] = failures
                run.details = details
                run.updated_at = now
                db.commit()
                logger.info("indexed %s batch=%s processed=%s failed=%s", record_type,
                            len(batch), run.processed, run.failed)
                if progress_cb:
                    progress_cb({"record_type": record_type, "batch": len(batch),
                                 "processed": run.processed, "indexed": run.indexed,
                                 "skipped": run.skipped, "failed": run.failed})
                if limit is not None and processed_this_type >= limit:
                    break
            if limit is not None and processed_this_type >= limit:
                # A sample run intentionally leaves the remaining source rows for a later run.
                break

        unfinished_types = [item for item in types if item not in completed_types]
        run.status = ("partial" if (run.failed or unfinished_types) else "completed")
        run.finished_at = _now()
        run.updated_at = run.finished_at
        details["completed_types"] = sorted(completed_types)
        details["recent_failures"] = failures[-20:]
        details["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        run.details = details
        db.commit()
    except Exception as exc:
        db.rollback()
        run = db.get(RAGIndexRun, run.id)
        if run is not None:
            run.status = "failed"
            run.last_error = f"{type(exc).__name__}: {exc}"[:1000]
            run.finished_at = _now()
            run.updated_at = run.finished_at
            db.commit()
        raise
    return {
        "run_id": run.id,
        "status": run.status,
        "provider": run.embedding_provider,
        "processed": run.processed,
        "indexed": run.indexed,
        "embedded": run.embedded,
        "skipped": run.skipped,
        "failed": run.failed,
        "cursor": run.cursor,
        "details": run.details,
    }


def health(db: Session) -> dict:
    try:
        total = int(db.scalar(select(func.count()).select_from(RAGRecord)) or 0)
    except Exception as exc:
        return {"status": "not_indexed", "documents": 0, "embedded": 0,
                "detail": f"rag_records unavailable: {type(exc).__name__}"}
    rows = db.execute(
        select(RAGRecord.record_type, func.count(),
               func.sum(case((RAGRecord.has_embedding.is_(True), 1), else_=0)))
        .group_by(RAGRecord.record_type)
    ).all()
    by_type = {record_type: {"documents": int(count or 0), "embedded": int(embedded or 0)}
               for record_type, count, embedded in rows}
    for record_type in RECORD_TYPES:
        by_type.setdefault(record_type, {"documents": 0, "embedded": 0})
    embedded = sum(item["embedded"] for item in by_type.values())
    providers = db.execute(
        select(RAGRecord.embedding_provider, func.count())
        .where(RAGRecord.embedding_provider.isnot(None))
        .group_by(RAGRecord.embedding_provider)
    ).all()
    last_run = db.scalar(select(RAGIndexRun).order_by(RAGIndexRun.started_at.desc()))
    missing = total - embedded
    complete = all(by_type[item]["documents"] > 0 for item in RECORD_TYPES)
    status = ("ok" if total and not missing and complete
              else ("partial" if total else "not_indexed"))
    return {
        "status": status,
        "documents": total,
        "embedded": embedded,
        "missing_embeddings": missing,
        "dimensions": EMBED_DIM,
        "record_types": by_type,
        "providers": {str(name): int(count) for name, count in providers},
        "last_run": ({
            "id": last_run.id, "status": last_run.status, "mode": last_run.mode,
            "processed": last_run.processed, "indexed": last_run.indexed,
            "failed": last_run.failed, "started_at": last_run.started_at.isoformat()
            if last_run.started_at else None, "finished_at": last_run.finished_at.isoformat()
            if last_run.finished_at else None,
        } if last_run else None),
        "detail": f"{embedded}/{total} records embedded · {EMBED_DIM} dims",
    }


# ---------------------------------------------------------------------------
# Retrieval
# ---------------------------------------------------------------------------


def _normalized_query(query: str) -> str:
    return _clean(query, 2000).lower()


def _expanded_query(query: str) -> str:
    lowered = _normalized_query(query)
    additions: list[str] = []
    for hindi, english in _ALIASES.items():
        if hindi in lowered:
            additions.extend(english)
    return f"{query} {' '.join(additions)}".strip()


def _terms(text_value: str) -> list[str]:
    terms = []
    for token in re.findall(r"[a-zA-Z0-9\u0900-\u097F]+", _normalized_query(text_value)):
        if len(token) >= 2 and token not in _STOPWORDS and token not in terms:
            terms.append(token)
    return terms[:12]


def infer_record_types(query: str) -> list[str]:
    """Small deterministic intent router; never used to answer, only to bound retrieval."""
    lowered = _normalized_query(query)
    selected: list[str] = []
    if any(term in lowered for term in GOVERNMENT_RATE_TERMS):
        selected.append("medical_rate")
    wants_hospital = any(term in lowered for term in HOSPITAL_TERMS)
    wants_provider = any(term in lowered for term in PROVIDER_TERMS)
    wants_price = any(term in lowered for term in PRICE_TERMS)
    if wants_hospital:
        selected.extend(["hospital", "provider"])
    elif wants_provider:
        selected.append("provider")
    if wants_price and "medical_rate" not in selected:
        selected.extend(["provider_price", "medical_rate"])
    if not selected:
        selected.append("knowledge_document")
    # Keep the classic knowledge path available for general health education even when a
    # structured record is the primary intent.
    if any(term in lowered for term in KNOWLEDGE_TERMS) and "knowledge_document" not in selected:
        selected.append("knowledge_document")
    return [item for item in dict.fromkeys(selected) if item in RECORD_TYPES]


def _alias_present(alias: str, lowered: str) -> bool:
    if len(alias) <= 3 and re.fullmatch(r"[a-z-]+", alias):
        return bool(re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", lowered))
    return alias in lowered


def _detect_city(query: str) -> str | None:
    lowered = _normalized_query(query)
    matches = [name for alias, name in _CITY_ALIASES.items() if _alias_present(alias, lowered)]
    return max(matches, key=len) if matches else None


def _detect_state(query: str) -> str | None:
    lowered = _normalized_query(query)
    matches = [name for alias, name in _STATE_ALIASES.items() if _alias_present(alias, lowered)]
    return max(matches, key=len) if matches else None


def _detect_service(query: str) -> str | None:
    lowered = _normalized_query(query)
    matches = [name for alias, name in _SERVICE_ALIASES.items() if _alias_present(alias, lowered)]
    return max(matches, key=len) if matches else None


def _filters(record_types: list[str], city: str | None, state: str | None,
             category: str | None, service: str | None,
             verification_status: str | None) -> list:
    conditions = [RAGRecord.record_type.in_(record_types)]
    if city:
        # CGHS/PM-JAY schedules are national; a Bhopal query must not hide them because
        # the rate record itself has no city column value.
        conditions.append(or_(RAGRecord.city.ilike(f"%{city}%"),
                              RAGRecord.record_type == "medical_rate"))
    if state:
        conditions.append(or_(RAGRecord.state.ilike(f"%{state}%"),
                              RAGRecord.record_type == "medical_rate"))
    if category:
        conditions.append(or_(RAGRecord.category.ilike(f"%{category}%"),
                              RAGRecord.searchable_text.ilike(f"%{category}%")))
    if service:
        conditions.append(or_(RAGRecord.service.ilike(f"%{service}%"),
                              RAGRecord.searchable_text.ilike(f"%{service}%")))
    if verification_status == "verified":
        conditions.append(~RAGRecord.verification_status.ilike("%unverified%"))
    elif verification_status:
        conditions.append(RAGRecord.verification_status == verification_status)
    return conditions


def _lexical_candidates(db: Session, conditions: list, query: str,
                        terms: list[str]) -> list[RAGRecord]:
    lowered = _normalized_query(query)
    clauses = []
    if len(lowered) >= 3:
        clauses.append(RAGRecord.searchable_text.ilike(f"%{lowered}%"))
    clauses.append(RAGRecord.source_pk.ilike(f"%{lowered}%"))
    for term in terms[:8]:
        clauses.append(RAGRecord.searchable_text.ilike(f"%{term}%"))
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        try:
            if _pg_fts_column(db):
                from sqlalchemy import literal_column
                clauses.append(literal_column("search_vector").op("@@")(
                    func.plainto_tsquery("simple", query)
                ))
            else:
                clauses.append(RAGRecord.searchable_text.op("@@")(
                    func.plainto_tsquery("simple", query)
                ))
        except Exception:
            pass
    stmt = select(RAGRecord).where(*conditions).where(or_(*clauses)).limit(CANDIDATE_LIMIT)
    return list(db.scalars(stmt).all())


def _vector_candidates(db: Session, conditions: list, query: str,
                       terms: list[str]) -> tuple[list[RAGRecord], str | None, str]:
    expanded = _expanded_query(query)
    query_vector, query_provider = embed_text(expanded)
    providers = {str(row[0]) for row in db.execute(
        select(RAGRecord.embedding_provider).where(
            RAGRecord.embedding_provider.isnot(None)
        ).distinct().limit(10)
    ).all() if row[0]}
    if not providers:
        return [], None, "none"
    if query_provider not in providers:
        # Do not compare vectors from different spaces; lexical/FTS still work.
        return [], query_provider, "provider_mismatch"
    # Portable fallback: bounded in-process cosine over JSON embeddings.
    rows = db.scalars(select(RAGRecord).where(*conditions).where(
        RAGRecord.has_embedding.is_(True), RAGRecord.embedding_provider == query_provider
    ).limit(JSON_CANDIDATE_LIMIT)).all()
    scored = []
    for row in rows:
        score = cosine(query_vector, list(row.embedding or []))
        if score > 0:
            scored.append((score, row))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [row for _, row in scored], query_provider, "in_process_cosine"


def _pg_vector_rows(db: Session, record_types: list[str], query_vector: list[float],
                    provider: str, city: str | None, state: str | None,
                    category: str | None, service: str | None,
                    verification_status: str | None) -> list[tuple[str, float]]:
    clauses = ["record_type IN :types", "embedding_vec IS NOT NULL",
               "has_embedding = TRUE", "embedding_provider = :provider"]
    params: dict = {"types": record_types, "provider": provider,
                    "qvec": json.dumps(query_vector), "limit": CANDIDATE_LIMIT}
    if city:
        clauses.append("city ILIKE :city")
        params["city"] = f"%{city}%"
    if state:
        clauses.append("state ILIKE :state")
        params["state"] = f"%{state}%"
    if category:
        clauses.append("(category ILIKE :category OR searchable_text ILIKE :category)")
        params["category"] = f"%{category}%"
    if service:
        clauses.append("(service ILIKE :service OR searchable_text ILIKE :service)")
        params["service"] = f"%{service}%"
    if verification_status == "verified":
        clauses.append("verification_status NOT ILIKE '%unverified%'")
    elif verification_status:
        clauses.append("verification_status = :verification_status")
        params["verification_status"] = verification_status
    stmt = text(
        "SELECT id, 1 - (embedding_vec <=> CAST(:qvec AS vector)) AS score "
        "FROM rag_records WHERE " + " AND ".join(clauses) +
        " ORDER BY embedding_vec <=> CAST(:qvec AS vector) LIMIT :limit"
    )
    from sqlalchemy import bindparam
    stmt = stmt.bindparams(bindparam("types", expanding=True))
    try:
        return [(str(row.id), float(row.score or 0.0))
                for row in db.execute(stmt, params).all()]
    except Exception as exc:
        logger.warning("pgvector query failed, using lexical results: %s", type(exc).__name__)
        return []


def _doc(row: RAGRecord, score: float, *, backend: str, vector_used: bool) -> dict:
    metadata = dict(row.record_metadata or {})
    if row.record_type == "hospital":
        title = f"Hospital: {metadata.get('name') or row.source_pk}"
        category = row.category or "hospital_directory"
    elif row.record_type == "medical_rate":
        title = (f"Government reference rate: {metadata.get('procedure_name')} "
                 f"({metadata.get('code')})")
        category = row.category or "medical_rate"
    elif row.record_type == "provider":
        title = f"Provider: {metadata.get('name') or row.source_pk}"
        category = row.category or "provider"
    elif row.record_type == "provider_price":
        title = (f"{metadata.get('label') or 'Provider-published price'}: "
                 f"{metadata.get('provider_name')} — {metadata.get('service_name')}")
        category = row.category or "provider_price"
    else:
        title = metadata.get("title") or f"Knowledge: {row.source_pk}"
        category = row.category or "knowledge"
    if row.record_type == "knowledge_document":
        retriever = "pgvector_cosine" if vector_used and backend == "pgvector" else (
            "in_process_cosine" if vector_used else "unified_lexical")
    else:
        retriever = "unified_hybrid"
    return {
        "title": title,
        "slug": metadata.get("slug") or row.id,
        "category": category,
        "content": row.searchable_text,
        "source_url": row.source_url,
        "source_note": row.source_description,
        "score": round(float(score), 4),
        "retriever": retriever,
        "record_id": row.id,
        "record_type": row.record_type,
        "source_table": row.source_table,
        "source_pk": row.source_pk,
        "verification_status": row.verification_status,
        "effective_date": metadata.get("effective_date"),
        "last_verified_at": metadata.get("last_verified_at") or metadata.get("retrieved_at"),
        "metadata": metadata,
    }


def retrieve(db: Session, query: str, *, language: str = "en",
             record_types: Iterable[str] | None = None, limit: int = DEFAULT_LIMIT,
             city: str | None = None, state: str | None = None,
             category: str | None = None, service: str | None = None,
             verification_status: str | None = None,
             min_score: float = DEFAULT_MIN_SCORE) -> dict:
    """Hybrid unified retrieval. At most 10 records are returned; never the whole table."""
    started = time.perf_counter()
    query = _clean(query, 2000)
    if not query:
        return {"retriever": "unified_hybrid", "documents": [], "records": [],
                "latency_ms": 0.0, "query": {}}
    types = _selected_types(record_types) if record_types else infer_record_types(query)
    try:
        if db.scalar(select(RAGRecord.id).limit(1)) is None:
            return {"retriever": "unavailable", "documents": [], "records": [],
                    "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                    "query": {"text": query, "record_types": types}}
    except Exception:
        db.rollback()
        return {"retriever": "unavailable", "documents": [], "records": [],
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                "query": {"text": query, "record_types": types}}
    limit = max(MIN_LIMIT, min(int(limit), MAX_LIMIT))
    city = city or _detect_city(query)
    state = state or _detect_state(query)
    service = service or _detect_service(query)
    if verification_status is None:
        lowered = _normalized_query(query)
        if "unverified" in lowered or "असत्यापित" in lowered:
            verification_status = "unverified"
        elif re.search(r"\bverified\b", lowered) or "सत्यापित" in lowered:
            verification_status = "verified"
    conditions = _filters(types, city, state, category, service, verification_status)
    terms = _terms(_expanded_query(query))
    lexical = _lexical_candidates(db, conditions, query, terms)
    backend = "in_process_cosine"
    vector_provider = None
    vector_used = False
    vector_rows: list[RAGRecord] = []
    vector_scores: dict[str, float] = {}
    try:
        query_vector, query_provider = embed_text(_expanded_query(query))
        vector_provider = query_provider
        if db.bind is not None and db.bind.dialect.name == "postgresql" and _pg_vector_column(db):
            backend = "pgvector"
            for record_id, score in _pg_vector_rows(
                db, types, query_vector, query_provider, city, state, category, service,
                verification_status,
            ):
                vector_scores[record_id] = score
            if vector_scores:
                vector_used = True
                ids = list(vector_scores)
                vector_rows = list(db.scalars(select(RAGRecord).where(
                    RAGRecord.id.in_(ids))).all())
        else:
            vector_rows, vector_provider, backend = _vector_candidates(
                db, conditions, query, terms
            )
            if vector_rows:
                vector_used = True
                for row in vector_rows:
                    vector_scores[row.id] = cosine(query_vector, list(row.embedding or []))
    except Exception as exc:
        logger.warning("vector retrieval unavailable: %s", type(exc).__name__)
        backend = "lexical_only"

    by_id: dict[str, RAGRecord] = {row.id: row for row in lexical}
    for row in vector_rows:
        by_id.setdefault(row.id, row)
    if not by_id:
        # Exact source-id or structured-only lookup is still useful (e.g. "CGHS CN001").
        fallback = db.scalars(select(RAGRecord).where(*conditions).limit(CANDIDATE_LIMIT)).all()
        by_id = {row.id: row for row in fallback}

    lowered = _normalized_query(query)
    phrase = lowered if len(lowered) >= 3 else ""
    scored: list[tuple[float, RAGRecord]] = []
    first_type = types[0]
    for row in by_id.values():
        text_lower = (row.searchable_text or "").lower()
        coverage = (sum(1 for term in terms if term in text_lower) / len(terms)) if terms else 0.0
        phrase_bonus = 0.22 if phrase and phrase in text_lower else 0.0
        exact_bonus = 0.0
        if row.source_pk.lower() == lowered or row.id.lower() == lowered:
            exact_bonus = 0.35
        elif phrase and phrase in text_lower:
            exact_bonus = 0.10
        lexical_score = min(1.0, coverage * 0.80 + phrase_bonus + exact_bonus)
        vector_score = max(0.0, vector_scores.get(row.id, 0.0))
        if vector_used and vector_score:
            score = 0.55 * vector_score + 0.35 * lexical_score + 0.10 * exact_bonus
        else:
            score = 0.72 * lexical_score + 0.28 * exact_bonus
        if row.record_type == first_type:
            score += 0.03
        if row.verification_status in {"verified_official_web", "verified_third_party",
                                       "verified_official_document", "curated_knowledge"}:
            score += 0.02
        if score >= min_score:
            scored.append((min(score, 1.0), row))
    scored.sort(key=lambda item: (item[0], item[1].record_type == first_type), reverse=True)
    selected = scored[:limit]
    docs = [_doc(row, score, backend=backend, vector_used=vector_used)
            for score, row in selected]
    latency = round((time.perf_counter() - started) * 1000, 1)
    return {
        "retriever": "unified_hybrid",
        "embedding_provider": vector_provider,
        "backend": backend,
        "vector_used": vector_used,
        "documents": docs,
        "records": docs,
        "latency_ms": latency,
        "query": {
            "text": query,
            "record_types": types,
            "city": city,
            "state": state,
            "category": category,
            "service": service,
            "verification_status": verification_status,
            "limit": limit,
        },
    }


def reference_rates(db: Session, query: str, *, limit: int = 5) -> list[dict]:
    """Government benchmark rows only, for a deterministic labelled answer."""
    result = retrieve(db, query, record_types=["medical_rate"], limit=max(5, min(limit, 10)),
                      min_score=0.08)
    return [record for record in result["records"]
            if record["record_type"] == "medical_rate"
            and ((record.get("metadata") or {}).get("is_government_reference")
                 or record.get("verification_status") == "government_reference_rate")]


def format_reference_rates(records: list[dict], language: str) -> str:
    if not records:
        return ""
    if language == "hi":
        lines = ["सरकारी संदर्भ दरें (CGHS/PM-JAY) — ये अस्पताल की पुष्टि कीमत नहीं, आधिकारिक "
                 "बेंचमार्क/पैकेज दरें हैं:"]
    elif language == "hinglish":
        lines = ["Government reference rates (CGHS/PM-JAY) — ye hospital ki confirmed price "
                 "nahi, official benchmark/package rates hain:"]
    else:
        lines = ["Government reference rates (CGHS/PM-JAY) — these are official benchmark/"
                 "package rates, not a confirmed price from a hospital:"]
    for record in records:
        meta = record.get("metadata") or {}
        amount = meta.get("amount")
        currency = meta.get("currency") or "INR"
        line = f"• {meta.get('procedure_name')} ({meta.get('code')}): {_money(amount, currency)}"
        if meta.get("unit"):
            line += f" / {meta['unit']}"
        line += f" — {meta.get('source_name')}"
        if meta.get("effective_date"):
            line += f", effective {meta['effective_date']}"
        if record.get("source_url"):
            line += f" ({record['source_url']})"
        lines.append(line)
    if language == "hi":
        lines.append("यह सरकारी संदर्भ दर है, किसी अस्पताल का अंतिम बिल नहीं। अस्पताल से लिखित "
                     "कोटेशन लें।")
    elif language == "hinglish":
        lines.append("Yeh government reference rate hai, kisi hospital ka final bill nahi. "
                     "Hospital se written quote lein.")
    else:
        lines.append("These are government reference rates, not a hospital's final bill. "
                     "Ask the hospital for a written quotation.")
    return "\n".join(lines)


def migrate(db: Session) -> dict:
    """Apply the additive SQL migration on PostgreSQL; create portable tables on SQLite."""
    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        Base.metadata.create_all(bind=bind, tables=[RAGRecord.__table__, RAGIndexRun.__table__])
        return {"status": "ok", "backend": "sqlite", "detail": "portable tables created"}
    path = Path(__file__).resolve().parents[3] / "infra" / "db" / "migrations" / \
        "2026-12-20_unified_rag.sql"
    sql = path.read_text()
    with bind.begin() as conn:
        conn.exec_driver_sql(sql)
    return {"status": "ok", "backend": "postgresql", "migration": str(path)}
