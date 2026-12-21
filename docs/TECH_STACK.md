# Tech stack — requested vs. actually implemented

The table below is the architecture from the product brief. Every row is implemented in this
repository. Where a provider needs a key that this environment does not have, the code path
exists and reports `not_configured`; it never fakes a result.

| Component | Requested | Implementation | Verified here |
| --- | --- | --- | --- |
| Web | Next.js + TypeScript | `web/` — app router, 16 routes, Tailwind | `next build` ✓, `tsc --noEmit` ✓, 13 pages HTTP 200 |
| Mobile | React Native + Expo | `mobile/` — Expo SDK 52, 6 screens, secure token storage | `tsc --noEmit` ✓ (no APK: no Android SDK) |
| Backend | Python + FastAPI | `backend/app` — 15 routers, 92 JSON routes | 211 pytest tests (209 pass, 2 OCR skips) ✓ |
| Main AI | Gemini API | `gemini_service` (direct REST) + `langchain_google_genai` | No key → `grounded_kb_fallback` labelled |
| RAG | LangChain / LlamaIndex | LangChain Core 1.9 + `langchain-google-genai`; knowledge vector store plus the unified `rag_records` hybrid layer | LangChain import + chain path shipped; unified layer locally verified on SQLite + PostgreSQL/pgvector; no key → explicit fallback |
| Embeddings | Multilingual embedding model | Gemini `text-embedding-004` (768d) when keyed; offline multilingual n-gram hashing (768d) otherwise | Fallback ✓; `/health` names the provider honestly |
| Vector DB | pgvector | `knowledge_vectors(vector(768))` + HNSW cosine index, `<=>` queries | **Live**: PostgreSQL 16.2 + pgvector 0.6.2, 12 vectors, retriever `pgvector_cosine` |
| ML | XGBoost + scikit-learn | XGBoost 3.2 pipeline + sklearn baseline/OneHotEncoder | Benchmark MAE ₹965, R² 0.402 (19 test rows), **not served** (<300 records) |
| OCR | Sarvam Vision / PaddleOCR | PaddleOCR PP-OCR v4 weights via RapidOCR + ONNX Runtime; PyMuPDF renders scanned PDFs | ✓ image + scanned PDF read, 0.94–0.97 confidence |
| Speech recognition | Sarvam Saaras v4 | `sarvam_service` STT, server-side key only | 503 + client fallback tested |
| Voice generation | Sarvam Bulbul v4 Flash | `sarvam_service` TTS, base64 audio | 503 + text-only fallback (no substitute speech provider) |
| Maps | Google Maps Platform | `maps_service` Places/Geocoding when keyed; haversine + locality centroids fallback | Fallback ✓ (no key) |
| Database | PostgreSQL + PostGIS | SQLAlchemy ORM, 23 tables; `infra/db/postgres_init.sql` for PostGIS/RLS | PostgreSQL ✓ live; **PostGIS not available** in the local build (documented) |
| Notifications | Firebase Cloud Messaging | `notification_service`, in-app reminder rows always written | In-app ✓; push `not_configured` |
| Hosting | Vercel + Render | `web/vercel.json`, `infra/render.yaml`, `infra/Dockerfile.api`, EAS | Configs validated by review; not deployed |

## How pgvector is actually exercised

```bash
# 1. Disposable PostgreSQL 16 + pgvector from a Python wheel
python -m app.scripts.dev_postgres --data-dir /tmp/pulseline_pgdata
# {"database_url": "postgresql+psycopg://postgres:@/postgres?host=/tmp/pulseline_pgdata"}

# 2. Schema, seed, embeddings → vectors
export DATABASE_URL='postgresql+psycopg://postgres:@/postgres?host=/tmp/pulseline_pgdata'
python -m app.scripts.seed
python -m app.scripts.index_vectors
# {"documents": 12, "pgvector": {"status": "ok", "detail": "pgvector ready (768 dims, hnsw cosine)"},
#  "pgvector_rows": 12, "stats": {"backend": "pgvector"}}

# 3. Retrieval goes through SQL, not Python
curl -s localhost:8000/api/v1/health | jq '.checks.vector_store'
# {"status": "ok", "backend": "pgvector", "detail": "12/12 documents embedded · 768 dims"}
```

Assistant replies then carry `"retriever": "pgvector_cosine"` on every source. On SQLite the same
code path reports `in_process_cosine`, so the two are never confused.

## Embeddings, precisely

- **With `GEMINI_API_KEY`**: `text-embedding-004`, a multilingual model, 768 dimensions. Hindi
  and English land in one vector space.
- **Without a key**: `local_multilingual_hash_v2` — word + character-trigram hashing into 768
  dimensions, cosine similarity. It is deterministic, offline, script-agnostic, and **not** a
  neural model. The UI, `/health` and every source object name it as such.

The pgvector column is 768-dimensional for both, so switching providers needs no migration —
just re-run `index_vectors`.

## OCR, precisely

`rapidocr-onnxruntime` embeds the PaddleOCR PP-OCR v4 detection/recognition models in the wheel,
so OCR works with no network, no API key and no system binary. PDFs without a text layer are
rendered at 200 dpi with PyMuPDF and OCR'd. Words that OCR fuses together (`HbA1c7.2%4.0-5.6`)
are re-spaced before parsing. The response always names `rapidocr_onnx_ppocr_v4` and its
minimum box confidence; Sarvam Vision is **not** claimed.

## XGBoost, precisely

The pipeline fits XGBoost on 74 attributable records as a **benchmark** to prove the training
path works, stores `cost_model_benchmark.joblib`, and records
`used_for_predictions: false`. The registry status stays `insufficient_data` until 300
attributable records exist, so no ML number ever reaches a patient-facing estimate.
