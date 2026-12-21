"""SQLAlchemy models.

Portable between SQLite (local dev) and PostgreSQL (production). Geospatial and vector
columns are added by the PostgreSQL migration as optional enhancements; the application
works without PostGIS/pgvector by falling back to Haversine distance and in-Python
cosine similarity.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20), default="patient", index=True)
    preferred_language: Mapped[str] = mapped_column(String(10), default="en")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    health_profile: Mapped[HealthProfile | None] = relationship(back_populates="user", uselist=False)


class HealthProfile(Base):
    __tablename__ = "health_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    date_of_birth: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sex: Mapped[str | None] = mapped_column(String(20), nullable=True)
    blood_group: Mapped[str | None] = mapped_column(String(8), nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    allergies: Mapped[str | None] = mapped_column(Text, nullable=True)
    conditions: Mapped[str | None] = mapped_column(Text, nullable=True)
    medications: Mapped[str | None] = mapped_column(Text, nullable=True)
    emergency_contact_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="health_profile")


class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    consent_type: Mapped[str] = mapped_column(String(60))  # ai_processing | report_analysis | data_sharing
    granted: Mapped[bool] = mapped_column(Boolean, default=False)
    policy_version: Mapped[str] = mapped_column(String(20), default="2026-12")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Provider(Base):
    __tablename__ = "providers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    provider_type: Mapped[str] = mapped_column(String(40), index=True)
    category: Mapped[str] = mapped_column(String(40), index=True)
    branch: Mapped[str | None] = mapped_column(String(120), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    locality: Mapped[str | None] = mapped_column(String(80), index=True, nullable=True)
    city: Mapped[str] = mapped_column(String(80), default="Bhopal", index=True)
    state: Mapped[str] = mapped_column(String(80), default="Madhya Pradesh")
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    geo_precision: Mapped[str] = mapped_column(String(40), default="unknown")
    listing_status: Mapped[str] = mapped_column(String(50), default="active")
    services_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    retrieved_at: Mapped[str | None] = mapped_column(String(10), nullable=True)
    emergency_capability: Mapped[str] = mapped_column(String(40), default="unknown")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    prices: Mapped[list[PricingRecord]] = relationship(back_populates="provider")


class Service(Base):
    __tablename__ = "services"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    key: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    body_part: Mapped[str] = mapped_column(String(60), index=True)
    protocol: Mapped[str] = mapped_column(String(40))
    contrast: Mapped[bool] = mapped_column(Boolean, default=False)
    department: Mapped[str | None] = mapped_column(String(80), nullable=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)

    prices: Mapped[list[PricingRecord]] = relationship(back_populates="service")


class PricingSource(Base):
    __tablename__ = "pricing_sources"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # human readable slug
    publisher: Mapped[str] = mapped_column(String(160))
    title: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(40), index=True)
    retrieved_at: Mapped[str] = mapped_column(String(10))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class PricingRecord(Base):
    __tablename__ = "pricing_records"
    __table_args__ = (
        UniqueConstraint("provider_id", "service_id", "source_id", name="uq_price_provider_service_source"),
        Index("ix_pricing_service_verification", "service_id", "verification_status"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=_uuid)
    provider_id: Mapped[str] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"), index=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    service_name_raw: Mapped[str] = mapped_column(String(200))
    service_category: Mapped[str] = mapped_column(String(30), index=True)
    standard_price: Mapped[float] = mapped_column(Float)
    discounted_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    room_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    price_nature: Mapped[str] = mapped_column(String(40), default="published_price_list")
    source_id: Mapped[str] = mapped_column(ForeignKey("pricing_sources.id"))
    source_url: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(40), index=True)
    verification_status: Mapped[str] = mapped_column(String(40), default="unverified_third_party", index=True)
    confidence: Mapped[str] = mapped_column(String(10), default="low")
    collected_at: Mapped[str] = mapped_column(String(10))
    last_verified_at: Mapped[str] = mapped_column(String(10))
    valid_until: Mapped[str | None] = mapped_column(String(10), nullable=True)
    match_method: Mapped[str] = mapped_column(String(40), default="exact_alias")
    inclusions: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    provider: Mapped[Provider] = relationship(back_populates="prices")
    service: Mapped[Service] = relationship(back_populates="prices")


class PriceVerification(Base):
    __tablename__ = "price_verifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    pricing_record_id: Mapped[str] = mapped_column(ForeignKey("pricing_records.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(40))
    previous_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    new_status: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PriceQuote(Base):
    """Provider-authorised quotation captured by an administrator (or provider onboarding)."""

    __tablename__ = "price_quotes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    provider_id: Mapped[str] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"), index=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    inclusions: Mapped[str | None] = mapped_column(Text, nullable=True)
    exclusions: Mapped[str | None] = mapped_column(Text, nullable=True)
    valid_until: Mapped[str | None] = mapped_column(String(10), nullable=True)
    contact_person: Mapped[str | None] = mapped_column(String(120), nullable=True)
    evidence_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="submitted")
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(80), index=True)
    version: Mapped[str] = mapped_column(String(40))
    algorithm: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(40))  # insufficient_data | baseline_only | trained
    dataset_version: Mapped[str] = mapped_column(String(60))
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    artifact_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class CostPrediction(Base):
    __tablename__ = "cost_predictions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    service_key: Mapped[str] = mapped_column(String(80), index=True)
    request: Mapped[dict] = mapped_column(JSON, default=dict)
    response: Mapped[dict] = mapped_column(JSON, default=dict)
    engine: Mapped[str] = mapped_column(String(60))
    model_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    service_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class HealthcarePlan(Base):
    __tablename__ = "healthcare_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    budget: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(20), default="active")
    start_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    end_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    items: Mapped[list[HealthcarePlanItem]] = relationship(back_populates="plan", cascade="all, delete-orphan")


class HealthcarePlanItem(Base):
    __tablename__ = "healthcare_plan_items"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    plan_id: Mapped[str] = mapped_column(ForeignKey("healthcare_plans.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30), default="test")
    title: Mapped[str] = mapped_column(String(200))
    service_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    due_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    estimated_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="planned")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    plan: Mapped[HealthcarePlan] = relationship(back_populates="items")


class MedicalReport(Base):
    __tablename__ = "medical_reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    storage_key: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(30), default="uploaded")
    ocr_engine: Mapped[str | None] = mapped_column(String(60), nullable=True)
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReportFile(Base):
    """The uploaded bytes, kept in PostgreSQL so a Render restart cannot orphan a report.

    Render's free web service has an ephemeral disk. The medical_reports row lives in Neon,
    but a file written under storage_dir disappears on redeploy/restart. Keeping the bytes in
    a separate table (created by init_db; no ALTER of an existing table) makes the report,
    extraction and download survive those restarts.
    """

    __tablename__ = "report_files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    report_id: Mapped[str] = mapped_column(
        ForeignKey("medical_reports.id", ondelete="CASCADE"), unique=True, index=True
    )
    data: Mapped[bytes] = mapped_column(LargeBinary)
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReportExtraction(Base):
    __tablename__ = "report_extractions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    report_id: Mapped[str] = mapped_column(ForeignKey("medical_reports.id", ondelete="CASCADE"), index=True)
    extracted: Mapped[dict] = mapped_column(JSON, default=dict)
    summary_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_hi: Mapped[str | None] = mapped_column(Text, nullable=True)
    flags: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AIConversation(Base):
    __tablename__ = "ai_conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    language: Mapped[str] = mapped_column(String(10), default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    messages: Mapped[list[AIMessage]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class AIMessage(Base):
    __tablename__ = "ai_messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("ai_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    safety_flags: Mapped[list] = mapped_column(JSON, default=list)
    engine: Mapped[str] = mapped_column(String(60), default="gemini")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation: Mapped[AIConversation] = relationship(back_populates="messages")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    title: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(60), index=True)
    language: Mapped[str] = mapped_column(String(10), default="en")
    content: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)
    embedded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30), default="reminder")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserExpense(Base):
    __tablename__ = "user_expenses"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_item_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    category: Mapped[str] = mapped_column(String(40), default="diagnostics")
    label: Mapped[str] = mapped_column(String(200))
    amount: Mapped[float] = mapped_column(Float)
    kind: Mapped[str] = mapped_column(String(20), default="actual")  # estimated | actual
    incurred_on: Mapped[str | None] = mapped_column(String(10), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FamilyLink(Base):
    """A one-directional, permissioned read link between two patient accounts.

    The owner (``owner_id``) grants the member (``member_id``) read access to their reports,
    plans and/or appointments. The member never gains write access: shared views are resolved
    through this table and every write endpoint keeps scoping to ``user_id == current user``.
    """

    __tablename__ = "family_links"
    __table_args__ = (
        UniqueConstraint("owner_id", "member_id", name="uq_family_link_pair"),
        Index("ix_family_link_owner", "owner_id"),
        Index("ix_family_link_member", "member_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    member_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    can_view_reports: Mapped[bool] = mapped_column(Boolean, default=True)
    can_view_plans: Mapped[bool] = mapped_column(Boolean, default=True)
    can_view_appointments: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FamilyInvite(Base):
    """A single-use, 7-day invitation.

    Only a SHA-256 digest of the invitation token is stored, so a database read cannot replay an
    invitation. The plaintext token exists once, in the response that created it.
    """

    __tablename__ = "family_invites"
    __table_args__ = (Index("ix_family_invite_owner_email", "owner_id", "email"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    actor_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity: Mapped[str | None] = mapped_column(String(60), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kind: Mapped[str] = mapped_column(String(40), default="general")  # general | ai_answer | provider_price
    reference_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Hospital(Base):
    """All-India hospital directory row, kept separate from curated Bhopal providers.

    ``providers`` powers discovery and price comparison for Bhopal and must stay curated.
    This table is the raw-but-clean national directory: every row keeps its source, external id
    and coordinates. No price is attached here.
    """

    __tablename__ = "hospitals"
    __table_args__ = (
        Index("ix_hospitals_city_state", "city", "state"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    external_id: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(240), index=True)
    hospital_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    care_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ownership: Mapped[str | None] = mapped_column(String(80), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), index=True, nullable=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(120), index=True, nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(80), nullable=True)
    emergency_phone: Mapped[str | None] = mapped_column(String(80), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    website: Mapped[str | None] = mapped_column(Text, nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    geo_precision: Mapped[str] = mapped_column(String(40), default="unknown")
    specialties: Mapped[list] = mapped_column(JSON, default=list)
    facilities: Mapped[list] = mapped_column(JSON, default=list)
    accreditation: Mapped[str | None] = mapped_column(String(160), nullable=True)
    beds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    established_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_name: Mapped[str] = mapped_column(String(160), index=True)
    source_url: Mapped[str] = mapped_column(Text)
    source_retrieved_at: Mapped[str] = mapped_column(String(10))
    verification_status: Mapped[str] = mapped_column(String(50), default="unverified_directory")
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 onupdate=utcnow)


class MedicalRate(Base):
    """Normalised CGHS / PM-JAY / provider-published medical rate.

    ``base_amount`` is the published schedule amount (CGHS: NABH semi-private Tier I; PM-JAY:
    national package amount). ``amount`` is the Bhopal default: Tier Y, NABH, semi-private,
    with the official multipliers recorded separately. Cache entries hold the other combinations.
    Every row is indicative and keeps its source URL.
    """

    __tablename__ = "medical_rates"
    __table_args__ = (
        UniqueConstraint("source_name", "code", "procedure_name", name="uq_medical_rate_source_code_name"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=_uuid)
    source_name: Mapped[str] = mapped_column(String(160), index=True)
    source_url: Mapped[str] = mapped_column(Text)
    code: Mapped[str] = mapped_column(String(60))
    procedure_name: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(30), index=True)
    specialty: Mapped[str | None] = mapped_column(String(160), nullable=True)
    base_amount: Mapped[float] = mapped_column(Float)
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    unit: Mapped[str | None] = mapped_column(String(60), nullable=True)
    city_tier: Mapped[str] = mapped_column(String(1), default="Y")
    accreditation: Mapped[str] = mapped_column(String(30), default="nabh")
    ward: Mapped[str] = mapped_column(String(20), default="semi_private")
    tier_multiplier: Mapped[float] = mapped_column(Float, default=0.90)
    accreditation_multiplier: Mapped[float] = mapped_column(Float, default=1.0)
    ward_multiplier: Mapped[float] = mapped_column(Float, default=1.0)
    multiplier_policy: Mapped[str] = mapped_column(String(80), default="cghs_2025_reference")
    source_amounts: Mapped[dict] = mapped_column(JSON, default=dict)
    inclusions: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_indicative: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 onupdate=utcnow)


class RAGRecord(Base):
    """Unified, additive retrieval index over the five healthcare datasets.

    Relational tables remain the source of truth. Each row is a stable snapshot of one
    source record (hospital, medical rate, provider, provider price or knowledge document)
    with searchable text, an optional 768-dim embedding and enough structured metadata for
    filtered retrieval. On PostgreSQL the SQL migration adds ``embedding_vec vector(768)``
    and a generated ``search_vector tsvector`` column; the portable ``embedding`` JSON and
    ``searchable_text`` columns keep SQLite/local development working without pgvector.
    """

    __tablename__ = "rag_records"
    __table_args__ = (
        UniqueConstraint("record_type", "source_table", "source_pk",
                         name="uq_rag_records_type_source"),
        Index("ix_rag_records_type_city", "record_type", "city"),
        Index("ix_rag_records_type_state", "record_type", "state"),
        Index("ix_rag_records_type_category", "record_type", "category"),
        Index("ix_rag_records_type_verification", "record_type", "verification_status"),
        Index("ix_rag_records_content_hash", "content_hash"),
    )

    # Stable, human-readable identifier: "<record_type>:<source_primary_key>".
    id: Mapped[str] = mapped_column(String(300), primary_key=True)
    record_type: Mapped[str] = mapped_column(String(40), index=True)
    source_table: Mapped[str] = mapped_column(String(80))
    source_pk: Mapped[str] = mapped_column(String(200))
    searchable_text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    embedding_provider: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    embedding_dimensions: Mapped[int] = mapped_column(Integer, default=768)
    has_embedding: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    record_metadata: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    state: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    service: Mapped[str | None] = mapped_column(String(240), nullable=True, index=True)
    verification_status: Mapped[str | None] = mapped_column(String(60), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 onupdate=utcnow)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RAGIndexRun(Base):
    """Checkpoint for one idempotent, resumable unified-index run."""

    __tablename__ = "rag_index_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    mode: Mapped[str] = mapped_column(String(30), default="incremental")
    record_types: Mapped[str] = mapped_column(String(300), default="all")
    embedding_provider: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="running", index=True)
    cursor: Mapped[str | None] = mapped_column(String(300), nullable=True)
    current_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    total: Mapped[int] = mapped_column(Integer, default=0)
    processed: Mapped[int] = mapped_column(Integer, default=0)
    indexed: Mapped[int] = mapped_column(Integer, default=0)
    embedded: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 onupdate=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
