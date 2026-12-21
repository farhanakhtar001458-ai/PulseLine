"""State / all-India benchmarks outside Bhopal.

Verified provider prices exist only for Bhopal, so the estimator's "all states" mode must
answer with a labelled CGHS/PM-JAY benchmark plus directory counts — never with an
extrapolated provider range and never with a guessed government rate.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete

from app.models import Hospital, MedicalRate

CGHS_SOURCE = "CGHS Revised Rates (effective 13 Oct 2025, 2,584 procedures)"
PROVIDER_SOURCE = "Bhopal provider published price lists"
STATE_A = "Pytest State Alpha"
STATE_B = "Pytest State Beta"

PLAIN_CODE = "PY-BM-PLAIN-001"
CONTRAST_CODE = "PY-BM-CONTRAST-001"
PROVIDER_CODE = "PY-PROVIDER-ONLY-001"
SCAN_CODE = "PY-CT-CHEST-001"
PREFIX = "pytest-benchmark:"


def _rate(record_id: str, code: str, procedure: str, amount: float,
          source_name: str = CGHS_SOURCE, unit: str = "per test") -> MedicalRate:
    return MedicalRate(
        id=record_id,
        source_name=source_name,
        source_url="https://example.test/schedule.pdf",
        code=code,
        procedure_name=procedure,
        category="imaging_scan",
        specialty="Radiology",
        base_amount=amount,
        amount=amount,
        currency="INR",
        unit=unit,
        city_tier="Y",
        accreditation="nabh",
        ward="semi_private",
        multiplier_policy="cghs_2025_reference",
        notes="pytest reference row — not a real hospital quote",
        is_indicative=True,
    )


def _hospital(external_id: str, name: str, state: str) -> Hospital:
    return Hospital(
        id=uuid.uuid4().hex,
        external_id=PREFIX + external_id,
        name=name,
        hospital_category="General Hospital",
        care_type="Hospital",
        city="Test City",
        district="Test City",
        state=state,
        pincode="000000",
        geo_precision="missing",
        specialties=["Radiology"],
        facilities=[],
        source_name="pytest fixture — not a real facility",
        source_url="https://example.test/directory",
        source_retrieved_at="2026-12-20",
        verification_status="test_fixture",
        raw_payload={},
    )


@pytest.fixture(scope="module")
def benchmark_rows(client, db):
    rate_ids = [f"pytest-bench-{suffix}" for suffix in ("plain", "contrast", "provider", "scan")]
    db.execute(delete(MedicalRate).where(MedicalRate.id.in_(rate_ids)))
    db.execute(delete(Hospital).where(Hospital.external_id.like(f"{PREFIX}%")))
    db.add_all([
        _rate(rate_ids[0], PLAIN_CODE, "MRI Head / Brain - Without Contrast", 2475.0),
        _rate(rate_ids[1], CONTRAST_CODE, "MRI Head / Brain - With Contrast", 4500.0),
        _rate(rate_ids[2], PROVIDER_CODE, "MRI Head / Brain - Without Contrast", 99999.0,
              source_name=PROVIDER_SOURCE, unit="per scan"),
        _rate(rate_ids[3], SCAN_CODE, "CT Scan Chest - without contrast (for lungs)", 2000.0),
        _hospital("alpha-1", "Alpha Test Hospital", STATE_A),
        _hospital("alpha-2", "Alpha Second Hospital", STATE_A),
        _hospital("beta-1", "Beta Test Hospital", STATE_B),
    ])
    db.commit()
    try:
        yield {"rates": rate_ids}
    finally:
        db.execute(delete(MedicalRate).where(MedicalRate.id.in_(rate_ids)))
        db.execute(delete(Hospital).where(Hospital.external_id.like(f"{PREFIX}%")))
        db.commit()


def _codes(payload: dict) -> set[str]:
    return {row["code"] for row in payload["national_benchmark"]["rows"]}


def test_catalog_lists_every_state_with_directory_counts(client, benchmark_rows):
    body = client.get("/api/v1/costs/catalog").json()
    states = {row["state"]: row["hospitals"] for row in body["states"]}
    assert states[STATE_A] == 2
    assert states[STATE_B] == 1
    assert body["benchmark_states_note"]


def test_national_benchmark_returns_labelled_government_rows(client, benchmark_rows):
    body = client.get("/api/v1/costs/benchmark",
                      params={"service_key": "mri_brain_plain"}).json()
    bench = body["national_benchmark"]
    assert bench["available"] is True
    assert bench["match_quality"] in {"exact", "related"}
    rows = {row["code"]: row for row in bench["rows"]}
    assert PLAIN_CODE in rows
    row = rows[PLAIN_CODE]
    assert row["verification_status"] == "government_reference_rate"
    assert row["is_government_reference"] is True
    assert row["label"] == "Government reference rate"
    assert row["source_url"].startswith("http")
    assert row["amount"] == pytest.approx(2475.0)
    assert "not a price quoted by any particular hospital" in bench["note"]


def test_provider_price_lists_never_become_a_government_benchmark(client, benchmark_rows):
    body = client.get("/api/v1/costs/benchmark",
                      params={"service_key": "mri_brain_plain"}).json()
    amounts = [row["amount"] for row in body["national_benchmark"]["rows"]]
    assert 99999.0 not in amounts
    assert all(row["source_name"] != PROVIDER_SOURCE
               for row in body["national_benchmark"]["rows"])


def test_plain_and_contrast_benchmarks_stay_separate(client, benchmark_rows):
    plain = client.get("/api/v1/costs/benchmark",
                       params={"service_key": "mri_brain_plain"}).json()
    contrast = client.get("/api/v1/costs/benchmark",
                          params={"service_key": "mri_brain_contrast"}).json()
    assert PLAIN_CODE in _codes(plain)
    assert CONTRAST_CODE not in _codes(plain)
    assert CONTRAST_CODE in _codes(contrast)
    assert PLAIN_CODE not in _codes(contrast)


def test_state_scope_counts_only_that_state(client, benchmark_rows):
    body = client.get("/api/v1/costs/benchmark",
                      params={"service_key": "mri_brain_plain", "scope": "state",
                              "state": STATE_A}).json()
    assert body["scope"] == "state"
    assert body["state"] == STATE_A
    directory = body["directory"]
    assert directory["hospitals"] == 2
    assert {sample["name"] for sample in directory["samples"]} == {
        "Alpha Test Hospital", "Alpha Second Hospital"
    }
    assert all(sample["verification_label"] == "Unverified directory listing"
               for sample in directory["samples"])


def test_national_scope_counts_every_state(client, benchmark_rows):
    body = client.get("/api/v1/costs/benchmark",
                      params={"service_key": "ct_chest", "scope": "national"}).json()
    assert body["scope"] == "national"
    assert body["state"] is None
    assert body["directory"]["hospitals"] >= 3
    assert SCAN_CODE in _codes(body)


def test_unknown_service_is_a_404_not_a_guess(client):
    response = client.get("/api/v1/costs/benchmark", params={"service_key": "not_a_real_test"})
    assert response.status_code == 404


def test_no_provider_range_is_invented_outside_bhopal(client, benchmark_rows):
    body = client.get("/api/v1/costs/benchmark", params={"service_key": "mri_brain_plain"}).json()
    assert body["verified_provider_prices"]["available"] is False
    assert body["verified_provider_prices"]["cities"] == ["Bhopal"]
    assert "estimate" not in body
    assert "national_benchmark" in body and "directory" in body


def test_unmatched_protocol_returns_no_amount(client, benchmark_rows):
    body = client.get("/api/v1/costs/benchmark",
                      params={"service_key": "mri_brain_epilepsy"}).json()
    bench = body["national_benchmark"]
    if bench["available"]:
        # Only acceptable if a real epilepsy row was matched by name.
        assert all("epilepsy" in row["procedure_name"].lower() for row in bench["rows"])
    else:
        assert bench["rows"] == []
        assert "will not guess" in bench["message"]


def test_directory_state_endpoint_lists_counts(client, benchmark_rows):
    body = client.get("/api/v1/hospitals/search/states").json()
    states = {row["state"]: row["hospitals"] for row in body["states"]}
    assert states[STATE_A] == 2
    assert states[STATE_B] == 1
    assert body["total_states"] >= 2


def test_directory_search_filters_by_state(client, benchmark_rows):
    body = client.get("/api/v1/hospitals/search", params={"state": STATE_B}).json()
    assert body["total"] == 1
    assert body["results"][0]["state"] == STATE_B


def test_bhopal_estimate_is_unchanged_by_the_new_scope(client):
    body = client.post("/api/v1/costs/estimate",
                       json={"service_key": "mri_brain_plain", "city": "Bhopal"}).json()
    assert body["status"] == "ok"
    assert body["estimate"]["minimum"] <= body["estimate"]["maximum"]
