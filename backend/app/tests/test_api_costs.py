from __future__ import annotations


def estimate(client, **payload):
    response = client.post("/api/v1/costs/estimate", json={"city": "Bhopal", **payload})
    assert response.status_code == 200, response.text
    return response.json()


def test_mri_brain_plain_returns_range_and_sources(client):
    data = estimate(client, service_key="mri_brain_plain")
    assert data["status"] == "ok"
    assert data["estimate"]["minimum"] <= data["estimate"]["expected"] <= data["estimate"]["maximum"]
    assert data["providers_compared"] >= 3
    assert data["currency"] == "INR"
    assert all(p["source_url"].startswith("http") for p in data["providers"])
    assert all(p["last_verified_at"] for p in data["providers"])
    assert "confirm" in data["disclaimer"].lower()


def test_mri_brain_contrast_is_separate_from_plain(client):
    plain = estimate(client, service_key="mri_brain_plain")
    contrast = estimate(client, service_key="mri_brain_contrast")
    assert contrast["status"] == "ok"
    assert contrast["estimate"]["minimum"] != plain["estimate"]["minimum"]
    assert contrast["service"]["protocol"] == "contrast"
    assert plain["service"]["protocol"] == "plain"


def test_ct_brain_plain_uses_five_providers(client):
    data = estimate(client, service_key="ct_brain_plain")
    assert data["status"] == "ok"
    assert data["providers_compared"] >= 5
    assert data["estimate"]["minimum"] == 1704


def test_ct_brain_contrast(client):
    data = estimate(client, service_key="ct_brain_contrast")
    assert data["status"] == "ok"
    assert data["estimate"]["minimum"] <= data["estimate"]["maximum"]


def test_usg_whole_abdomen(client):
    data = estimate(client, service_key="usg_whole_abdomen")
    assert data["status"] == "ok"
    names = {p["provider_slug"] for p in data["providers"]}
    assert {"choice-pathlab", "mediscan-centre"} <= names


def test_cbc_reports_insufficient_data_instead_of_a_range(client):
    data = estimate(client, service_key="cbc")
    assert data["status"] == "insufficient_verified_data"
    assert data["estimate"] is None
    assert data["available_provider_prices"]
    assert any(p["price"] == 300 for p in data["available_provider_prices"])


def test_hba1c_single_provider(client):
    data = estimate(client, service_key="hba1c")
    assert data["status"] == "insufficient_verified_data"
    assert data["available_provider_prices"][0]["price"] == 550


def test_procedure_without_published_package_is_not_invented(client):
    data = estimate(client, service_key="proc_appendectomy")
    assert data["status"] == "no_price_data"
    assert data["estimate"] is None
    assert "not publicly available" in data["message"]


def test_unknown_city_returns_no_local_data(client):
    data = client.post("/api/v1/costs/estimate",
                       json={"service_key": "mri_brain_plain", "city": "Indore"}).json()
    assert data["status"] == "no_price_data"
    assert data["estimate"] is None


def test_filters_do_not_merge_protocols(client):
    """Selecting MRI + Brain + screening must resolve to the screening service, not plain."""
    data = estimate(client, test_type="MRI", body_part="Brain", protocol="screening", contrast=False)
    assert data["service"]["key"] == "mri_brain_screening"
    assert data["service"]["protocol"] == "screening"


def test_ambiguous_request_is_rejected_rather_than_guessed(client):
    response = client.post("/api/v1/costs/estimate", json={"city": "Bhopal", "test_type": "MRI"})
    data = response.json()
    assert response.status_code == 200
    assert data["status"] == "service_not_recognised"


def test_catalog_exposes_all_categories_and_notes(client):
    data = client.get("/api/v1/costs/catalog").json()
    assert {"MRI", "CT", "USG", "PATHOLOGY", "PROCEDURE", "CARDIAC"} <= set(data["categories"])
    assert len(data["services"]) >= 70
    assert data["dataset_version"].startswith("bhopal-")


def test_sources_endpoint_is_traceable(client):
    data = client.get("/api/v1/costs/sources", params={"service_key": "mri_brain_plain"}).json()
    assert len(data["sources"]) >= 2
    assert any(s["source_type"] == "official_website" for s in data["sources"])


def test_data_quality_endpoint_reports_known_gaps(client):
    data = client.get("/api/v1/costs/data-quality").json()
    assert data["price_records"] >= 70
    assert data["services_without_price"] > 0
    assert any("Procedure" in gap for gap in data["known_gaps"])


def test_comparison_returns_price_nature_labels(client):
    providers = client.get("/api/v1/costs/providers", params={"service_key": "mri_brain_plain"}).json()
    ids = [p["provider_id"] for p in providers["providers"]][:3]
    response = client.post("/api/v1/comparison/hospitals",
                           json={"provider_ids": ids, "service_key": "mri_brain_plain",
                                 "locality": "MP Nagar"})
    assert response.status_code == 200, response.text
    data = response.json()
    types = {row["price"]["type"] for row in data["providers"]}
    assert "third_party" in types
    assert all(row["why_this_provider"] for row in data["providers"])
    assert all("distance_km" in row for row in data["providers"])


def test_comparison_rejects_more_than_four_providers(client):
    ids = [p["provider_id"] for p in
           client.get("/api/v1/costs/providers", params={"service_key": "mri_brain_plain"}).json()["providers"]]
    payload = {"provider_ids": (ids * 2)[:5], "service_key": "mri_brain_plain"}
    assert client.post("/api/v1/comparison/hospitals", json=payload).status_code == 422


def test_prediction_persists_and_reports_model_status(client):
    response = client.post("/api/v1/predictions/cost", json={"service_key": "mri_brain_plain",
                                                             "city": "Bhopal"})
    data = response.json()
    assert response.status_code == 200
    assert data["prediction_id"]
    assert data["model"]["status"] == "insufficient_data"
    assert "ml_prediction" not in data or data.get("ml_prediction") is None
    fetched = client.get(f"/api/v1/predictions/{data['prediction_id']}").json()
    assert fetched["engine"] == "pricing_engine_statistical"


def test_quote_request_enters_verification_queue(client):
    response = client.post("/api/v1/costs/quote-request", params={"service_key": "cbc",
                                                                   "message": "Need authorised CBC price"})
    assert response.status_code == 201
    assert response.json()["status"] == "recorded"
