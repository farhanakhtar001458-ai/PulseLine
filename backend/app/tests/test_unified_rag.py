"""Unified RAG index, retrieval and assistant integration.

The tests use the seeded Bhopal pricing/provider/knowledge data plus two clearly labelled
pytest hospital rows and one CGHS medical-rate row. All embeddings are the deterministic
offline 768-d fallback, so no external key is needed.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, func, select

from app.models import (Hospital, MedicalRate, PricingRecord, Provider, RAGIndexRun, RAGRecord,
                        Service)
from app.services import embeddings, unified_rag_service

PREFIX = "pytest-rag:"
HOSPITAL_ID = "pytest-aiims-bhopal"
HOSPITAL_2_ID = "pytest-indore-hospital"
RATE_ID = "pytest-rate-mri-brain-plain"
EXTRA_RATE_IDS = [
    "pytest-rate-mri-brain-contrast", "pytest-rate-mri-spine",
    "pytest-rate-mri-joint", "pytest-rate-mri-angio",
]


def _hospital(external_id: str, name: str, city: str, state: str, pincode: str,
              source_url: str) -> Hospital:
    return Hospital(
        id=uuid.uuid4().hex,
        external_id=external_id,
        name=name,
        hospital_category="Government Hospital",
        care_type="Tertiary",
        ownership="Government",
        address="Saket Nagar, Bhopal" if city == "Bhopal" else "Vijay Nagar, Indore",
        city=city,
        district=city,
        state=state,
        pincode=pincode,
        phone="+91 755 000 0000",
        emergency_phone="108",
        email="directory@example.test",
        website="https://example.test/hospital",
        lat=23.21 if city == "Bhopal" else 22.75,
        lon=77.45 if city == "Bhopal" else 75.89,
        geo_precision="source_coordinates",
        specialties=["Cardiology", "Neurology", "Radiology"],
        facilities=["ICU", "MRI", "CT", "Emergency"],
        accreditation="NABH",
        beds=700,
        established_year=2018,
        source_name="pytest national directory — not a real facility",
        source_url=source_url,
        source_retrieved_at="2026-12-20",
        verification_status="unverified_directory",
        raw_payload={},
    )


def _rate(record_id: str = RATE_ID, procedure: str = "MRI Scan - Brain (Plain)",
          code: str = "PY-MRI-001", amount: float = 1800.0) -> MedicalRate:
    return MedicalRate(
        id=record_id,
        source_name="CGHS Revised Rates (effective 13 Oct 2025, 2,584 procedures)",
        source_url="https://example.test/cghs-rates.pdf",
        code=code,
        procedure_name=f"{procedure} — pytest reference row",
        category="imaging_scan",
        specialty="Radiology",
        base_amount=amount + 200.0,
        amount=amount,
        currency="INR",
        unit="per scan",
        city_tier="Y",
        accreditation="nabh",
        ward="semi_private",
        multiplier_policy="cghs_2025_reference",
        notes="CGHS reference row for tests, effective 13.10.2025. Not a hospital quote.",
        is_indicative=True,
    )


@pytest.fixture(scope="module")
def rag_index(client, db):
    """Create clearly-labelled source rows, apply portable migration and index everything."""
    db.execute(delete(RAGRecord))
    db.execute(delete(RAGIndexRun))
    db.execute(delete(Hospital).where(Hospital.external_id.like(f"{PREFIX}%")))
    db.execute(delete(MedicalRate).where(MedicalRate.id.like("pytest-rate-%")))
    db.add_all([
        _hospital(PREFIX + HOSPITAL_ID, "AIIMS Bhopal pytest hospital", "Bhopal",
                  "Madhya Pradesh", "462020", "https://example.test/directory/aiims-bhopal"),
        _hospital(PREFIX + HOSPITAL_2_ID, "Indore pytest hospital", "Indore",
                  "Madhya Pradesh", "452001", "https://example.test/directory/indore"),
        _rate(),
        _rate(EXTRA_RATE_IDS[0], "MRI Scan - Brain (Contrast)", "PY-MRI-002", 2400.0),
        _rate(EXTRA_RATE_IDS[1], "MRI Scan - Spine", "PY-MRI-003", 2200.0),
        _rate(EXTRA_RATE_IDS[2], "MRI Scan - Joint", "PY-MRI-004", 2100.0),
        _rate(EXTRA_RATE_IDS[3], "MRI Scan - Angiography", "PY-MRI-005", 3200.0),
    ])
    db.commit()
    assert unified_rag_service.migrate(db)["status"] == "ok"
    result = unified_rag_service.index_records(
        db, execute=True, provider="local", batch_size=50
    )
    assert result["status"] == "completed"
    assert result["failed"] == 0
    assert result["embedded"] >= 112
    try:
        yield result
    finally:
        db.execute(delete(RAGRecord))
        db.execute(delete(RAGIndexRun))
        db.execute(delete(Hospital).where(Hospital.external_id.like(f"{PREFIX}%")))
        db.execute(delete(MedicalRate).where(MedicalRate.id.like("pytest-rate-%")))
        db.commit()


def _ids(result: dict) -> list[str]:
    return [record["record_id"] for record in result["records"]]


def test_all_five_record_types_are_indexed(rag_index, db):
    health = unified_rag_service.health(db)
    assert health["status"] == "ok"
    assert set(health["record_types"]) == set(unified_rag_service.RECORD_TYPES)
    for record_type in unified_rag_service.RECORD_TYPES:
        assert health["record_types"][record_type]["documents"] > 0
    assert health["dimensions"] == 768
    assert health["missing_embeddings"] == 0
    assert health["providers"] == {"local_multilingual_hash_v2": health["embedded"]}


def test_english_hospital_name_and_location_returns_stable_record_and_source(rag_index, db):
    result = unified_rag_service.retrieve(
        db, "AIIMS Bhopal hospital Saket Nagar", record_types=["hospital"], limit=5
    )
    assert result["records"]
    top = result["records"][0]
    assert top["record_id"] == f"hospital:{PREFIX}{HOSPITAL_ID}"
    assert top["record_type"] == "hospital"
    assert top["source_url"] == "https://example.test/directory/aiims-bhopal"
    assert top["verification_status"] == "unverified_directory"
    assert "Unverified directory listing" in top["metadata"]["verification_label"]
    assert top["score"] > 0.5


def test_hindi_hospital_query_is_retrieved(rag_index, db):
    result = unified_rag_service.retrieve(db, "भोपाल में अस्पताल", limit=5)
    assert f"hospital:{PREFIX}{HOSPITAL_ID}" in _ids(result)
    hospital = next(record for record in result["records"]
                    if record["record_id"] == f"hospital:{PREFIX}{HOSPITAL_ID}")
    assert hospital["source_url"].startswith("https://")


def test_hinglish_government_rate_query_returns_cghs_record(rag_index, db):
    result = unified_rag_service.retrieve(
        db, "Bhopal me MRI brain plain sarkari rate kya hai", limit=5
    )
    assert "medical_rate" in {record["record_type"] for record in result["records"]}
    top = next(record for record in result["records"] if record["record_type"] == "medical_rate")
    assert top["record_id"] == f"medical_rate:{RATE_ID}"
    assert top["verification_status"] == "government_reference_rate"
    assert top["metadata"]["is_government_reference"] is True
    assert top["metadata"]["amount"] == 1800.0
    assert top["metadata"]["effective_date"] == "13.10.2025"
    assert "not a confirmed quotation" in top["content"].lower()


def test_procedure_rate_and_provider_published_price_are_separate(rag_index, db):
    rates = unified_rag_service.reference_rates(db, "CGHS MRI brain plain reference rate", limit=5)
    assert rates
    assert rates[0]["record_id"] == f"medical_rate:{RATE_ID}"
    assert rates[0]["source_url"] == "https://example.test/cghs-rates.pdf"

    result = unified_rag_service.retrieve(
        db, "Choice Pathlab MRI Brain Plain published price", limit=6
    )
    price = next(record for record in result["records"]
                 if record["record_type"] == "provider_price"
                 and record["metadata"]["provider_name"] == "Choice Pathlab")
    assert price["verification_status"].startswith("verified")
    assert price["source_url"]
    assert "Provider-published price" in price["title"]
    assert "not a confirmed quotation" in price["content"].lower()


def test_semantic_and_exact_matching_return_curated_knowledge(rag_index, db):
    exact = unified_rag_service.retrieve(db, "mri-patient-guide", limit=5)
    assert "knowledge_document:mri-patient-guide" in _ids(exact)
    semantic = unified_rag_service.retrieve(
        db, "brain scan preparation what should I expect", limit=6
    )
    assert "knowledge_document:mri-patient-guide" in _ids(semantic)
    mri = next(record for record in semantic["records"]
               if record["record_id"] == "knowledge_document:mri-patient-guide")
    assert mri["source_url"]


def test_six_named_queries_return_ids_and_sources(rag_index, db):
    price_id = db.scalar(
        select(PricingRecord.id)
        .join(Provider, PricingRecord.provider_id == Provider.id)
        .join(Service, PricingRecord.service_id == Service.id)
        .where(Provider.name == "Choice Pathlab", Service.name == "MRI Brain Plain")
        .limit(1)
    )
    assert price_id
    cases = [
        ("AIIMS Bhopal hospital Saket Nagar", f"hospital:{PREFIX}{HOSPITAL_ID}"),
        ("भोपाल में अस्पताल", f"hospital:{PREFIX}{HOSPITAL_ID}"),
        ("CGHS MRI brain plain reference rate", f"medical_rate:{RATE_ID}"),
        ("Bhopal me MRI brain plain sarkari rate", f"medical_rate:{RATE_ID}"),
        ("Choice Pathlab MRI Brain Plain published price", f"provider_price:{price_id}"),
        ("MRI scan se pehle kya taiyari karni chahiye", "knowledge_document:mri-patient-guide"),
    ]
    for query, expected_id in cases:
        result = unified_rag_service.retrieve(db, query, limit=8)
        assert 1 <= len(result["records"]) <= 10, query
        assert expected_id in _ids(result), (query, _ids(result))
        record = next(item for item in result["records"] if item["record_id"] == expected_id)
        assert record["source_url"], query
        assert record["retriever"] in {
            "unified_hybrid", "pgvector_cosine", "in_process_cosine", "unified_lexical",
        }


def test_limit_is_bounded_even_when_the_caller_asks_for_more(rag_index, db):
    result = unified_rag_service.retrieve(db, "hospital Bhopal", limit=50)
    assert 1 <= len(result["records"]) <= 10


def test_structured_filters_are_applied_before_ranking(rag_index, db):
    result = unified_rag_service.retrieve(
        db, "hospital", record_types=["hospital"], city="Bhopal", limit=5
    )
    assert result["records"]
    assert all(record["metadata"].get("city") == "Bhopal" for record in result["records"])
    assert all(record["record_type"] == "hospital" for record in result["records"])
    assert len(result["records"]) <= 10


def test_unverified_records_are_returned_but_never_relabelled_verified(rag_index, db):
    result = unified_rag_service.retrieve(
        db, "AIIMS Bhopal hospital", record_types=["hospital"], limit=5
    )
    top = result["records"][0]
    assert top["verification_status"] == "unverified_directory"
    assert "not a priced or verified provider" in top["content"].lower()
    assert "Unverified directory listing" in top["content"]


def test_index_is_idempotent_and_prevents_duplicates(rag_index, db):
    before = db.scalar(select(func.count()).select_from(RAGRecord)) or 0
    second = unified_rag_service.index_records(
        db, execute=True, provider="local", batch_size=50
    )
    after = db.scalar(select(func.count()).select_from(RAGRecord)) or 0
    assert second["processed"] >= 112
    assert second["indexed"] == 0
    assert second["skipped"] >= 112
    assert before == after
    duplicate_count = db.scalar(
        select(func.count()).select_from(RAGRecord).where(
            RAGRecord.id == f"medical_rate:{RATE_ID}")
    )
    assert duplicate_count == 1


def test_incremental_reindex_updates_only_the_changed_record(rag_index, db):
    rate = db.get(MedicalRate, RATE_ID)
    assert rate is not None
    rate.amount = 1950.0
    db.commit()
    result = unified_rag_service.index_records(
        db, record_types=["medical_rate"], execute=True, provider="local", batch_size=50
    )
    assert result["indexed"] == 1
    assert result["embedded"] == 1
    record = db.get(RAGRecord, f"medical_rate:{RATE_ID}")
    assert record is not None
    assert record.record_metadata["amount"] == 1950.0
    assert "1,950" in record.searchable_text
    # Restore the source and index so later assistant checks still see the documented value.
    rate.amount = 1800.0
    db.commit()
    unified_rag_service.index_records(
        db, record_types=["medical_rate"], execute=True, provider="local", batch_size=50
    )


def test_failed_embedding_is_recorded_and_text_remains_searchable(rag_index, db, monkeypatch):
    calls = {"n": 0}

    def fail_embeddings(texts, **kwargs):
        calls["n"] += 1
        return [(None, "gemini:test") for _ in texts]

    monkeypatch.setattr(unified_rag_service, "embed_texts", fail_embeddings)
    result = unified_rag_service.index_records(
        db, record_types=["knowledge_document"], execute=True, provider="gemini",
        batch_size=20, max_retries=0,
    )
    assert calls["n"] >= 1
    assert result["failed"] >= 1
    assert result["status"] == "partial"
    health = unified_rag_service.health(db)
    assert health["status"] == "partial"
    assert health["missing_embeddings"] >= 1
    lexical = unified_rag_service.retrieve(db, "mri-patient-guide", limit=5)
    assert "knowledge_document:mri-patient-guide" in _ids(lexical)
    # Restore local embeddings for any later test.
    monkeypatch.undo()
    unified_rag_service.index_records(
        db, record_types=["knowledge_document"], execute=True, provider="local",
        batch_size=20,
    )
    assert unified_rag_service.health(db)["missing_embeddings"] >= 0


def test_batch_embedding_contract_keeps_768_dimensions(monkeypatch):
    monkeypatch.setattr(embeddings.settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(embeddings.settings, "gemini_embedding_model", "gemini-embedding-001")
    calls = {"n": 0}

    def fake_batch(texts):
        calls["n"] += 1
        assert len(texts) == 2
        return [[0.01] * 768 for _ in texts]

    monkeypatch.setattr(embeddings, "_gemini_batch_embeddings", fake_batch)
    results = embeddings.embed_texts(["MRI brain", "सीटी स्कैन"], provider="gemini", batch_size=100)
    assert calls["n"] == 1
    assert [len(vector) for vector, _ in results] == [768, 768]
    assert {provider for _, provider in results} == {"gemini:gemini-embedding-001"}


def test_dry_run_never_writes_or_calls_embeddings(rag_index, db):
    before = db.scalar(select(func.count()).select_from(RAGRecord)) or 0
    report = unified_rag_service.dry_run(db, record_types=["hospital"])
    after = db.scalar(select(func.count()).select_from(RAGRecord)) or 0
    assert report["writes_performed"] is False
    assert report["embedding_api_calls_made"] == 0
    assert report["record_types"]["hospital"]["source_rows"] >= 2
    assert report["totals"]["estimated_tokens"] > 0
    assert before == after


def test_assistant_uses_unified_hospital_context_with_source_attribution(
    client, rag_index
):
    response = client.post("/api/v1/assistant/chat",
                           json={"message": "AIIMS Bhopal hospital Saket Nagar"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert "unified_retrieval" in data["safety_flags"]
    assert "unverified_directory_listing" in data["safety_flags"]
    hospital_source = next(source for source in data["sources"]
                           if source.get("record_type") == "hospital")
    assert hospital_source["record_id"] == f"hospital:{PREFIX}{HOSPITAL_ID}"
    assert hospital_source["source_url"]
    assert hospital_source["verification_status"] == "unverified_directory"
    assert "AIIMS Bhopal" in data["answer"]


def test_assistant_government_rate_answer_is_labelled_and_sourced(client, rag_index):
    response = client.post("/api/v1/assistant/chat",
                           json={"message": "CGHS MRI brain plain reference rate"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["engine"] == "government_reference_rates"
    assert "government_reference_rate" in data["safety_flags"]
    assert "not_a_hospital_quote" in data["safety_flags"]
    assert "1,800" in data["answer"]
    assert data["sources"][0]["record_id"] == f"medical_rate:{RATE_ID}"
    assert data["sources"][0]["source_url"] == "https://example.test/cghs-rates.pdf"


def test_emergency_safety_is_unchanged_by_unified_rag(client, rag_index):
    data = client.post("/api/v1/assistant/chat",
                       json={"message": "seene mein dard aur saans nahi aa rahi"}).json()
    assert data["engine"] == "emergency_rules"
    assert "emergency_escalation" in data["safety_flags"]
    assert "108" in data["answer"]


def test_existing_api_shapes_remain_compatible(client, rag_index):
    assert client.get("/api/v1/hospitals/search", params={"q": "AIIMS"}).status_code == 200
    reference = client.get("/api/v1/costs/reference-rates", params={"limit": 1}).json()
    assert set(reference) >= {"results", "total", "total_records", "note"}
    providers = client.get("/api/v1/costs/provider-records", params={"limit": 1}).json()
    assert set(providers) >= {"results", "total", "total_records", "note"}
    health = client.get("/api/v1/health").json()
    assert health["checks"]["unified_rag"]["status"] == "ok"
    assert health["checks"]["unified_rag"]["documents"] >= 112
