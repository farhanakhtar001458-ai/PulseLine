"""Retrieval over the curated healthcare knowledge base.

Embeddings: Gemini text embeddings when a key is configured; otherwise a deterministic
lexical hashing embedding so retrieval still works offline. The response always tells
the client which retriever was used, so nobody mistakes the fallback for a vector model.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from functools import lru_cache
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DATA_DIR, get_settings
from app.models import KnowledgeDocument

settings = get_settings()
EMBED_DIM = 384


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z\u0900-\u097F]+|\d+", (text or "").lower())
    bigrams = [f"{a}_{b}" for a, b in zip(words, words[1:])]
    return words + bigrams


def lexical_embedding(text: str) -> list[float]:
    vec = [0.0] * EMBED_DIM
    for token in _tokens(text):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "big") % EMBED_DIM
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed_text(text: str) -> tuple[list[float], str]:
    if settings.gemini_api_key:
        try:
            url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
                   f"text-embedding-004:embedContent?key={settings.gemini_api_key}")
            resp = httpx.post(url, json={"model": "models/text-embedding-004",
                                         "content": {"parts": [{"text": text[:6000]}]}}, timeout=15)
            resp.raise_for_status()
            values = resp.json()["embedding"]["values"]
            return values, "gemini_text_embedding_004"
        except Exception:  # pragma: no cover - network dependent
            pass
    return lexical_embedding(text), "lexical_hashing_v1"


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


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
    qvec, engine = embed_text(query)
    docs = db.scalars(select(KnowledgeDocument)).all()
    if not docs:
        return {"retriever": engine, "documents": []}

    scored = []
    for doc in docs:
        vector = doc.embedding
        if not vector or len(vector) != len(qvec):
            vector, _ = embed_text(f"{doc.title}\n{doc.content}")
        score = cosine(qvec, vector)
        if doc.language == language:
            score += 0.03
        scored.append((score, doc))
    scored.sort(key=lambda item: item[0], reverse=True)

    hits = [
        {
            "slug": doc.slug,
            "title": doc.title,
            "category": doc.category,
            "language": doc.language,
            "content": doc.content,
            "source_url": doc.source_url,
            "source_note": doc.source_note,
            "score": round(score, 4),
        }
        for score, doc in scored[:k] if score >= min_score
    ]
    return {"retriever": engine, "documents": hits}
