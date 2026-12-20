from __future__ import annotations

import pytest


def test_nearby_rejects_impossible_coordinates(client):
    assert client.get("/api/v1/hospitals/nearby", params={"lat": 999, "lon": 999}).status_code == 422
    assert client.get("/api/v1/hospitals/nearby", params={"lat": 23.2, "lon": 999}).status_code == 422
    assert client.get("/api/v1/emergency/nearby", params={"lat": -91, "lon": 77}).status_code == 422


def test_comparison_rejects_impossible_coordinates(client):
    response = client.post("/api/v1/comparison/hospitals", json={
        "provider_ids": ["a", "b"], "service_key": "mri_brain_plain",
        "lat": 999, "lon": 77,
    })
    assert response.status_code == 422


def test_nearby_with_real_coordinates_returns_distances(client):
    response = client.get("/api/v1/hospitals/nearby", params={
        "lat": 23.2599, "lon": 77.4126, "radius_km": 10,
    })
    assert response.status_code == 200
    payload = response.json()
    assert payload["origin"]["source"] == "user_coordinates"
    assert payload["results"]
    assert all("distance_km" in row for row in payload["results"])


@pytest.mark.parametrize("path", ["/api/v1/hospitals", "/api/v1/costs/catalog",
                                  "/api/v1/emergency/guidance"])
def test_public_read_endpoints_do_not_require_auth(client, path):
    assert client.get(path).status_code == 200
