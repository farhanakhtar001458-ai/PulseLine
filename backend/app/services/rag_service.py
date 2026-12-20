"""Retrieval over the curated healthcare knowledge base.

Embeddings come from ``services/embeddings.py`` (Gemini multilingual model when a key is
configured, deterministic multilingual hashing otherwise). Search runs through
``services/vector_store.py``: pgvector cosine on PostgreSQL, in-process cosine on SQLite.
Every response names both the retriever and the embedding provider, so a fallback is never
mistaken for the production vector path.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DATA_DIR
from app.models import KnowledgeDocument
from app.services import vector_store
from app.services.embeddings import EMBED_DIM, cosine, embed_text, hash_embedding  # re-exported

__all__ = ["EMBED_DIM", "cosine", "embed_text", "hash_embedding", "retrieve", "seed_knowledge"]


@lru_cache(maxsize=1)
def _seed_docs() -> list[dict]:
    path = DATA_DIR / "seed" / "knowledge_documents.json"
    if not Path(path).exists():
        return []
    return json.loads(Path(path).read_text())["documents"]


def seed_knowledge(db: Session) -> int:
    added = 0
    for doc in _seed_docs():
        exists = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.slug == doc["slug"]))
        if exists:
            continue
        vector, _ = embed_text(f"{doc['title']}\n{doc['content']}")
        db.add(KnowledgeDocument(
            slug=doc["slug"], title=doc["title"], category=doc["category"],
            language=doc["language"], content=doc["content"], source_url=doc.get("source_url"),
            source_note=doc.get("source_note"), embedding=vector,
        ))
        added += 1
    db.commit()
    return added


def retrieve(db: Session, query: str, language: str = "en", k: int = 3, min_score: float = 0.08) -> dict:
    result = vector_store.search(db, query, k=k, language=language, min_score=min_score)
    return {
        "retriever": result["retriever"],
        "embedding_provider": result.get("embedding_provider"),
        "documents": result["documents"],
    }
