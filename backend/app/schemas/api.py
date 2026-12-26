from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------------------------------------------------------- auth
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    preferred_language: Literal["en", "hi", "hinglish"] = "en"
    consent_ai_processing: bool = False
    consent_terms: bool = True

    @field_validator("password")
    @classmethod
    def strong_enough(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes")
        if value.isdigit() or value.isalpha():
            raise ValueError("Use at least one letter and one number")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(ORMModel):
    id: str
    email: EmailStr
    full_name: str
    phone: str | None
    role: str
    preferred_language: str
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserOut
    tokens: TokenPair


# ---------------------------------------------------------------------------- users
class HealthProfileIn(BaseModel):
    date_of_birth: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    sex: str | None = None
    blood_group: str | None = None
    height_cm: float | None = Field(default=None, ge=30, le=250)
    weight_kg: float | None = Field(default=None, ge=2, le=400)
    allergies: str | None = None
    conditions: str | None = None
    medications: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None


class HealthProfileOut(HealthProfileIn, ORMModel):
    updated_at: datetime


class ConsentIn(BaseModel):
    consent_type: Literal["ai_processing", "report_analysis", "data_sharing", "analytics", "terms"]
    granted: bool
    policy_version: str | None = Field(default=None, max_length=24)


# ---------------------------------------------------------------------------- costs
class CostEstimateRequest(BaseModel):
    city: str = "Bhopal"
    service_key: str | None = None
    query: str | None = None
    test_type: str | None = None
    body_part: str | None = None
    protocol: str | None = None
    contrast: bool | None = None
    hospital_category: str | None = None
    room_category: str | None = None
    include_third_party: bool = True
    currency: Literal["INR"] = "INR"


class ServiceOut(ORMModel):
    id: str
    key: str
    category: str
    name: str
    body_part: str
    protocol: str
    contrast: bool
    department: str | None


class StateCount(BaseModel):
    state: str
    hospitals: int


class SpecialityCount(BaseModel):
    speciality: str
    facilities: int


class CatalogResponse(BaseModel):
    categories: list[str]
    services: list[ServiceOut]
    locations: list[str]
    currency: str = "INR"
    dataset_version: str
    notes: list[str]
    states: list[StateCount] = []
    specialities: list[SpecialityCount] = []
    benchmark_states_note: str | None = None


class ProviderPriceOut(BaseModel):
    provider_id: str
    provider_slug: str
    provider_name: str
    provider_type: str
    provider_category: str
    locality: str | None
    address: str | None
    phone: str | None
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


class CostEstimateResponse(BaseModel):
    status: str
    service: dict | None = None
    city: str | None = None
    currency: str | None = None
    estimate: dict | None = None
    confidence: str | None = None
    confidence_level: str | None = None
    confidence_score: float | None = None
    confidence_basis: list[str] = []
    providers_compared: int | None = None
    official_price_count: int | None = None
    third_party_price_count: int | None = None
    providers: list[ProviderPriceOut] = []
    comparability_warnings: list[str] = []
    data_source: str | None = None
    last_updated: str | None = None
    disclaimer: str | None = None
    requested: dict | None = None
    insufficient_data_reason: str | None = None
    available_provider_prices: list[ProviderPriceOut] | None = None
    message: str | None = None
    model: dict | None = None
    engine: str | None = None
    ml_prediction: dict | None = None
    city_scope: dict | None = None


class CompareRequest(BaseModel):
    provider_ids: list[str] = Field(min_length=2, max_length=4)
    service_key: str
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    locality: str | None = None


# ------------------------------------------------------------------------ assistant
class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: Literal["en", "hi", "hinglish"] | None = None
    conversation_id: str | None = None
    # Regenerate the previous answer in place: the duplicate user turn is not stored and the
    # last assistant message is replaced. Default keeps the existing contract unchanged.
    regenerate: bool = False
    # Ask for a short, speakable answer. Additive; normal text chat is unchanged.
    voice_mode: bool = False


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    answer: str
    sources: list[dict]
    # Facility cards (name, amount, phone, Google Maps directions) for cost answers.
    cards: list[dict] = []
    safety_flags: list[str]
    engine: str
    language: str
    disclaimer: str


class AssistantFeedbackIn(BaseModel):
    message_id: str | None = None
    rating: int | None = Field(default=None, ge=1, le=5)
    message: str = Field(min_length=3, max_length=1000)


# ---------------------------------------------------------------------------- voice
class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    language: Literal["hi", "en", "hinglish"] = "hi"


# --------------------------------------------------------------------------- plans
class PlanIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    budget: float | None = Field(default=None, ge=0, le=10_000_000)
    start_date: str | None = None
    end_date: str | None = None


class PlanItemIn(BaseModel):
    kind: Literal["test", "appointment", "procedure", "medicine", "follow_up"] = "test"
    title: str = Field(min_length=2, max_length=200)
    service_id: str | None = None
    provider_id: str | None = None
    due_date: str | None = None
    estimated_cost: float | None = Field(default=None, ge=0)
    actual_cost: float | None = Field(default=None, ge=0)
    status: Literal["planned", "booked", "completed", "skipped"] = "planned"
    notes: str | None = None


class PlanItemOut(PlanItemIn, ORMModel):
    id: str
    plan_id: str


class PlanOut(ORMModel):
    id: str
    title: str
    description: str | None
    budget: float | None
    currency: str
    status: str
    start_date: str | None
    end_date: str | None
    created_at: datetime
    items: list[PlanItemOut] = []
    totals: dict | None = None


# --------------------------------------------------------------------- appointments
class AppointmentIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    scheduled_for: datetime
    provider_id: str | None = None
    service_id: str | None = None
    notes: str | None = None
    estimated_cost: float | None = Field(default=None, ge=0)
    reminder_at: datetime | None = None

    @field_validator("scheduled_for")
    @classmethod
    def scheduled_in_future(cls, value: datetime) -> datetime:
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        if moment <= datetime.now(timezone.utc):
            raise ValueError("Appointment date and time must be in the future")
        return value


class AppointmentUpdate(BaseModel):
    title: str | None = None
    scheduled_for: datetime | None = None
    status: Literal["scheduled", "completed", "cancelled", "rescheduled"] | None = None
    notes: str | None = None
    actual_cost: float | None = Field(default=None, ge=0)
    reminder_at: datetime | None = None

    @field_validator("scheduled_for")
    @classmethod
    def rescheduled_in_future(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return value
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        if moment <= datetime.now(timezone.utc):
            raise ValueError("Appointment date and time must be in the future")
        return value


class AppointmentOut(ORMModel):
    id: str
    title: str
    scheduled_for: datetime
    status: str
    notes: str | None
    provider_id: str | None
    service_id: str | None
    estimated_cost: float | None
    actual_cost: float | None


# ------------------------------------------------------------------------- expenses
class ExpenseIn(BaseModel):
    label: str = Field(min_length=2, max_length=200)
    amount: float = Field(gt=0, le=10_000_000)
    category: str = "diagnostics"
    kind: Literal["estimated", "actual"] = "actual"
    incurred_on: str | None = None
    plan_item_id: str | None = None
    notes: str | None = None


class ExpenseOut(ExpenseIn, ORMModel):
    id: str
    created_at: datetime


# ---------------------------------------------------------------------------- admin
class PricingRecordIn(BaseModel):
    provider_slug: str
    service_key: str
    service_name_raw: str = Field(min_length=2, max_length=200)
    standard_price: float = Field(gt=0, le=10_000_000)
    discounted_price: float | None = Field(default=None, gt=0, le=10_000_000)
    source_url: str
    source_id: str | None = None
    source_type: Literal["official_website", "third_party_directory", "government_rate_list",
                         "provider_quotation", "cghs", "pmjay", "manual_entry"] = "manual_entry"
    verification_status: Literal["lead_unverified", "unverified_third_party",
                                 "provider_published_indicative", "verified_official_web",
                                 "admin_verified", "verified_quotation", "expired"] = "lead_unverified"
    confidence: Literal["low", "medium", "high"] = "low"
    valid_until: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    room_category: str | None = None
    inclusions: str | None = None
    notes: str | None = None
    last_verified_at: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class PricingRecordUpdate(BaseModel):
    standard_price: float | None = Field(default=None, gt=0, le=10_000_000)
    discounted_price: float | None = Field(default=None, gt=0, le=10_000_000)
    verification_status: Literal[
        "lead_unverified",
        "unverified_third_party",
        "provider_published_indicative",
        "verified_official_web",
        "admin_verified",
        "verified_quotation",
        "expired",
    ] | None = None
    confidence: Literal["low", "medium", "high"] | None = None
    source_url: str | None = None
    valid_until: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: str | None = None
    last_verified_at: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class VerifyRequest(BaseModel):
    action: Literal["verify", "reject", "expire", "reopen"]
    comment: str | None = Field(default=None, max_length=1000)


class QuoteIn(BaseModel):
    provider_slug: str
    service_key: str
    amount: float = Field(gt=0, le=10_000_000)
    inclusions: str | None = None
    exclusions: str | None = None
    valid_until: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    contact_person: str | None = None
    evidence_url: str | None = None


class FeedbackOut(ORMModel):
    id: str
    kind: str
    message: str
    rating: int | None
    status: str
    created_at: datetime


class ReportSummaryRequest(BaseModel):
    language: Literal["en", "hi"] = "en"


class ManualExtractionRequest(BaseModel):
    text: str = Field(min_length=3, max_length=20000)
    language: Literal["en", "hi"] = "en"


# --------------------------------------------------------------------------- family
class FamilyPermissions(BaseModel):
    can_view_reports: bool
    can_view_plans: bool
    can_view_appointments: bool


class FamilyMemberOut(ORMModel):
    """A family member as the *owner* sees them, or an owner as a *member* sees them."""

    link_id: str
    user_id: str
    full_name: str
    email: EmailStr
    can_view_reports: bool
    can_view_plans: bool
    can_view_appointments: bool
    since: datetime


class FamilyOverviewOut(BaseModel):
    members: list[FamilyMemberOut]
    shared_with_me: list[FamilyMemberOut]


class PendingInviteOut(BaseModel):
    id: str
    email: EmailStr
    created_at: datetime
    expires_at: datetime
    expired: bool
    accepted: bool


class FamilyInviteIn(BaseModel):
    email: EmailStr


class FamilyInviteCreated(BaseModel):
    invite_id: str
    email: EmailStr
    # Returned exactly once, in this response. Only a SHA-256 digest is stored server-side.
    token: str
    invite_path: str
    expires_at: datetime
    note: str = (
        "This link is shown once. It expires in 7 days and can be used a single time. "
        "PulseLine cannot show it again."
    )


class FamilyInviteAccept(BaseModel):
    token: str = Field(min_length=16, max_length=200)
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def strong_enough(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if value.isdigit() or value.isalpha():
            raise ValueError("Use at least one letter and one number")
        return value


class FamilyAcceptOut(BaseModel):
    """``tokens`` is present only when the acceptance created a new account."""

    status: Literal["linked", "created"]
    user: UserOut
    owner: UserOut
    permissions: FamilyPermissions
    tokens: TokenPair | None = None


class SharedOwnerOut(BaseModel):
    user_id: str
    full_name: str
    permissions: FamilyPermissions
    since: datetime
