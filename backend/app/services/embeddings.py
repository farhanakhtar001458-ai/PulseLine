"""Embeddings for the assistant's retrieval layer.

Two providers, selected at runtime and always named in the response:

1. ``gemini_text_embedding_004`` — the multilingual Gemini embedding model, used when
   ``GEMINI_API_KEY`` is present. This is the intended production provider; it handles
   Hindi, English and Hinglish in one vector space.
2. ``local_multilingual_hash_v2`` — a fully offline character/word n-gram hashing
   embedding (768 dimensions) so retrieval still works with no key and no network. It is
   **not** a neural model and is never described as one. It matches surface forms across
   Devanagari and Latin script, which is enough for a 12-document curated knowledge base.

Both produce 768-dim vectors so a single pgvector column can hold either provider.
"""
from __future__ import annotations

import hashlib
import math
import re

import httpx

from app.config import get_settings

settings = get_settings()
EMBED_DIM = 768

_WORD = re.compile(r"[a-zA-Z\u0900-\u097F]+|\d+")


def _features(text: str) -> list[str]:
    lowered = (text or "").lower()
    words = _WORD.findall(lowered)
    features = list(words)
    for word in words:
        if len(word) >= 3:
            features.extend(word[i:i + 3] for i in range(len(word) - 2))
    features.extend(f"{a}_{b}" for a, b in zip(words, words[1:]))
    return features


def hash_embedding(text: str, dim: int = EMBED_DIM) -> list[float]:
    vector = [0.0] * dim
    features = _features(text)
    if not features:
        return vector
    for feature in features:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=16).digest()
        index = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        weight = 1.0 if len(feature) <= 12 else 1.6
        vector[index] += sign * weight
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def _gemini_embedding(text: str) -> list[float] | None:
    if not settings.gemini_api_key:
        return None
    try:
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{settings.gemini_embedding_model}:embedContent?key={settings.gemini_api_key}")
        response = httpx.post(
            url,
            json={"model": f"models/{settings.gemini_embedding_model}",
                  "content": {"parts": [{"text": text[:6000]}]}},
            timeout=15,
        )
        response.raise_for_status()
        values = response.json()["embedding"]["values"]
        return [float(value) for value in values]
    except Exception:  # pragma: no cover - network dependent
        return None


def embed_text(text: str) -> tuple[list[float], str]:
    values = _gemini_embedding(text)
    if values:
        return values, f"gemini:{settings.gemini_embedding_model}"
    return hash_embedding(text), "local_multilingual_hash_v2"


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a)) or 1.0
    norm_b = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (norm_a * norm_b)


def status() -> dict:
    configured = bool(settings.gemini_api_key)
    return {
        "provider": f"gemini:{settings.gemini_embedding_model}" if configured else "local_multilingual_hash_v2",
        "configured": configured,
        "dimensions": EMBED_DIM,
        "fallback": "local_multilingual_hash_v2",
        "note": ("Gemini text embeddings are multilingual; the offline fallback is a character "
                 "n-gram hashing embedding, not a neural model."),
    }
