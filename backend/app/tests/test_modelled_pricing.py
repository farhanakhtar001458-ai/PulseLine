"""Modelled pricing: schedule × city tier × facility type, for every city in the directory."""
from __future__ import annotations

import pytest
from datetime import datetime, timezone

from sqlalchemy import delete, select

from app.models import Hospital, MedicalRate, PricingRecord, Provider, Service
from app.scripts.import_directory_providers import LISTING_STATUS, run as import_directory, undo
from app.services import modelled_pricing_service

STATE = "Modeltest Pradesh"
CITY_METRO = "Modelpur"      # registered as a tier-X city below
CITY_TIER2 = "Modeltown"     # unknown tier ⇒ tier Y? no: unknown defaults to Z
SCHEDULE_AMOUNT = 2_000.0


@pytest.fixture(scope="module")
def seeded(client):
    """The session database only exists once the app has been started and seeded."""
    return client


@pytest.fixture(scope="module")
def model_fixtures(seeded, db):
    service = db.scalar(select(Service).where(Service.key == "mri_brain_plain"))
    assert service is not None
    db.add(MedicalRate(
        id="modeltest-mri",
        source_name="Modeltest CGHS schedule",
        source_url="https://example.org/cghs",
        code="RI089",
        procedure_name="MRI Head / Brain – Without Contrast",
        category="imaging_scan",
        specialty="Radiology",
        base_amount=SCHEDULE_AMOUNT,
        amount=SCHEDULE_AMOUNT,
        unit="per test",
        source_amounts={},
    ))
    db.add_all([
        Hospital(
            id="modeltest-private-metro",
            external_id="modeltest:1",
            name="Modelpur Private Hospital",
            hospital_category="Private Hospital",
            ownership="Private",
            city=CITY_METRO,
            district=CITY_METRO,
            state=STATE,
            phone="9876500001",
            lat=19.0,
            lon=72.0,
            geo_precision="source_coordinates",
            specialties=["Radiology", "Neurology"],
            source_name="Modeltest directory",
            source_url="https://example.org/dir",
            source_retrieved_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
        Hospital(
            id="modeltest-govt-tier2",
            external_id="modeltest:2",
            name="Modeltown District Hospital",
            hospital_category="District Hospital",
            ownership="Government",
            city=CITY_TIER2,
            district=CITY_TIER2,
            state=STATE,
            specialties=["Radiology"],
            source_name="Modeltest directory",
            source_url="https://example.org/dir",
            source_retrieved_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
    ])
    db.commit()
    yield service
    db.execute(delete(Provider).where(Provider.listing_status == LISTING_STATUS))
    db.execute(delete(Hospital).where(Hospital.state == STATE))
    db.execute(delete(MedicalRate).where(MedicalRate.id == "modeltest-mri"))
    db.commit()


def test_city_scope_returns_labelled_modelled_amounts(db, model_fixtures):
    data = modelled_pricing_service.estimate(
        db, model_fixtures, state=STATE, city=CITY_METRO, limit=10
    )
    assert data["status"] == "modelled"
    assert data["scope"] == "city"
    assert data["label"] == "modelled_estimate"
    assert data["label_text"].startswith("Modelled estimate")
    assert data["facilities_total"] == 1
    row = data["facilities"][0]
    # Modeltown is not in the metro list, so tier Z (0.80); private hospital ×1.15; government ×0.85.
    expected = SCHEDULE_AMOUNT * 0.80 * 1.15  # tier Z, private hospital
    assert row["modelled_amount"] == pytest.approx(expected, rel=0.01)
    assert row["modelled_min"] < row["modelled_amount"] < row["modelled_max"]
    assert row["price_nature"] == "modelled_estimate"
    assert row["has_published_price"] is False
    assert row["directions_url"].startswith("https://www.google.com/maps/dir/")
    assert "directory" in row["verification_label"].lower()


def test_metro_city_uses_tier_x(db, model_fixtures, monkeypatch):
    monkeypatch.setattr(
        modelled_pricing_service, "METRO_CITIES", modelled_pricing_service.METRO_CITIES | {CITY_METRO.lower()}
    )
    data = modelled_pricing_service.estimate(db, model_fixtures, city=CITY_METRO, limit=5)
    assert data["city_tier"]["tier"] == "X"
    assert data["city_tier"]["factor"] == pytest.approx(1.35)


def test_state_scope_uses_largest_listed_city_tier(db, model_fixtures, monkeypatch):
    monkeypatch.setattr(
        modelled_pricing_service, "METRO_CITIES", modelled_pricing_service.METRO_CITIES | {CITY_METRO.lower()}
    )
    data = modelled_pricing_service.estimate(db, model_fixtures, state=STATE, limit=5)
    assert data["status"] == "modelled"
    assert data["scope"] == "state"
    assert data["city_tier"]["tier"] == "X"
    assert CITY_METRO in data["city_tier"]["basis"]


def test_protocol_without_schedule_row_is_not_priced(seeded, db):
    service = db.scalar(select(Service).where(Service.key == "usg_upper_abdomen"))
    assert service is not None
    data = modelled_pricing_service.estimate(db, service, city="Bhopal", limit=3)
    assert data["status"] == "no_benchmark"
    assert data["summary"] is None
    assert data["facilities"] == []
    assert "will not borrow" in data["message"]


def test_area_count_and_speciality_count_are_reported_separately(db, model_fixtures):
    data = modelled_pricing_service.estimate(db, model_fixtures, state=STATE, limit=10)
    assert data["facilities_total"] == 2
    assert data["facilities_matched"] >= 1


def test_route_requires_a_known_service(client):
    assert client.get("/api/v1/health").status_code in (200, 503)
    assert client.get("/api/v1/costs/modelled?service_key=nope").status_code == 404
    response = client.get(
        "/api/v1/costs/modelled", params={"service_key": "mri_brain_plain", "city": "Bhopal", "limit": 3}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["label"] == "modelled_estimate"
    assert "facilities_total" in body and "facilities_matched" in body


def test_directory_cities_endpoint_exposes_every_city(client, db, model_fixtures):
    response = client.get("/api/v1/hospitals/search/cities?limit=1000")
    assert response.status_code == 200
    cities = response.json()["cities"]
    assert any(item["city"] == CITY_METRO for item in cities)
    # The estimator asks for the whole list; the endpoint must accept limit=1000 (was capped at 200).
    assert client.get("/api/v1/hospitals/search/cities?limit=1000").status_code == 200


def test_import_creates_directory_providers_without_any_price(db, model_fixtures):
    summary = import_directory(limit=5000)
    assert summary["created"] >= 2
    provider = db.scalar(select(Provider).where(Provider.slug == "dir-modeltest-1"))
    assert provider is not None
    assert provider.listing_status == LISTING_STATUS
    assert provider.city == CITY_METRO
    assert provider.notes and "No price list" in provider.notes

    # No price record may be created for an imported directory row.
    assert db.scalar(
        select(PricingRecord).where(PricingRecord.provider_id == provider.id)
    ) is None


def test_import_is_idempotent(db, model_fixtures):
    import_directory(limit=5000)
    again = import_directory(limit=5000)
    assert again["created"] == 0
    assert again["updated"] == 0


def test_curated_provider_list_hides_directory_rows(client, db, model_fixtures):
    import_directory(limit=5000)
    curated = client.get("/api/v1/hospitals?limit=100").json()["providers"]
    assert all(item["listing_status"] != LISTING_STATUS for item in curated)
    with_directory = client.get(
        "/api/v1/hospitals?limit=100&include_directory=true"
    ).json()["providers"]
    assert any(item["listing_status"] == LISTING_STATUS for item in with_directory)


def test_undo_removes_imported_rows(db, model_fixtures):
    import_directory(limit=5000)
    result = undo()
    assert result["deleted"] >= 2
    assert db.scalar(
        select(Provider).where(Provider.listing_status == LISTING_STATUS)
    ) is None
