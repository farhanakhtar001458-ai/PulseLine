"""Vector store for the assistant.

* **PostgreSQL + pgvector** (`knowledge_vectors` table, `vector(768)` column, `<=>` cosine
  distance) when the application is connected to Postgres with the `vector` extension.
* **SQLite / no extension** — vectors live on the document row and are compared in Python.

The retriever always reports which path ran (`pgvector` or `in_process_cosine`), so a demo
on SQLite never claims to have exercised pgvector.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import KnowledgeDocument
from app.services.embeddings import EMBED_DIM, cosine, embed_text

TABLE = "knowledge_vectors"


def is_postgres(db: Session) -> bool:
    try:
        return db.get_bind().dialect.name == "postgresql"
    except Exception:
        return False


def _vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in vector) + "]"


def ensure_pgvector(db: Session) -> dict:
    """Create the extension, table and index. Safe to call repeatedly."""
    if not is_postgres(db):
        return {"status": "not_postgres", "detail": "pgvector requires PostgreSQL"}
    try:
        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        db.execute(text(
            f"CREATE TABLE IF NOT EXISTS {TABLE} ("
            " document_slug text PRIMARY KEY,"
            f" embedding vector({EMBED_DIM}) NOT NULL,"
            " provider text NOT NULL,"
            " updated_at timestamptz NOT NULL DEFAULT now())"
        ))
        db.execute(text(
            f"CREATE INDEX IF NOT EXISTS {TABLE}_embedding_idx "
            f"ON {TABLE} USING hnsw (embedding vector_cosine_ops)"
        ))
        db.commit()
        return {"status": "ok", "detail": f"pgvector ready ({EMBED_DIM} dims, hnsw cosine)"}
    except Exception as exc:  # pragma: no cover - depends on the server
        db.rollback()
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"[:300]}


def index_documents(db: Session) -> dict:
    """(Re)compute document vectors and, on Postgres, upsert them into pgvector."""
    docs = db.scalars(select(KnowledgeDocument)).all()
    provider = None
    for doc in docs:
        vector, provider = embed_text(f"{doc.title}\n{doc.content}")
        doc.embedding = vector
    db.commit()

    written = 0
    pg = ensure_pgvector(db)
    if pg["status"] == "ok":
        for doc in docs:
            db.execute(text(
                f"INSERT INTO {TABLE} (document_slug, embedding, provider, updated_at) "
                "VALUES (:slug, CAST(:vec AS vector), :provider, :now) "
                "ON CONFLICT (document_slug) DO UPDATE SET embedding = EXCLUDED.embedding, "
                "provider = EXCLUDED.provider, updated_at = EXCLUDED.updated_at"
            ), {"slug": doc.slug, "vec": _vector_literal(doc.embedding or []),
                "provider": provider, "now": datetime.now(timezone.utc)})
            written += 1
        db.commit()
    return {
        "documents": len(docs),
        "embedded_with": provider,
        "pgvector": pg,
        "pgvector_rows": written,
    }


def search(db: Session, query: str, *, k: int = 3, language: str | None = None,
           min_score: float = 0.08) -> dict:
    from app.services.embeddings import embed_text as _embed

    query_vector, provider = _embed(query)

    if is_postgres(db):
        try:
            rows = db.execute(text(
                f"SELECT document_slug, 1 - (embedding <=> CAST(:vec AS vector)) AS score "
                f"FROM {TABLE} ORDER BY embedding <=> CAST(:vec AS vector) LIMIT :k"
            ), {"vec": _vector_literal(query_vector), "k": max(k * 3, 9)}).all()
            scores = {row[0]: float(row[1]) for row in rows}
            if scores:
                docs = db.scalars(
                    select(KnowledgeDocument).where(KnowledgeDocument.slug.in_(scores.keys()))
                ).all()
                hits = []
                for doc in docs:
                    score = scores[doc.slug] + (0.03 if language and doc.language == language else 0.0)
                    if score >= min_score:
                        hits.append((score, doc))
                hits.sort(key=lambda item: item[0], reverse=True)
                return {
                    "retriever": "pgvector_cosine",
                    "embedding_provider": provider,
                    "documents": [_hit(doc, score) for score, doc in hits[:k]],
                }
        except Exception:  # pragma: no cover - falls through to in-process
            db.rollback()

    docs = db.scalars(select(KnowledgeDocument)).all()
    scored = []
    for doc in docs:
        vector = doc.embedding
        if not vector or len(vector) != len(query_vector):
            vector, _ = embed_text(f"{doc.title}\n{doc.content}")
        score = cosine(query_vector, vector)
        if language and doc.language == language:
            score += 0.03
        scored.append((score, doc))
    scored.sort(key=lambda item: item[0], reverse=True)
    return {
        "retriever": "in_process_cosine",
        "embedding_provider": provider,
        "documents": [_hit(doc, score) for score, doc in scored[:k] if score >= min_score],
    }


def _hit(doc: KnowledgeDocument, score: float) -> dict:
    return {
        "slug": doc.slug,
        "title": doc.title,
        "category": doc.category,
        "language": doc.language,
        "content": doc.content,
        "source_url": doc.source_url,
        "source_note": doc.source_note,
        "score": round(float(score), 4),
    }


def stats(db: Session) -> dict:
    docs = db.scalars(select(KnowledgeDocument)).all()
    embedded = sum(1 for doc in docs if doc.embedding)
    return {
        "documents": len(docs),
        "embedded": embedded,
        "dimensions": EMBED_DIM,
        "backend": "pgvector" if is_postgres(db) else "in_process_cosine",
    }
