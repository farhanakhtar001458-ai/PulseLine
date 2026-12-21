"""City-scoped pricing and promotion of reviewed document rows.

The rule these tests protect: a Nagpur government tariff must never change a Bhopal range, and a
document row must never be able to claim a verified tier or overwrite an existing price.
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import delete, func, select

from app.models import PricingRecord, PricingSource, Provider, Service
from app.scripts import import_staged_prices as promoter
from app.services import pricing_service
from app.services.pricing_document_service import build_report

NAGPUR_SLUG = "test-nagpur-gmc"
SOURCE_ID = "test-nagpur-guide"


@pytest.fixture(scope="module", autouse=True)
def seeded(client):
    return client


@pytest.fixture(scope="module")
def nagpur_records(db):
    service = db.scalar(select(Service).where(Service.key == "ct_brain_plain"))
    provider = Provider(
        slug=NAGPUR_SLUG,
        name="Test Government Medical College, Nagpur",
        provider_type="hospital",
        category="government_tertiary",
        city="Nagpur",
        state="Maharashtra",
        listing_status="active",
    )
    source = PricingSource(
        id=SOURCE_ID,
        publisher="Test guide",
        title="Test tariff",
        url="https://example.org/test-tariff",
        source_type="third_party_compilation",
        retrieved_at="2026-12-21",
    )
    db.add_all([provider, source])
    db.flush()
    db.add(PricingRecord(
        provider_id=provider.id,
        service_id=service.id,
        service_name_raw="CT head (plain)",
        service_category=service.category,
        standard_price=350.0,
        currency="INR",
        price_nature="published_price_list",
        source_id=SOURCE_ID,
        source_url="https://example.org/test-tariff",
        source_type="third_party_compilation",
        verification_status="unverified_third_party",
        confidence="low",
        collected_at="2026-12-21",
        last_verified_at="2026-12-21",
        match_method="document_intake",
    ))
    db.commit()
    yield
    db.execute(delete(PricingRecord).where(PricingRecord.source_id == SOURCE_ID))
    db.execute(delete(PricingSource).where(PricingSource.id == SOURCE_ID))
    db.execute(delete(Provider).where(Provider.slug == NAGPUR_SLUG))
    db.commit()


def test_bhopal_range_is_unchanged_by_a_nagpur_tariff(db, nagpur_records):
    bhopal = pricing_service.estimate(db, {"service_key": "ct_brain_plain", "city": "Bhopal"})
    assert bhopal["status"] == "ok"
    assert bhopal["estimate"]["minimum"] == 1704.0
    assert bhopal["city_scope"]["requested"] == "Bhopal"
    assert bhopal["city_scope"]["matched_providers"] == 5
    assert bhopal["city_scope"]["excluded_other_cities"] >= 1
    assert all(p["city"] is None or p["city"] == "Bhopal" for p in bhopal["providers"] if "city" in p)
    assert all(p["price"] >= 1000 for p in bhopal["providers"])


def test_nagpur_sees_only_its_own_single_price(db, nagpur_records):
    nagpur = pricing_service.estimate(db, {"service_key": "ct_brain_plain", "city": "Nagpur"})
    assert nagpur["city_scope"]["matched_providers"] == 1
    assert nagpur["providers_compared"] == 1
    assert nagpur["providers"][0]["price"] == 350.0
    # one provider is never turned into a city range
    assert nagpur["status"] == "insufficient_verified_data"
    assert nagpur["estimate"] is None


def test_city_without_records_is_never_answered_with_another_city(db, nagpur_records):
    result = pricing_service.estimate(db, {"service_key": "ct_brain_plain", "city": "Indore"})
    assert result["status"] == "no_price_data"
    assert result["providers"] == []
    assert result["city_scope"]["matched_providers"] == 0
    assert "Indore" in result["message"]


def test_city_scope_reaches_the_api(client):
    response = client.post("/api/v1/costs/estimate",
                           json={"service_key": "ct_brain_plain", "city": "Bhopal"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["city_scope"]["requested"] == "Bhopal"
    assert payload["estimate"]["minimum"] == 1704.0


def test_intelligence_is_city_scoped(client):
    bhopal = client.get("/api/v1/costs/intelligence?service_key=ct_brain_plain&city=Bhopal").json()
    nagpur = client.get("/api/v1/costs/intelligence?service_key=ct_brain_plain&city=Nagpur").json()
    assert bhopal["service_record_count"] == 5
    assert bhopal["range_inr"]["minimum"] == 1704.0
    assert nagpur["service_record_count"] == 1
    assert nagpur["range_inr"] is None
    assert nagpur["trust_tiers"]["verified_official_web"] == 0


# ── promotion of reviewed document rows ────────────────────────────────────────────────

GUIDE_TEXT = """Maharashtra Government Hospitals | Treatment Price Guide | Compiled 21 Dec 2026
Confirmed price points found in published sources
GMC Nagpur LFT
I200
Example laboratory tariff listed by GMC Nagpur.
GMC Nagpur CT head (plain)
I350
Published CT schedule.
GMC Nagpur CT cardiac
I1,100
Published CT schedule.
"""


def test_plan_refuses_unknown_services_and_never_promotes_verified_tiers(db):
    report = build_report([("guide.pdf", GUIDE_TEXT)])
    for row in report["rows"]:
        if row["decision"] == "staged":
            row["service_key"] = "service_that_does_not_exist"
            row["verification_status"] = "verified_official_web"
    result = promoter.plan(report, db)
    assert result["to_insert"] == 0
    assert result["refused"] == 2


def test_promotion_is_idempotent_and_preserves_existing_rows(db):
    before = db.scalar(select(func.count()).select_from(PricingRecord))
    report = build_report([("guide.pdf", GUIDE_TEXT)])
    first = promoter.plan(report, db)
    assert first["to_insert"] == 2

    applied = promoter.apply_plan(first, report, db)
    db.commit()
    assert applied["inserted"] == 2
    assert db.scalar(select(func.count()).select_from(PricingRecord)) == before + 2

    second = promoter.plan(report, db)
    assert second["to_insert"] == 0
    assert second["skipped_existing"] == 2
    assert promoter.apply_plan(second, report, db)["inserted"] == 0

    # clean up so the session database keeps its original shape
    db.execute(delete(PricingRecord).where(PricingRecord.source_id == promoter.SOURCE_ID))
    provider = db.scalar(select(Provider).where(Provider.slug == promoter.DEFAULT_PROVIDER["slug"]))
    if provider:
        db.execute(delete(Provider).where(Provider.id == provider.id))
    db.execute(delete(PricingSource).where(PricingSource.id == promoter.SOURCE_ID))
    db.commit()
    assert db.scalar(select(func.count()).select_from(PricingRecord)) == before


def test_new_catalogue_services_carry_their_unit_in_the_name(db):
    keys = {s.key for s in db.scalars(select(Service)).all()}
    assert {"opd_registration", "ward_bed_general", "icu_bed", "blood_sugar_random",
            "serum_creatinine", "pet_ct_whole_body"} <= keys
    per_day = db.scalar(select(Service).where(Service.key == "icu_bed"))
    assert "per day" in per_day.name.lower()
    assert per_day.category == "WARD"


def test_staging_file_is_machine_readable_and_labelled():
    report = build_report([("guide.pdf", GUIDE_TEXT)])
    payload = json.loads(json.dumps(report))
    assert payload["summary"]["writes_to_database"] == 0
    staged = [row for row in payload["rows"] if row["decision"] == "staged"]
    assert all(row["currency"] == "INR" for row in staged)
    assert all(row["unit"] for row in staged)
