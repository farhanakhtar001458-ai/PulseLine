"""Vector pipeline: embeddings, vector store and the OCR/embeddings health surface."""
from __future__ import annotations

from app.core.database import SessionLocal
from app.services import vector_store
from app.services.embeddings import cosine, hash_embedding


def test_offline_embeddings_are_deterministic_768_dimensional():
    first = hash_embedding("MRI brain plain")
    second = hash_embedding("MRI brain plain")
    other = hash_embedding("सीटी स्कैन की तैयारी")
    assert len(first) == 768
    assert first == second
    assert cosine(first, second) > 0.999
    assert cosine(first, other) < 0.9


def test_query_and_document_embeddings_share_a_space():
    document = hash_embedding("MRI scans: what to expect and how to prepare")
    related = hash_embedding("How should I prepare for an MRI?")
    unrelated = hash_embedding("Vitamin D test reference range")
    assert cosine(document, related) > cosine(document, unrelated)


def test_vector_store_reports_its_backend_and_covers_every_document(client):
    db = SessionLocal()
    try:
        stats = vector_store.stats(db)
    finally:
        db.close()
    assert stats["backend"] in {"pgvector", "in_process_cosine"}
    assert stats["documents"] >= 10
    assert stats["embedded"] == stats["documents"]
    assert stats["dimensions"] == 768


def test_assistant_sources_name_the_retriever(client):
    response = client.post("/api/v1/assistant/chat",
                           json={"message": "MRI scan se pehle kya taiyari karni chahiye?"})
    assert response.status_code == 200
    data = response.json()
    assert data["sources"]
    retrievers = {source.get("retriever") for source in data["sources"]}
    assert retrievers <= {"pgvector_cosine", "in_process_cosine"}


def test_health_exposes_ocr_embeddings_and_vector_store(client):
    data = client.get("/api/v1/health").json()
    checks = data["checks"]
    assert checks["ocr"]["engine"] == "rapidocr_onnx_ppocr_v4"
    assert checks["embeddings"]["dimensions"] == 768
    assert checks["embeddings"]["provider"] in {
        "local_multilingual_hash_v2",
        "gemini:text-embedding-004",
    }
    assert checks["vector_store"]["backend"] in {"pgvector", "in_process_cosine"}
