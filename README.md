# PulseLine

**India's evidence-first healthcare cost and navigation companion.** It answers the three questions
patients and families actually ask — *what could this cost*, *where can I go*, and *what does my
report say* — with attributed prices, CGHS/PM-JAY benchmarks across **703 cities/districts**,
Hindi/English/Hinglish guidance, and an explicit "no price on record" when the data isn't there.
See [`docs/PRODUCT_GOAL.md`](docs/PRODUCT_GOAL.md) for the complete product definition and rules.

> **Status honesty.** This repository runs end-to-end today, including on real PostgreSQL 16 +
> pgvector and with local PaddleOCR models — no external AI keys required. **348 backend tests
> pass**, the web app lints, typechecks and builds cleanly (25 routes including `/privacy`,
> `/terms` and `/forgot-password`), and the stack is exercised through a real browser.
> Gemini, Sarvam, Google Maps, S3, FCM and Android builds are implemented and configuration-ready
> but not exercised without keys. PostGIS is provided as SQL but unavailable in the local
> PostgreSQL build. Read [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) before judging any claim.
> No price here is synthetic. Every unfinished item is listed in [`docs/GAPS.md`](docs/GAPS.md).

---

## What makes it different

Most "healthcare price" products invent a number. PulseLine refuses to:

- Every rupee traces to a specific URL, source type, retrieval date and verification status.
- A range needs **≥ 3 distinct fresh providers**; otherwise the API returns
  `insufficient_verified_data` with a reason — never a made-up band.
- Third-party directory data is badged and can never produce `high` confidence.
- The ML model reports `insufficient_data` at 74 samples and is never allowed to override the
  statistical pricing engine.
- Emergency messages skip the model entirely and return 108/112.
- The national hospital directory is searchable across **703 cities/districts** by name, city,
  state or pincode; a directory listing is never presented as a priced or verified provider.
- The estimator has a **city / state selector over the whole directory** (711 city/district
  labels, all 36 states/UTs — no all-India shortcut) and a protocol search across all 81
  services. Bhopal shows verified provider price lists. Everywhere else PulseLine computes a
  labelled **modelled estimate** per facility — CGHS/PM-JAY schedule × city tier × facility type
  ± 18% — with a Google Maps directions link, the schedule row and source URL, and the note
  *"Modelled estimate — not a published price"*. Protocols with no comparable schedule row return
  `no_benchmark` instead of borrowing another rate. Nothing is written to `pricing_records`.
- The assistant answers cost/navigation questions from the database, not from generic text: it
  resolves the test (all 81 protocols, category fallbacks like "MRI" included) and the city or
  state, then replies with published provider prices (Bhopal) or a labelled model estimate, plus
  a facility list carrying phone numbers and Google Maps directions. Protocols with no schedule
  row say so and still give directions.
- Directory listings can be promoted into the provider registry with
  `python -m app.scripts.import_directory_providers` (30,292 rows, `listing_status =
  "directory_listing"`, no price, excluded from every price surface).
- The assistant labels itself `grounded_kb_fallback` when Gemini is absent instead of pretending.
- Unified RAG indexes hospitals, CGHS/PM-JAY rates, providers, published prices and knowledge
  documents behind one hybrid retrieval layer, with government benchmarks and unverified
  directory listings explicitly labelled. See [`docs/UNIFIED_RAG.md`](docs/UNIFIED_RAG.md).

## Interface

The 2.0 interface is organised by task, not by data type:

| Area | Surfaces |
| --- | --- |
| Home | `/app` — real plans + appointments, honest empty states, provenance legend |
| Find care | `/app/finder` · `/app/directory` · `/app/specialities` · `/app/compare` |
| Cost intelligence | `/app/estimator` · `/app/rates` · `/app/provider-prices` |
| My health | `/app/assistant` · `/app/reports` · `/app/planner` |
| Support | `/app/emergency` · `/app/profile` |
| Admin | `/admin` (8 tabs, administrator only) |

Design tokens, navigation rules, evidence labels and accessibility notes are documented in
[`docs/DESIGN_SYSTEM.md`](docs/DESIGN_SYSTEM.md). The rebuild was presentation-only; the audit of every
route, binding and known defect is in [`docs/UI_REBUILD_AUDIT.md`](docs/UI_REBUILD_AUDIT.md).

## Tech stack (as executed)

| Layer | Technology | State |
| --- | --- | --- |
| Web | Next.js 14 + TypeScript + Tailwind | built, typechecked, running |
| Mobile | React Native + Expo SDK 52 | typechecked (no APK here) |
| Backend | Python 3.11 + FastAPI | 197 tests + national hospital directory search |
| Main AI | Gemini (direct REST + LangChain) | keyed path; honest fallback |
| RAG | LangChain Core + pgvector retrieval | pgvector live; unified 5-dataset index implemented, production indexing approval-gated |
| Embeddings | Gemini `text-embedding-004` / offline 768d fallback | named in every response |
| Vector DB | pgvector 0.6.2 on PostgreSQL 16 | HNSW cosine, 12 vectors |
| ML | XGBoost 3.2 + scikit-learn | benchmark fitted, not served (<300 records) |
| OCR | PaddleOCR PP-OCR v4 via RapidOCR/ONNX | images + scanned PDFs read locally |
| Speech | Sarvam Saaras v4 + Bulbul v4 Flash | 503 + client fallback without key |
| Maps | Google Maps Platform | haversine fallback |
| Database | PostgreSQL (+ PostGIS SQL) | Postgres live; PostGIS not in local build |
| Notifications | Firebase Cloud Messaging | in-app reminders always stored |
| Hosting | Vercel + Render + EAS | configs included |

Full row-by-row evidence: [`docs/TECH_STACK.md`](docs/TECH_STACK.md).

## Quickstart

```bash
# API (Python 3.11)
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd backend
../.venv/bin/python -m app.scripts.seed
../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# Optional: run on real PostgreSQL + pgvector instead of SQLite
python -m app.scripts.dev_postgres --data-dir /tmp/pulseline_pgdata
export DATABASE_URL='postgresql+psycopg://postgres:@/postgres?host=/tmp/pulseline_pgdata'
python -m app.scripts.seed && python -m app.scripts.index_vectors
# Optional unified 5-dataset index (offline embeddings; safe sample):
python -m app.scripts.index_rag migrate
python -m app.scripts.index_rag index --execute --provider local --limit 20

# Web (Node 20+)
cd web && npm install && npm run dev        # http://localhost:3000

# Mobile (optional)
cd mobile && npm install && npx expo start
```

No demo accounts ship by default: the seed creates starter logins only when
`SEED_DEMO_ACCOUNTS=true` (the test suite sets this locally). Sign up for a
real account instead.

## The 90-second tour

1. **Landing** shows live dataset health — counts, coverage, official-source share.
2. **Estimator**: MRI → Brain → *plain* or *with contrast* → ₹4,098–₹6,000 (expected ₹6,000,
   Medium confidence, 4 providers) with each provider's price, source link and verification date.
   Try CBC: it returns an honest data gap. Switch **Location → any state / all India** and the
   same protocol returns the CGHS/PM-JAY benchmark (MRI Brain plain = ₹2,475 tier-Y NABH) plus
   the directory facility count for that state, with no invented local range.
3. **Finder**: locality + radius + service filter, with `listing_status` showing which facilities
   are priced, unpriced, or still research targets.
4. **Compare**: up to four providers side by side for one service, with a legend that separates
   official list prices from third-party listings.
5. **Assistant**: ask in Hinglish about an MRI cost and get ₹ figures + source URLs; say "chest
   pain" in Hindi and get 108/112 instead of a chatbot essay.
6. **Reports**: upload a PDF lab report → extracted values, reference ranges, flags, plain-language
   summary, Hindi summary, signed download link.
7. **Planner**: plan items, budget, actual expenses, CSV/PDF export, appointments with reminders.
8. **Admin**: verification queue, provenance, sources registry, model registry/training, audit
   trail, feedback, AI monitor.

## Repository map

```
backend/app
  api/v1/          15 routers, 92 JSON routes
  core/            database, security (bcrypt+JWT), deps, rate limit, audit
  models/          ORM entities incl. provenance, consents, audit logs
  services/        pricing (honesty core), embeddings, vector_store, rag,
                   gemini (LangChain + REST), sarvam, maps, ocr (PaddleOCR),
                   recommendations, assistant, analytics, notifications, exports
  ml/              features, training, prediction, artifacts/
  data/seed/       providers, services, pricing, sources, knowledge (JSON)
  scripts/         seed.py, build_research_dataset.py
  tests/           19 modules, 209 tests
web/               Next.js 14 + TS + Tailwind (patient + admin)
mobile/            Expo SDK 52 + RN (Android-first)
infra/             render.yaml, Vercel headers, Dockerfile, compose, Postgres init, EAS
docs/              architecture, API, routes, data research, security, deployment,
                   test results, limitations, design system, UI rebuild audit
```

## Data

19 providers, 81 services, 74 attributed price records across MRI, CT, ultrasound, X-ray,
pathology, cardiac and procedures; 11 registered sources; 70.4% catalogue coverage. Sources
include Choice Pathlab, MRI Bhopal, Medifee and RKMCHRC — with the reliability of each recorded.
Details and gaps: [`docs/DATA_RESEARCH.md`](docs/DATA_RESEARCH.md).

## Testing

```bash
cd backend && ../.venv/bin/python -m pytest -q     # 209 passed, 2 skipped (OCR libGL here)
cd web && npm run build && npx tsc --noEmit        # clean
cd mobile && npx tsc --noEmit                      # clean
```

Executed evidence and the list of what was **not** tested: [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md). The live patient-simulation audit (118 checks, bug IDs, deployment status, patient verdict) is [`docs/AUDIT_PATIENT_SIM.md`](docs/AUDIT_PATIENT_SIM.md). Hospital-directory and CGHS/PM-JAY ingestion: [`docs/DATA_INGESTION.md`](docs/DATA_INGESTION.md).

## Deliverables

| # | Deliverable | Where |
| --- | --- | --- |
| 1 | Working web application | `web/` |
| 2 | Working Android application | `mobile/` |
| 3 | Backend source | `backend/` |
| 4 | Schema + migrations | SQLAlchemy models, `infra/db/postgres_init.sql` |
| 5 | Bhopal provider database | `backend/app/data/seed/providers.json` |
| 6 | Attributed pricing dataset | `backend/app/data/seed/pricing_records.json` |
| 7 | Cost estimation engine | `backend/app/services/pricing_service.py` |
| 8 | ML training pipeline | `backend/app/ml/` |
| 9 | Model artifacts | `backend/app/ml/artifacts/` (status: `insufficient_data`) |
| 10 | RAG assistant | `backend/app/services/rag_service.py`, `assistant_service.py` |
| 11 | Hindi/English voice | `backend/app/services/sarvam_service.py`, `voice` router, client fallbacks |
| 12 | Discovery + comparison | `api/v1/hospitals.py`, `comparison.py`, finder/compare pages |
| 13 | Report OCR + summary | `services/ocr_service.py`, `reports` router |
| 14 | Healthcare planner | `plans` + `expenses` routers, planner page |
| 15 | Admin dashboard | `api/v1/admin.py`, `web/app/admin` |
| 16 | API documentation | [`docs/API.md`](docs/API.md), [`docs/API_ROUTES.md`](docs/API_ROUTES.md), `/docs` |
| 17 | Deployment config | `infra/`, `web/vercel.json`, `.env.example` |
| 18 | Test results | [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md) |
| 19 | Env template | [`.env.example`](.env.example) |
| 20 | Architecture documentation | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| 21 | Limitations + unverified-data report | [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) |
| 22 | Live patient-simulation audit report | [`docs/AUDIT_PATIENT_SIM.md`](docs/AUDIT_PATIENT_SIM.md) |
| 23 | Hospital + CGHS/PM-JAY data ingestion | `scripts/ingest_healthcare_data.py`, [`docs/DATA_INGESTION.md`](docs/DATA_INGESTION.md) |
| 24 | All-India hospital directory search | `api/v1/hospitals.py`, `web/app/app/directory` |
| 25 | Production ingestion audit (blocked before write) | [`docs/PRODUCTION_DEPLOYMENT_REPORT.md`](docs/PRODUCTION_DEPLOYMENT_REPORT.md) |
| 26 | Family login & read-only family sharing | `api/v1/family.py`, `web/components/FamilySection.tsx`, `web/app/accept-invite`, `web/app/app/family/[ownerId]`, [`docs/FAMILY_SHARING.md`](docs/FAMILY_SHARING.md) |

## Security and privacy

RBAC, ownership checks, bcrypt (cost 12), short-lived JWTs, rate limiting, security headers,
consent records, audit logs, and expiring download tokens are implemented and tested. DPDP-aware
by design, **not** certified compliant — see [`docs/SECURITY.md`](docs/SECURITY.md).

## Roadmap

1. Reach 300+ corroborated price records (including government rate cards) → enable the model.
2. Move to Neon Postgres with PostGIS/pgvector, enable RLS, load Gemini embeddings.
3. Add Tesseract/cloud OCR plus a human review queue for abnormal values.
4. Ship a signed EAS Android build tested on low-end devices in Hindi.
5. DPIA, legal review, pen test, and a real FCM reminder pipeline.

## License

See [`LICENSE`](LICENSE). PulseLine is navigation software — not a diagnostic device, and not a
substitute for a clinician. Emergencies: **108 / 112**.
