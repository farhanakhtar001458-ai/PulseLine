from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete

from app.models import Hospital

PREFIX = "pytest-directory:"


def _row(external_id: str, name: str, city: str, state: str, pincode: str,
         lat: float | None = 23.25, lon: float | None = 77.41) -> Hospital:
    return Hospital(
        id=uuid.uuid4().hex,
        external_id=PREFIX + external_id,
        name=name,
        hospital_category="General Hospital",
        care_type="Hospital",
        city=city,
        district=city,
        state=state,
        pincode=pincode,
        lat=lat,
        lon=lon,
        geo_precision="source_coordinates" if lat is not None else "missing",
        specialties=["Cardiology"] if city == "Bhopal" else [],
        facilities=[],
        source_name="pytest fixture — not a real facility",
        source_url="https://example.test/directory",
        source_retrieved_at="2026-12-20",
        verification_status="test_fixture",
        raw_payload={},
    )


@pytest.fixture()
def directory_rows(db):
    ids = ["bhopal-1", "bhopal-2", "bhopal-3", "mumbai-1"]
    db.add_all([
        _row("bhopal-1", "Aarogya Test Hospital", "Bhopal", "Madhya Pradesh", "462001"),
        _row("bhopal-2", "Bhopal Test Care Centre", "Bhopal", "Madhya Pradesh", "462003"),
        _row("bhopal-3", "Unlocated Test Hospital", "Bhopal", "Madhya Pradesh", "462011",
             lat=None, lon=None),
        _row("mumbai-1", "Mumbai Test Hospital", "Mumbai", "Maharashtra", "400001", 19.07, 72.87),
    ])
    db.commit()
    try:
        yield
    finally:
        db.execute(delete(Hospital).where(Hospital.external_id.in_([PREFIX + i for i in ids])))
        db.commit()


def test_search_matches_city_across_india_and_keeps_provenance(client, directory_rows):
    response = client.get("/api/v1/hospitals/search", params={"q": "Bhopal"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 3
    assert body["count"] == 3
    assert {row["city"] for row in body["results"]} == {"Bhopal"}
    assert all(row["source_url"] == "https://example.test/directory" for row in body["results"])
    assert all(row["is_verified"] is False for row in body["results"])
    assert all(row["verification_label"] == "Unverified directory listing" for row in body["results"])
    forbidden = {"price", "amount", "rating", "quality_score", "doctors", "availability"}
    assert forbidden.isdisjoint(body["results"][0])
    assert body["results"][0]["directions_url"].startswith("https://www.google.com/maps/")


def test_search_matches_name_pincode_and_is_paginated(client, directory_rows):
    by_name = client.get("/api/v1/hospitals/search", params={"q": "Mumbai Test"}).json()
    assert [row["name"] for row in by_name["results"]] == ["Mumbai Test Hospital"]

    by_pincode = client.get("/api/v1/hospitals/search", params={"q": "462003"}).json()
    assert by_pincode["total"] == 1
    assert by_pincode["results"][0]["name"] == "Bhopal Test Care Centre"

    page = client.get("/api/v1/hospitals/search",
                      params={"city": "bhopal", "limit": 2, "offset": 0}).json()
    assert page["total"] == 3
    assert page["count"] == 2
    assert page["has_more"] is True
    next_page = client.get("/api/v1/hospitals/search",
                           params={"city": "bhopal", "limit": 2, "offset": 2}).json()
    assert next_page["count"] == 1
    assert next_page["has_more"] is False


def test_city_chips_return_real_counts_and_state(client, directory_rows):
    body = client.get("/api/v1/hospitals/search/cities", params={"q": "Bhopal"}).json()
    assert body["cities"] == [
        {"city": "Bhopal", "state": "Madhya Pradesh", "hospitals": 3}
    ]
    assert body["total_cities"] == 2
    assert body["total_hospitals"] == 4
    assert "district names" in body["note"]


def test_directory_routes_do_not_shadow_provider_detail(client):
    # A static /hospitals/search route must be declared before /{provider_id}; otherwise
    # FastAPI would look up a provider literally named "search" and return 404.
    response = client.get("/api/v1/hospitals/search", params={"q": "nothing-matches-this"})
    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert response.json()["results"] == []
