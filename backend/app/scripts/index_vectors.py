"""Recompute knowledge embeddings and sync them to pgvector when available.

Run after seeding, after changing the embedding provider, or as part of a deploy hook:

    python -m app.scripts.index_vectors

On SQLite the vectors are stored on the document rows and compared in Python. On
PostgreSQL with the `vector` extension the same command creates the `knowledge_vectors`
table, an HNSW cosine index, and upserts one row per document.
"""
from __future__ import annotations

import json

from app.core.database import SessionLocal, init_db
from app.services import vector_store


def main() -> dict:
    init_db()
    db = SessionLocal()
    try:
        result = vector_store.index_documents(db)
        stats = vector_store.stats(db)
        result["stats"] = stats
        return result
    finally:
        db.close()


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
