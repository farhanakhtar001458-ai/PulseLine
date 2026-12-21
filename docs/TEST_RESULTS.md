# Executed test evidence

Everything below was run in this workspace on **2026-12-20** and the output quoted is the real
output. Nothing here is a projection.

## 1. Backend test suite

```
$ cd backend && ../.venv/bin/python -m pytest -q
209 passed, 2 skipped, 8 warnings in 10.41s
```

Coverage by module (19 test files, 211 tests; 2 OCR tests skip when the host lacks libGL):

| File | Tests | What it proves |
| --- | ---: | --- |
| `test_api_costs.py` | 18 | estimator HTTP contract: ranges, confidence, insufficient data, validation errors |
| `test_pricing_engine.py` | 14 | statistical pricing rules, provider medians, stale/expired records excluded, catalogue integrity |
| `test_assistant.py` | 15 | English/Hindi/Hinglish answers, emergency escalation, diagnosis refusal, honest no-data reply, sources always present |
| `test_assistant_quality.py` | 19 | general education, voice brevity, five-turn memory, price follow-ups, long-conversation language switch, scope guard, provider/empty/model-refusal differentiation |
| `test_security.py` | 15 | 401/403, role escalation blocked, weak passwords, token separation, report ownership, rate limiting, headers |
| `test_planner_reports.py` | 16 | plan totals, item update, CSV + PDF export, appointments, PDF/image OCR, manual fallback, report delete/isolation |
| `test_patient_journey.py` | 6 | register → profile → plan → report → appointment journey, past-date 422, coordinate bounds, ownership |
| `test_admin.py` | 13 | price add/verify/history, source URL required, negative price 422, quote approval, model registry, feedback resolve |
| `test_vector_pipeline.py` | 5 | 768-dim deterministic embeddings, shared query/document space, vector coverage, retriever naming, `/health` |
| `test_chat_ui_api.py` | 5 | owner-scoped history, delete ownership 404, regenerate replaces, SSE deltas reconstruct the answer, emergency guard survives streaming |
| `test_gemini_content.py` | 8 | Gemini content blocks flatten to text, `_finalize` never stores serialised blocks, legacy answers repaired on read |
| `test_sarvam_voice.py` | 22 | Sarvam `saaras:v4` / `bulbul:v4-flash` request and response contracts with a fake transport (not a live sign-off) |
| `test_ingest_healthcare_data.py` | 8 | hospital CSV normalisation, bad-coordinate handling, CGHS/PM-JAY classification, multipliers, dedupe keys, idempotent upsert, credential redaction |
| `test_hospital_directory_search.py` | 4 | all-India search by city/name/pincode, pagination, city counts, static route not shadowed by `/{provider_id}` |
| `test_unified_rag.py` | 19 | unified index over five datasets, hybrid retrieval, idempotent/resumable runs, government-vs-provider label separation |
| `test_national_benchmark.py` | 12 | state/all-India benchmark endpoint: CGHS/PM-JAY rows labelled with source, provider price lists excluded, plain/contrast kept apart, state directory counts, unknown service 404, no invented range |
| `test_production_ingest_workflow.py` | 12 | production guard refuses non-Neon/non-TLS URLs, selects psycopg, never reveals host/password, detects partial raw input, requires timezone-aware backup time, rejects valued/verified API rows |
| `test_unified_rag.py` | 19 | five-dataset index, English/Hindi/Hinglish retrieval, six named queries with IDs+sources, government vs provider labels, SQL filters, bounded results, duplicate/incremental/failed-embedding handling, assistant integration, emergency and API compatibility |

A separate in-process PostgreSQL 16 + pgvector smoke run applied the additive migration twice,
confirmed `embedding_vec`/`search_vector` + HNSW/GIN indexes, wrote 105 vectors and served
`backend=pgvector`, `vector_used=true`. That run is not part of the SQLite pytest suite.

The warnings are Starlette's `on_event` deprecation notice and PyMuPDF's `fitz` alias notice.
There are no failures and no errors. The two skipped tests are RapidOCR tests: this sandbox could
not load `libGL.so.1` for the installed OpenCV build, so they are reported as skipped rather than
counted as passes.

## 2. Web

```
$ cd web && npx tsc --noEmit
(no output, exit 0)

$ npm run build
✓ Compiled successfully
✓ Generating static pages (16/16)
Route (app)   ... 14 app routes + 404
ƒ /           187 B   102 kB
○ /admin     6.46 kB  102 kB
○ /app       6.57 kB  103 kB
… assistant 114 kB / 210 kB first load, compare, emergency, estimator, finder, planner, profile,
reports, login, register
```

Server-rendered routes were exercised against the running stack (Next `start` on :3000,
uvicorn on :8000):

```
/                 200      /app/assistant   200
/login            200      /app/reports     200
/register         200      /app/planner     200
/app              200      /app/emergency   200
/app/estimator    200      /app/profile     200
/app/finder       200      /admin           200
/app/compare      200
```

### Chat surface (`/app/assistant`)

```
POST /assistant/chat/stream (through the Next proxy)
→ event: meta → 29 × event: delta → event: done
→ joined deltas === done.answer (newlines preserved), engine pricing_engine, language hinglish
GET  /assistant/conversations            → owner's chats only (another account sees none)
POST /assistant/chat {regenerate:true}   → stays at 2 messages, new assistant message id
DELETE /assistant/conversations/{id}     → 204, then 404 on re-read
```

Streaming, history, regenerate and delete were exercised through the running stack. The markdown
renderer and composer are covered by `tsc` and the production build; no headless browser was
available in this sandbox, so there is no Playwright/screenshot evidence yet.

## 3. Mobile

```
$ cd mobile && npx tsc --noEmit
(no output, exit 0)
```

878 packages installed from the pinned Expo SDK 52 manifest. An APK was **not** built here — no
Android SDK or EAS credentials in the sandbox. This is a type-check, not a device test.

## 4. Live API through the web proxy

Run against `http://127.0.0.1:3000/api/v1/*` (the exact path the browser uses):

```
POST /costs/estimate {"service_key":"mri_brain_plain","city":"Bhopal"}
→ status ok, min 4098, expected 6000, max 6000, confidence Medium
POST /costs/estimate {"service_key":"mri_brain_contrast","city":"Bhopal"}
→ status ok, min 8500, expected 8500, max 9000, confidence Low (2 providers)
POST /costs/estimate {"service_key":"cbc","city":"Bhopal"}
→ insufficient_verified_data: "1 attributable provider price(s) found; at least 3 are required"

GET /health
→ status ok; checks include database, pricing_dataset, cost_model, gemini, sarvam

POST /auth/login patient@pulseline.in
→ tokens.access_token issued (200)

GET /plans (Bearer)
→ {"plans": []}   ← fresh database, no fabricated history

GET /admin/analytics (admin Bearer)
→ providers 19, records 74, coverage 70.4

POST /assistant/chat {"message":"सीने में दर्द और सांस लेने में तकलीफ है"}
→ language hi, safety_flags ["emergency_escalation"], answer starts with 108/112 guidance
```

The Hindi emergency case proves the safety gate fires **before** any model call — and no model is
configured at all in this environment.

## 4b. Full patient journey over HTTP (register → plan → report → delete)

Executed against the live proxy with a throwaway account:

```
POST /auth/register                       201
POST /plans {"title":"Knee care","budget":15000}   201
POST /plans/{id}/items {"estimated_cost":6500}    201  totals: est 6500, actual 0, remaining 15000
PUT  /plans/{id}/items/{item} status=completed actual_cost=6200
                                             200  totals: actual 6200, remaining 8800, 41.3%
POST /expenses                             201
POST /appointments                         201
POST /reports/upload (PDF with text layer) 201  report id issued
GET  /reports/{id}                         status processed, engine pypdf_text_layer
   HbA1c 7.2 % above_range · Hemoglobin 13.4 within_range
   Fasting Blood Sugar 118 above_range · Total Cholesterol 212 above_range
   summary: "read 4 value(s) … 3 fall outside the reference range"
DELETE /users/me                           204
GET  /plans with the deleted user's token  401   ← immediate revocation
GET  /admin/analytics                      users back to 2 (1 patient, 1 admin)
```

Voice without a key:

```
GET  /voice/status   → {"configured": false, "status": "not_configured", "detail": "Set SARVAM_API_KEY…"}
POST /voice/transcribe → 503 provider_unavailable (explicit, machine-readable)
```

Hinglish pricing answer (engine `pricing_engine`, flag `pricing_from_verified_records`):

> Indicative cost for MRI Brain Plain in Bhopal: ₹4,098 to ₹6,000, typically around ₹6,000.
> Based on 4 providers' published prices (confidence: Medium).
> • Choice Pathlab: ₹4,098 (official price list, verified 2026-12-20)
> • Mediscan Centre: ₹6,000 (third-party listing, verified 2026-12-20) …

The same four numbers then appear as clickable sources in the reply payload.

## 5. OCR and vector pipeline (executed)

Image report, through the full web → API → PostgreSQL stack:

```
POST /reports/upload  (PNG, 1000×360 printed lab rows)
→ status processed · engine rapidocr_onnx_ppocr_v4 · confidence 0.944
   HbAlc        7.2  %      above_range
   Hemoglobin  13.4  g/dL   within_range
   Fasting Sugar 118 mg/dL  above_range
   summary: "2 value(s) fall outside the reference range printed on the report."
```

Scanned PDF (rendered at 200 dpi with PyMuPDF, no text layer) → same engine, 3 values parsed.
A deliberately corrupt JPEG still returns `needs_manual_text`, so the fallback is intact.

pgvector, against PostgreSQL 16.2 with pgvector 0.6.2 (`pgserver` wheel):

```
python -m app.scripts.index_vectors
→ {"documents": 12, "embedded_with": "local_multilingual_hash_v2",
   "pgvector": {"status": "ok", "detail": "pgvector ready (768 dims, hnsw cosine)"},
   "pgvector_rows": 12, "stats": {"backend": "pgvector"}}

GET /health → vector_store {"status": "ok", "backend": "pgvector", "detail": "12/12 documents embedded · 768 dims"}
POST /assistant/chat "MRI scan se pehle kya taiyari…"
→ sources: [("MRI scans: what to expect and how to prepare", retriever="pgvector_cosine", 0.165),
            ("CT scans: what to expect and how to prepare", retriever="pgvector_cosine", 0.131)]
```

PostGIS could not be enabled in this PostgreSQL build (`extension "postgis" is not available`);
the init SQL remains reviewed-only.

## 5b. Data pipeline

```
$ python -m app.scripts.seed
[seed] 2026-12-20 {'providers': 19, 'services': 81, 'sources': 11, 'prices': 74, 'users': 2, 'knowledge': 12}

$ python -m app.ml.train_cost_model
status: insufficient_data · samples: 74 · version 20261220.1043
baseline_median:   MAE 1704.47 · R² 0.239
xgboost_benchmark: MAE  965.07 · RMSE 2058.44 · R² 0.4021   (used_for_predictions: false)
```

## 5c. Voice (Sarvam Saaras v4 / Bulbul v4 Flash) — contract tests

The live Sarvam API was **not** called from this environment (no `SARVAM_API_KEY`), so the
following are request/response contract tests with a fake HTTP transport, not a production sign-off.

```
$ pytest app/tests/test_sarvam_voice.py -q
22 passed
$ pytest -q
209 passed, 2 skipped, 8 warnings in 10.41s   # current full suite
```

Covered and passing:

- STT multipart: `model=saaras:v4`, optional `language_code`, real MIME (`audio/webm`, mobile
  `audio/m4a` → `audio/mp4`, extension inference), Hinglish → `mode=codemix`, Odia → `or-IN`.
- STT success parsing, empty transcript → 502, HTTP 400/403 → 502 with Sarvam's message, no key leak.
- TTS payload: `language_code` (not the ignored `target_language_code`), `bulbul:v4-flash`,
  persona speaker per language (`simran_hi_conversation`, `simran_en_customer`,
  `simran_enhi_customer`), 2,500-character cap, WAV 22,050 Hz; v3 model → `meera`; env override.
- TTS base64 decoding, empty `audios` → 502, 403/429 messages, missing key → 503 with no upstream call.
- Routes: `/voice/status` names `SARVAM_API_KEY` only, `/voice/synthesize` and `/voice/transcribe`
  map upstream 400 to `502 provider_error`, non-audio upload → 400.

Not exercised here: a real microphone recording, real Sarvam audio in Hindi/English/Hinglish, audio
playback in Chrome on Android, browser `SpeechRecognition` in Live mode, and Render's live logs. The
browser flow displays the backend message on 502 and records no fake success; recording auto-stops at
30 seconds. The Sarvam fallback is turn-based; the Live path depends on the browser speech service.

## 6. Not tested (and why)

| Claim | Status |
| --- | --- |
| Gemini RAG with a live key | No key in this environment — fallback path tested; LangChain import verified |
| Gemini embeddings with a live key | Same; offline 768d fallback executed and named in responses |
| PostGIS geometry queries | Extension unavailable in the local PostgreSQL build |
| Sarvam STT/TTS with a live key | No key here; 22 mocked contract tests pass, live audio not exercised |
| Google Maps distances | Not configured; haversine path tested |
| PostgreSQL / pgvector / RLS | PostgreSQL 16.2 + pgvector executed end to end; RLS policies still reviewed-only |
| Tesseract OCR | Not installed; RapidOCR is the engine that ran |
| FCM push delivery | No Firebase project; in-app reminder row tested |
| Android device build | No SDK/EAS credentials |
| Load, penetration, DPDP audit | Out of scope for this environment |

Those gaps are repeated in `docs/LIMITATIONS.md` so no reader can mistake the suite for a
production sign-off.


## Audit run — 2026-12-21 (`arena/2d24ec3a-pulseline`)

Environment: Python 3.11 `.venv` from `backend/requirements.txt`, Node 22.22.3, SQLite development database,
Chromium 131 headless at 360 / 768 / 1280 px.

| Check | Command | Result |
| --- | --- | --- |
| Backend suite | `cd backend && pytest app/tests -q` | 239 passed (235 existing + 4 new directory-loader tests) |
| Lint | `cd web && npm run lint` | No ESLint warnings or errors (config added in this run) |
| Types | `cd web && npm run typecheck` | clean |
| Build | `cd web && npm run build` | Compiled successfully, 20 routes |
| Browser sweep | Puppeteer, 18 routes × 3 widths | 54 renders, 0 console errors, 0 overflow, 0 duplicate ids, 0 unlabelled controls |
| Directory data | `python scripts/load_processed_directory.py` | 30,292 hospitals + 3,478 rates, 703 cities |
| Directory search | `GET /hospitals/search?q=Bhopal` | 55–59 ms over 30,292 rows (SQLite) |
| Pricing | `POST /costs/estimate` | ₹4,098–₹6,000, median-of-published method, 4 providers |
| Health | `GET /health` | ok (cost model now trained; Gemini/Sarvam/FCM reported not configured) |

Full findings: `docs/FULL_SYSTEM_AUDIT_2026-12-21.md`.

## Cost-intelligence integration — 2026-12-21 (`arena/b5b60684-pulseline`)

Environment: Python 3.11 `.venv` rebuilt from `backend/requirements.txt`, Node 22.22.3, SQLite
development database seeded with the 74-record Bhopal dataset. No Chromium in this sandbox
(Playwright CDN unreachable), so there is **no browser sweep for this change** — that gap is
stated rather than hidden.

| Check | Command | Result |
| --- | --- | --- |
| Backend suite | `cd backend && ../.venv/bin/python -m pytest -q` | **294 passed, 2 skipped** (237 + 57 new; the 2 skips are the pre-existing OCR tests that need `libGL.so.1`) |
| Cost-engine tests | `pytest app/tests/test_cost_engine_*.py -q` | 57 passed |
| Engine harness (real 74 records) | `python -m app.ml.engine.trainer` | `insufficient_data`, 74 samples / 57 procedures, best fitted RF MAE 1,432.97 vs baseline 1,616.22 — recorded, **not served** |
| Interval calibration | same run | coverage 0.7778 at nominal 0.80 (n_test 18), source `quantile_xgboost_or_gbr` |
| SPARCS research benchmark | `sparcs_benchmark.run_benchmark(<csv>, max_rows=20000)` | xgboost MAE $3,989.21 · RMSE $10,631.42 · R² 0.792 · coverage 0.7985 — USD, `served_for_estimates=false` |
| INR guard | `sparcs_benchmark.to_inr(...)` | raises `BenchmarkNotServable` (unit-tested) |
| API smoke | `GET /costs/intelligence`, `/costs/model-comparison`, `/costs/engine-status` | 200, INR, `served_for_estimates=false`, gate 74 < 300 |
| Backward compatibility | `POST /costs/estimate`, `GET /costs/catalog`, `/costs/modelled`, `/costs/benchmark` | unchanged shapes and values (asserted in `test_cost_engine_api.py`) |
| Database effect | counts before/after | `pricing_records 74 · providers 19 · services 81 · model_versions 0`, no migration, no re-import |
| Types | `cd web && npm run typecheck` | clean |
| Lint | `cd web && npm run lint` | No ESLint warnings or errors |
| Build | `cd web && npm run build` | Compiled successfully, 20 routes, estimator 11 kB |
| Route smoke | `next start` + curl | `/app/estimator`, `/estimator`, `/login` → 200 |

Full report: `docs/COST_ENGINE_INTEGRATION.md`.

## Pricing document intake — 2026-12-21 (`arena/b5b60684-pulseline`)

Three user-supplied PDFs were triaged before anything was imported. See
`docs/PRICING_DOCUMENT_INTAKE.md` for the quotes and the full table.

| Check | Command | Result |
| --- | --- | --- |
| Document triage | `python -m app.scripts.ingest_pricing_documents --pdf … --out ../data/processed/pricing_documents_2026-12-21.json` | 3 documents, 14 candidate figures, **4 staged**, 10 quarantined, **0 DB writes** |
| Rejected sources | same run | MP list `source_declares_prices_fictional` (1,105 entries); AP list `price_derived_by_compiler_not_the_hospital` (892 hospitals) |
| Staged (not verified) | same run | GMC Nagpur `lft` ₹200, `lipid_profile` ₹250, `ct_brain_plain` ₹350, `ct_abdomen` ₹450 — all `unverified_third_party`, source `gmcnagpur.org` |
| Training-only overlay | `python -m app.scripts.train_with_documents --staging …` | 74 + 4 = **78 rows**, 59 procedures, `insufficient_data`, `served_for_estimates: false`; xgboost MAE 1,270.40 / R² 0.5181 on 20 test rows (smoke test only) |
| Intake tests | `pytest app/tests/test_pricing_document_intake.py -q` | 8 passed |
| Full suite | `cd backend && ../.venv/bin/python -m pytest -q` | **302 passed, 2 skipped** |
| Database effect | counts before/after | `pricing_records 74` unchanged — nothing promoted |

## City-scoped pricing + promotion of the reviewed rows — 2026-12-21 (`arena/b5b60684-pulseline`)

Approved promotion, done in this order: catalogue services → city-scoped engine → importer.

| Check | Command | Result |
| --- | --- | --- |
| Catalogue | `python -m app.scripts.seed` | `services +6` → **87**; `opd_registration`, `ward_bed_general`, `icu_bed`, `blood_sugar_random`, `serum_creatinine`, `pet_ct_whole_body` |
| Re-triage | `python -m app.scripts.ingest_pricing_documents --pdf … (3) --out ../data/processed/pricing_documents_2026-12-21.json` | 15 candidate figures, **9 staged**, 6 quarantined (fictional 1, compiler-derived 1, ambiguous protocol 1, statewide PET-CT 1, consumables 2) |
| Import dry run | `python -m app.scripts.import_staged_prices --staging …` | `to_insert: 9`, `refused: 0` |
| Import apply | … `--apply` | 9 inserted, provider `gmc-nagpur` created, source `gmcnagpur-patient-charges-2026-12` created |
| Idempotency | … `--apply` again | `to_insert: 0`, `skipped_existing: 9`, `inserted: 0` — no row updated |
| Database effect | counts | `pricing_records 74 → 83`, `providers 19 → 20`, `services 81 → 87`, `model_versions 0 → 1`, no migration |
| City isolation | `POST /costs/estimate {ct_brain_plain, Bhopal}` | **unchanged** ₹1,704 / ₹2,200 / ₹2,500 from 5 providers; `city_scope.excluded_other_cities = 1` |
| City isolation | `POST /costs/estimate {ct_brain_plain, Nagpur}` | `insufficient_verified_data`, 1 provider @ ₹350, no range invented |
| Empty city | `POST /costs/estimate {ct_brain_plain, Indore}` | `no_price_data`, `providers: []`, 6 prices from other cities excluded, message names Indore |
| Intelligence | `GET /costs/intelligence?service_key=ct_brain_plain&city=Bhopal` / `&city=Nagpur` | 5 records ₹1,704–₹2,500 / 1 record, `range_inr: null`, 0 verified |
| Governed model | `python -m app.ml.train_cost_model` | `insufficient_data`, 83 samples, `bhopal-2026-12-21-n83`; baseline MAE 1,736.19 / xgb 823.70 (R² 0.4550, n_test 21) |
| Engine | `python -m app.ml.engine.trainer` | `insufficient_data`, 83 samples / 64 services / 54 verified, ridge MAE 1,203.10, `served_for_estimates: false` |
| Gate | `GET /costs/model-comparison` | `gate {samples: 83, unique_services: 64, min_samples: 300, meets_threshold: false}` |
| City-scope tests | `pytest app/tests/test_city_scoped_pricing.py -q` | 9 passed (isolation, refusal of verified tiers, importer idempotency, catalogue units) |
| Full suite | `cd backend && ../.venv/bin/python -m pytest -q` | **311 passed, 2 skipped** |
| Types / lint / build | `cd web && npx tsc --noEmit`, `npm run lint`, `npm run build` | clean · no warnings · compiled, 20 routes |
| Proxy smoke | `localhost:3000/api/v1/costs/estimate` | same payloads as direct API (Next rewrite, no localhost in the browser path) |

## Family login & family sharing — 2026-12-21 (`arena/f2d9385e-pulseline`)

Implementing the `PulseLine फैमिली लॉगिन वेब कोड.pdf` spec. `family_login.zip` was not part of this
drop, so the backend endpoints were written here against the repo's own models/auth/audit/error
conventions. Details: `docs/FAMILY_SHARING.md`.

| Check | Command | Result |
| --- | --- | --- |
| Schema | `init_db()` on start | two new tables (`family_links`, `family_invites`); no column changed, nothing dropped |
| Family tests | `pytest app/tests/test_family.py -q` | **19 passed** |
| Token storage | test asserts against the DB row | `token_hash` is 64 hex chars, differs from the token, and does not contain it |
| Invite lifecycle | tests | 201 with token + path; 7-day window; duplicate/self/existing-member invites 409; unknown token 404; revoked/expired/reused 409 |
| Accept paths | tests | anonymous → `created` + working tokens; signed-in → `linked` with `tokens: null`; wrong signed-in email 403; existing email anonymous 409 |
| Read-only guarantee | test | member `PUT /plans/{id}` → 404, `DELETE /appointments/{id}` → 404 |
| Permission scoping | test | plans off → `/shared/{id}/plans` 403 with "has not granted access to care plans", reports still 200; removal closes all three |
| Outsiders | test | non-member 403, anonymous 401 on every shared route and on `/family` |
| Full suite | `cd backend && ../.venv/bin/python -m pytest -q` | **330 passed, 2 skipped** |
| Types | `cd web && npm run typecheck` | clean |
| Lint | `cd web && npm run lint` | No ESLint warnings or errors |
| Build | `cd web && npm run build` | compiled; `/accept-invite` (3.92 kB) and `/app/family/[ownerId]` (4.23 kB) among 21 routes |
| Live end-to-end (Next proxy) | login → invite → accept → read shared → revoke | 201 / 200 / `created` with tokens / plans 1 · appointments 1 · reports 0 / permission off → 403 / removal → 403 / anonymous 401 |
| Route smoke | `curl localhost:3000/...` | `/app/profile` 200, `/accept-invite?token=…` 200, `/app/family/<id>` 200, `/accept-invite` (no token) shows the invalid-link card |

**Not verified:** a rendered screenshot of the new sections. The signed-in family UI renders behind
the auth gate on the client, and this sandbox has no browser (no Chromium, Playwright CDN
unreachable), so it is covered by typecheck/lint/build plus the live API contract — not by pixels.

## Family sharing in the navigation — 2026-12-21 (`arena/198af0de-pulseline`)

Family sharing was only reachable from the profile page. It now has its own menu entry and route.

| Check | Command | Result |
| --- | --- | --- |
| New route | `npm run build` | `/app/family` (187 B, 22 routes) alongside `/app/family/[ownerId]` |
| Navigation | source + build | `My health → Family sharing` in `NAV_GROUPS`, so the desktop sidebar **and** the mobile drawer both show it; bilingual label `Family sharing` / `परिवार शेयरिंग` present in the compiled layout chunk |
| Active state | `isActive()` | `/app/family` stays highlighted while reading `/app/family/{ownerId}` |
| Profile entry kept | `curl /app/profile` → 200 | the profile section still renders, now with `id="family"` so `/app/profile#family` scrolls to it |
| Route smoke | `curl localhost:3000/...` | `/app/family` 200 (title `Family sharing — PulseLine`, description server-rendered), `/app/profile` 200, `/app/family/abc` 200, `/app` 200 |
| Types / lint | `npm run typecheck`, `npm run lint` | clean · no warnings or errors |

No backend change in this step, so the backend suite was not re-run.

## Report upload is asynchronous — 2026-12-21 (`arena/fab54d58-pulseline`)

Trigger: a production screenshot showed *"PulseLine's backend is starting up or temporarily
unavailable"* on `/app/reports` right after an upload, with two identical `Screenshot_…jpg` rows
and `engine —`. Cause and design: `docs/REPORT_OCR_PIPELINE.md`. OCR moved out of the upload
request; the client polls `GET /reports/{id}`.

Environment: Python 3.11 `.venv` rebuilt from `backend/requirements.txt` **including**
`rapidocr-onnxruntime==1.2.3` + `opencv-python-headless==5.1.0.95`, so the two OCR tests that
normally skip on a host without `libGL` actually ran this time. Node 22.22.3, SQLite.

| Check | Command | Result |
| --- | --- | --- |
| Backend suite | `cd backend && ../.venv/bin/python -m pytest -q` | **341 passed, 0 skipped** (330 before + 9 new + 2 previously-skipped OCR tests) |
| New async tests | `pytest app/tests/test_reports_async.py -q` | 9 passed — 201 returns `processing`; poll settles `processed`; `POST /reports/{id}/process` re-reads (202); owner-only 404; abandoned row → `needs_manual_text`; fresh row stays `processing`; downscale 5× smaller input, small images untouched, non-image bytes passed through |
| Updated contract tests | `pytest app/tests/test_planner_reports.py app/tests/test_reports_async.py -q` | 23 passed, 0 skipped; the upload assertions now poll like the browser (`upload_and_read`) |
| Upload latency (local API) | 2400×3200 PNG, `POST /reports/upload` | **16 ms** → 201 `processing` (was: the whole OCR run) then `processed` ~3 s later, engine `rapidocr_onnx_ppocr_v4`, 4 values (HbA1c 7.2 %, Hemoglobin 13.4 g/dL, Fasting Sugar 118 mg/dL, Platelets 210 /µL) |
| Upload latency through the Next rewrite | 1080×2400 JPEG, `POST :3011/api/v1/reports/upload` | **19 ms** → 201, `processed` after 1 poll (1.0 s), values HbA1c 7.2 % · TSH 2.4 mIU/L, `GET /app/reports` 200 |
| OCR downscale | same engine, full frame vs 1600 px | **5.10 s → 1.00 s**, same 2 boxes detected |
| Types | `cd web && npm run typecheck` | clean |
| Lint | `cd web && npm run lint` | No ESLint warnings or errors |
| Build | `cd web && npm run build` | compiled; 22 routes; `/app/reports` 4.73 kB |

**Not verified:** the polling UI in a real browser. This sandbox has no Chromium (Playwright CDN
unreachable), so the loop is covered by typecheck/lint/build plus the live API contract driven
through the Next proxy with `httpx` — not by pixels.

## Sign In / Sign Up tabs were dead — 2026-12-21 (`arena/fab54d58-pulseline`)

Reported from production: on `/login` the "Sign Up" tab did nothing, and on `/register` the "Sign
In" tab did nothing.

Cause: `web/components/GlassAuth.tsx` had `useEffect(() => { if (initialMode !== mode)
setMode(initialMode) }, [initialMode, mode])`. A click set `mode=signup`, the effect ran on the
next render, saw the prop ("login") differed from the mode and reset it. The prop-sync now only
runs when the prop itself changes, and `switchMode` keeps `window.history.state` when it rewrites
the URL (passing `{}` dropped Next's router entry).

| Check | How | Result |
| --- | --- | --- |
| New behaviour | throwaway jsdom + React 18 `act` harness (esbuild bundle, rendered `GlassAuth` inside `AuthProvider`, `next/navigation` stubbed; **not committed**) | `/login` → click Sign Up → heading "Create your account", URL `/register`; `/register` → click Sign In → "Sign in to PulseLine", URL `/login`; four consecutive flips all switch |
| Harness catches the bug | same harness against the pre-fix component (`git stash`) | fails with `after clicking "Sign Up" (from login): got "Sign in to PulseLine" want "Create your account"` — the reported symptom |
| Types / lint / build | `npm run typecheck`, `npm run lint`, `npm run build` | clean · no warnings · compiled, 22 routes |

**Not verified:** the tap in a real browser on a phone. No Chromium in this sandbox, so the DOM
harness plus build is the evidence; the change is a single effect guard.
