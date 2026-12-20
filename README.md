# PulseLine

**An AI-powered healthcare navigator for Bhopal, Madhya Pradesh.** It answers the three questions
people actually ask: *who treats this*, *what does it cost here*, and *what do I do next* — with
attributed prices, Hindi/English/Hinglish guidance, and an explicit "I don't have verified data"
when the data isn't there.

> **Status honesty.** This repository runs end-to-end today on SQLite with no external AI keys.
> 85 backend tests pass, the web app builds, and a live stack was exercised. Gemini, Sarvam,
> Google Maps, S3, FCM, PostgreSQL/PostGIS/pgvector and Android builds are **implemented and
> configuration-ready but not exercised in this environment**. Read
> [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) before judging any claim. No price here is synthetic;
> the demo *plan history* is labelled demo data.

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
- The assistant labels itself `grounded_kb_fallback` when Gemini is absent instead of pretending.

## Quickstart

```bash
# API (Python 3.11)
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd backend
../.venv/bin/python -m app.scripts.seed
../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# Web (Node 20+)
cd web && npm install && npm run dev        # http://localhost:3000

# Mobile (optional)
cd mobile && npm install && npx expo start
```

Demo accounts created by the seed:

| Role | Email | Password |
| --- | --- | --- |
| Patient | `patient@pulseline.in` | `Patient@12345` |
| Admin | `admin@pulseline.in` | `Admin@12345` |

Remove them before any public deployment.

## The 90-second tour

1. **Landing** shows live dataset health — counts, coverage, official-source share.
2. **Estimator**: MRI → Brain → *plain* or *with contrast* → ₹4,098–₹6,000 (expected ₹6,000,
   Medium confidence, 4 providers) with each provider's price, source link and verification date.
   Try CBC: it returns an honest data gap.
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
  api/v1/          15 routers, 88 JSON routes
  core/            database, security (bcrypt+JWT), deps, rate limit, audit
  models/          ORM entities incl. provenance, consents, audit logs
  services/        pricing (honesty core), rag, gemini, sarvam, maps, ocr,
                   recommendations, assistant, analytics, notifications, exports
  ml/              features, training, prediction, artifacts/
  data/seed/       providers, services, pricing, sources, knowledge (JSON)
  scripts/         seed.py, build_research_dataset.py
  tests/           7 modules, 85 tests
web/               Next.js 14 + TS + Tailwind (patient + admin)
mobile/            Expo SDK 52 + RN (Android-first)
infra/             render.yaml, Vercel headers, Dockerfile, compose, Postgres init, EAS
docs/              architecture, API, routes, data research, security, deployment,
                   test results, limitations
```

## Data

19 providers, 81 services, 74 attributed price records across MRI, CT, ultrasound, X-ray,
pathology, cardiac and procedures; 11 registered sources; 70.4% catalogue coverage. Sources
include Choice Pathlab, MRI Bhopal, Medifee and RKMCHRC — with the reliability of each recorded.
Details and gaps: [`docs/DATA_RESEARCH.md`](docs/DATA_RESEARCH.md).

## Testing

```bash
cd backend && ../.venv/bin/python -m pytest -q     # 85 passed
cd web && npm run build && npx tsc --noEmit        # clean
cd mobile && npx tsc --noEmit                      # clean
```

Executed evidence and the list of what was **not** tested: [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md).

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
