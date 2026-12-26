"""Load the attributable Bhopal dataset into the database.

Idempotent: running it twice will not duplicate providers, services, sources or prices.
Starter/demo accounts are created only when SEED_DEMO_ACCOUNTS is "true" (tests set it; production default is off).
"""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.config import DATA_DIR
from app.core.database import SessionLocal, init_db
from app.core.security import hash_password
from app.models import (
    PricingRecord,
    PricingSource,
    Provider,
    Service,
    User,
)
from app.services.pricing_service import normalize_text
from app.services.rag_service import seed_knowledge

SEED_DIR = Path(DATA_DIR) / "seed"


def _load(name: str) -> dict:
    return json.loads((SEED_DIR / name).read_text())


def seed_all(verbose: bool = True) -> dict:
    init_db()
    db = SessionLocal()
    created = {"providers": 0, "services": 0, "sources": 0, "prices": 0, "users": 0, "knowledge": 0}
    try:
        provider_data = _load("providers.json")
        for item in provider_data["providers"]:
            existing = db.scalar(select(Provider).where(Provider.slug == item["slug"]))
            emergency = "unknown"
            if item["listing_status"] == "emergency_directory_unverified":
                emergency = "public_tertiary_unverified"
            if existing:
                continue
            db.add(Provider(
                slug=item["slug"], name=item["name"], provider_type=item["provider_type"],
                category=item["category"], branch=item.get("branch"), address=item.get("address"),
                locality=item.get("locality"), city=item.get("city", "Bhopal"),
                state=item.get("state", "Madhya Pradesh"), phone=item.get("phone"),
                website=item.get("website"), lat=item.get("lat"), lon=item.get("lon"),
                geo_precision=item.get("geo_precision", "unknown"),
                listing_status=item["listing_status"], services_summary=item.get("services_summary"),
                notes=item.get("notes"), source_url=item.get("source_url"),
                retrieved_at=item.get("retrieved_at"), emergency_capability=emergency,
            ))
            created["providers"] += 1
        db.commit()

        catalog = _load("service_catalog.json")
        for item in catalog["services"]:
            if db.scalar(select(Service).where(Service.key == item["key"])):
                continue
            db.add(Service(key=item["key"], category=item["category"], name=item["name"],
                           body_part=item["body_part"], protocol=item["protocol"],
                           contrast=item["contrast"], department=item.get("department"),
                           aliases=item.get("aliases", [])))
            created["services"] += 1
        db.commit()

        sources = _load("research_sources.json")["sources"]
        for item in sources:
            if db.get(PricingSource, item["id"]):
                continue
            db.add(PricingSource(id=item["id"], publisher=item["publisher"], title=item["title"],
                                 url=item["url"], source_type=item["source_type"],
                                 retrieved_at=item["retrieved_at"], notes=item.get("notes")))
            created["sources"] += 1
        db.commit()

        providers = {p.slug: p for p in db.scalars(select(Provider)).all()}
        services = {s.key: s for s in db.scalars(select(Service)).all()}
        for item in _load("pricing_records.json")["records"]:
            provider = providers[item["provider_slug"]]
            service = services[item["service_key"]]
            existing = db.scalar(select(PricingRecord).where(
                PricingRecord.provider_id == provider.id,
                PricingRecord.service_id == service.id,
                PricingRecord.source_id == item["source_id"],
            ))
            if existing:
                continue
            db.add(PricingRecord(
                provider_id=provider.id, service_id=service.id,
                service_name_raw=item["service_name_raw"], service_category=service.category,
                standard_price=item["standard_price"], discounted_price=item.get("discounted_price"),
                currency=item.get("currency", "INR"), room_category=item.get("room_category"),
                price_nature=item.get("price_nature", "published_price_list"),
                source_id=item["source_id"], source_url=item["source_url"],
                source_type=item["source_type"], verification_status=item["verification_status"],
                confidence=item["confidence"], collected_at=item["collected_at"],
                last_verified_at=item["last_verified_at"], valid_until=item.get("valid_until"),
                match_method=item.get("match_method", "exact_alias"),
                inclusions=item.get("inclusions"), notes=item.get("notes"),
            ))
            created["prices"] += 1
        db.commit()

        created["knowledge"] = seed_knowledge(db)

        if os.environ.get("SEED_DEMO_ACCOUNTS", "false").lower() == "true":
            if os.environ.get("ENVIRONMENT", "development").lower() == "production":
                raise RuntimeError("SEED_DEMO_ACCOUNTS must not be enabled in production.")
            demo = [
                (os.environ.get("SEED_ADMIN_EMAIL", "admin@pulseline.in").lower(),
                 os.environ.get("SEED_ADMIN_PASSWORD", "Admin@12345"), "PulseLine Administrator", "admin"),
                (os.environ.get("SEED_PATIENT_EMAIL", "patient@pulseline.in").lower(),
                 os.environ.get("SEED_PATIENT_PASSWORD", "Patient@12345"), "Demo Patient", "patient"),
            ]
            for email, password, name, role in demo:
                if db.scalar(select(User).where(User.email == email)):
                    continue
                db.add(User(email=email, password_hash=hash_password(password), full_name=name, role=role))
                created["users"] += 1
            db.commit()

        if verbose:
            print(f"[seed] {date.today().isoformat()} {created}")
        return created
    finally:
        db.close()


if __name__ == "__main__":
    seed_all()
