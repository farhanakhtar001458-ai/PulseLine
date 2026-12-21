# PulseLine — architecture

PulseLine is a healthcare navigation product for Bhopal, Madhya Pradesh. It answers three
questions honestly: **who treats this**, **what does it cost here**, and **what should I do
next** — without inventing prices, doctors or medical advice.

```
┌──────────────────────────┐        ┌──────────────────────────┐
│  Next.js 14 web (web/)   │        │  Expo / React Native     │
│  app router, TS, Tailwind│        │  Android-first (mobile/) │
└───────────┬──────────────┘        └───────────┬──────────────┘
            │  /api/v1/* proxied (no CORS)      │  API_BASE + Bearer
            └───────────────┬───────────────────┘
                            ▼
              ┌─────────────────────────────┐
              │  FastAPI (backend/app)      │
              │  JWT auth · RBAC · audit    │
              │  rate limit · sec headers   │
              └───────┬───────────┬─────────┘
                      │           │
        ┌─────────────▼──┐   ┌────▼──────────────────────────┐
        │ PostgreSQL     │   │ External services (server-only│
        │ + PostGIS      │   │ keys, all optional)           │
        │ + pgvector     │   │ Gemini · Sarvam · Google Maps │
        │ (SQLite in dev)│   │ S3 storage · FCM              │
        └────────────────┘   └───────────────────────────────┘
```

## Layers

| Layer | Path | Responsibility |
| --- | --- | --- |
| API | `backend/app/api/v1/` | 15 routers, request validation, RBAC dependencies |
| Domain services | `backend/app/services/` | Pricing, embeddings, pgvector store, RAG, LangChain/Gemini, Sarvam, Maps, PaddleOCR, recommendations, plans, exports |
| ML | `backend/app/ml/` | Feature building, sklearn/catboost training, honest status reporting |
| Data model | `backend/app/models/entities.py` | 20 ORM tables incl. provenance + audit |
| Seeds | `backend/app/data/seed/*.json` | Attributed research rows, catalogue, knowledge base |
| Web | `web/` | Patient + admin UI, server component on the landing page |
| Mobile | `mobile/` | Estimator, assistant, planner, emergency |

## The honesty core

`services/pricing_service.py` is the single place allowed to produce a price range:

1. Candidate records must be `effective` (not expired, not rejected, not duplicate timestamps).
2. A range requires **≥ 3 distinct providers** with fresh, comparable records.
3. Third-party-majority data can never be labelled `high` confidence.
4. Zero official sources ⇒ `low` confidence, always.
5. Identical prices across providers from the same third-party page are called out as
   "identical values do not make this a verified market rate".
6. Otherwise the response is `insufficient_verified_data` with the reason — not a number.

The ML model is never allowed to replace that. `predict_cost` returns
`engine: pricing_engine_statistical` and only adds an ML band when the model registry says
`trained` (≥ 300 samples). With 74 attributable records it reports `insufficient_data`.

## Assistant flow

```
message → emergency check (108/112, stop) → diagnosis/prescription refusal
        → CGHS/PM-JAY rate intent? → unified medical-rate records → labelled benchmark + source
        → pricing intent? → pricing engine → verified ₹ + source URLs (follow-ups reuse the service)
        → scope + unified retrieval (hospital/rate/provider/price/knowledge)
          → pgvector cosine + full-text + exact/structured filters (max 10 records)
          → legacy knowledge retrieval for general education / pre-index fallback
        → history-aware LangChain/Gemini
        → if no local match → general health education, explicitly labelled
        → if the model/DB fails → a specific provider/retrieval explanation (never a guessed fact)
```

Retrieval is `services/embeddings.py` + `services/vector_store.py`: Gemini
`text-embedding-004` (768d) when keyed, deterministic multilingual hashing otherwise; pgvector
`<=>` on PostgreSQL, in-process cosine on SQLite. Generation prefers LangChain
(`langchain_google_genai`), falls back to the direct REST client, then to a grounded extractive
answer. Every reply carries `engine`, `safety_flags` and `sources`, and each source names its
`retriever`. When `GEMINI_API_KEY` is absent the reply is explicitly labelled
`grounded_kb_fallback` + `llm_not_configured`; it never pretends a model was consulted.

## Voice

`POST /voice/transcribe` accepts audio server-side and calls Sarvam Saaras v4. Missing key ⇒
HTTP 503 with a machine-readable reason; clients keep the text input available. No alternative speech provider is used.
`POST /voice/synthesize` calls Bulbul v4 Flash and returns base64 audio. No Sarvam credential is
ever sent to a browser or bundled in the mobile app. The assistant page's full-screen Voice Mode
prefers browser `SpeechRecognition` for real-time partial captions when available (no audio upload
in that path), and otherwise uses the Sarvam turn loop with browser VAD and auto-resume. Browser
speech synthesis is not used as a hidden substitute for Sarvam TTS.

## Deployment topology

- **Web** → Vercel (`web/vercel.json`); rewrites `/api/v1/*` to the API origin.
- **API** → Render (`infra/render.yaml`) running uvicorn, autoscaled off by default.
- **DB** → Neon Postgres with `vector` (pgvector) and, where available, `postgis`
  (`infra/db/postgres_init.sql`). Local development can run the real thing with
  `python -m app.scripts.dev_postgres`, which boots PostgreSQL 16 + pgvector 0.6.2 from a wheel.
- **Objects** → S3-compatible bucket for reports; download links are short-lived signed tokens.
- **Mobile** → Expo EAS build (`infra/eas.json`).

The repository ships with a SQLite dev database so the whole product runs with zero external
accounts; switching to Postgres is a `DATABASE_URL` change plus the init SQL.

## Environment matrix

| Variable | Required | Effect when absent |
| --- | --- | --- |
| `SECRET_KEY` | yes (prod) | dev fallback key, warning logged |
| `DATABASE_URL` | no | SQLite `backend/pulseline.db` |
| `GEMINI_API_KEY` | no | RAG uses local retrieval + hashing embeddings; labelled fallback |
| `GEMINI_EMBEDDING_MODEL` | no | defaults to `text-embedding-004` |
| `SARVAM_API_KEY` | no | voice endpoints return 503 |
| `GOOGLE_MAPS_API_KEY` | no | haversine from locality centroids |
| `STORAGE_*` | no | local `backend/storage/` |
| `FCM_*` | no | reminders stored in-app only |

`GET /health` reports the real state of each dependency (`ok`, `degraded`,
`optional_not_configured`). It is not a green light for services that are switched off.
