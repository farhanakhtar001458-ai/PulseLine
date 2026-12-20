# Executed test evidence

Everything below was run in this workspace on **2026-12-20** and the output quoted is the real
output. Nothing here is a projection.

## 1. Backend test suite

```
$ cd backend && ../.venv/bin/python -m pytest -q
85 passed, 3 warnings in 5.88s
```

Coverage by module (7 test files):

| File | What it proves |
| --- | --- |
| `test_costs.py` | estimator ranges, confidence rules, insufficient-data branch, expired records excluded, catalogue integrity |
| `test_assistant.py` | English/Hindi/Hinglish answers, emergency escalation, diagnosis refusal, honest no-data reply, sources always present |
| `test_security.py` | 401/403, role escalation blocked, weak passwords rejected, token separation, report ownership, rate limiting, headers |
| `test_plans.py` | plan totals (est ₹6,800 / actual ₹700 / remaining ₹7,300 / 8.8%), expenses CRUD, CSV + PDF (`%PDF`) export, appointment → notification |
| `test_reports.py` | PDF extraction (HbA1c 7.2 `above_range`), image → `needs_manual_text` → manual text → `processed_manual`, signing TTL, Hindi summary |
| `test_admin.py` | price add/verify/history, source URL required, negative price 422, quote approval → `verified_quotation`, model registry, feedback resolve |
| `test_ml.py` | training reports `insufficient_data` at 74 samples, prediction engine labelled `pricing_engine_statistical` |

The three warnings are Starlette's `on_event` deprecation notices — no test failures, no errors.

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
… assistant, compare, emergency, estimator, finder, planner, profile, reports, login, register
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

## 5. Data pipeline

```
$ python -m app.scripts.seed
[seed] 2026-12-20 {'providers': 19, 'services': 81, 'sources': 11, 'prices': 74, 'users': 2, 'knowledge': 12}

$ python -m app.ml.train_cost_model
status: insufficient_data · samples: 74 · MAE: 1704.47 · R²: 0.239 · version 20261220.0957
```

## 6. Not tested (and why)

| Claim | Status |
| --- | --- |
| Gemini RAG with a live key | No key in this environment — fallback path tested instead |
| Sarvam STT/TTS with a live key | Same; 503 path and client fallback tested |
| Google Maps distances | Not configured; haversine path tested |
| PostgreSQL / PostGIS / pgvector / RLS | No Postgres in the sandbox; SQL reviewed only |
| Tesseract OCR | Not installed; `needs_manual_text` path tested |
| FCM push delivery | No Firebase project; in-app reminder row tested |
| Android device build | No SDK/EAS credentials |
| Load, penetration, DPDP audit | Out of scope for this environment |

Those gaps are repeated in `docs/LIMITATIONS.md` so no reader can mistake the suite for a
production sign-off.
