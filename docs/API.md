# API

Base URL: `http://localhost:8000/api/v1` (dev) · the web app proxies `/api/v1/*` so the browser
only talks to its own origin.

Full generated route table: [`API_ROUTES.md`](./API_ROUTES.md) (92 JSON routes, 16 groups).
Interactive docs: `/docs` (Swagger) and `/redoc`.

## Conventions

- **Auth**: `Authorization: Bearer <access_token>` from `/auth/login`. Access tokens last 30
  minutes; use `/auth/refresh` with the refresh token.
- **Errors**: always `{"error": {"code": "...", "message": "...", "details": {...}}}` with a
  4xx/5xx status. Codes are stable (`unauthorized`, `forbidden`, `not_found`, `validation_error`,
  `rate_limited`, `not_configured`, …).
- **Money**: integer rupees in the response (JSON numbers, INR only).
- **Provenance**: pricing responses include `source_url`, `source_type`, `verification_status`,
  `last_verified_at`, `confidence` per provider — never a number without an origin.
- **Health**: `GET /health` returns `status` plus per-dependency checks (`database`, `ocr`,
  `embeddings`, `vector_store`, `gemini`, `sarvam`, `maps`, `fcm`, `cost_model`). A `fallback`
  status means the deterministic path is active (offline embeddings or in-process cosine);
  `not_configured` means an optional provider has no key. Read the check — do not assume failure.

## Core examples

### Estimate

```bash
curl -s -X POST localhost:8000/api/v1/costs/estimate \
  -H 'content-type: application/json' \
  -d '{"service_key":"mri_brain_plain","city":"Bhopal"}'
```

```json
{
  "status": "ok",
  "service": {"key": "mri_brain_plain", "name": "MRI Brain Plain", "category": "MRI"},
  "estimate": {"minimum": 4098, "expected": 6000, "maximum": 6000},
  "confidence": "Medium",
  "providers": [{"provider_name": "…", "price": 6000, "source_url": "https://…", "source_type": "official_website"}]
}
```

When data is thin the same endpoint returns `status: "insufficient_verified_data"` (or
`"no_price_data"`) with `insufficient_data_reason` and **no** `estimate` object. That is a
successful response, not an error — clients must render it as a data gap.

Every `POST /costs/estimate` answer now carries a `city_scope` block:

```json
"city_scope": {"requested": "Bhopal", "matched_providers": 5, "excluded_other_cities": 1,
               "note": "City-scoped: prices from other cities are never merged into this answer."}
```

Prices are filtered by the requested city before any statistic runs, so a Nagpur government tariff
cannot become the floor of a Bhopal private range. A city with no records answers
`status: "no_price_data"` with that city's name and an empty `providers` list.

### Modelled cost for any city or state (all 30,292 facilities)

The national directory publishes **no prices**, so this endpoint never pretends otherwise.
It calculates a per-facility indicative amount from the published schedule and labels every
row `modelled_estimate`:

```
amount = CGHS/PM-JAY schedule amount
       × city tier (X 1.35 / Y 1.00 / Z 0.80; the state's largest listed city when only a
         state is given)
       × facility type (government 0.85, trust 0.90, clinic 0.95, diagnostic 1.00,
         generic hospital 1.10, private 1.15)
       ± 18% band
```

```bash
curl -s "localhost:8000/api/v1/costs/modelled?service_key=ct_chest&city=Patna&limit=5"
curl -s "localhost:8000/api/v1/costs/modelled?service_key=mri_brain_plain&state=Maharashtra"
curl -s "localhost:8000/api/v1/costs/modelled?service_key=ct_brain_plain&q=AIIMS&limit=10"
```

```json
{
  "status": "modelled",
  "scope": "city",
  "city": "Patna",
  "city_tier": {"tier": "Y", "factor": 1.0, "basis": "Patna is a tier-2 city (CGHS tier Y)"},
  "facilities_total": 248,
  "facilities_matched": 7,
  "label": "modelled_estimate",
  "label_text": "Modelled estimate — not a published price",
  "summary": {"minimum": 1830, "expected": 2070, "maximum": 2300, "facilities_used": 5,
              "method": "cghs_pmjay_schedule × city_tier × facility_type"},
  "facilities": [
    {"name": "Aadya Hospital", "city": "Patna", "modelled_amount": 2070,
     "modelled_min": 1697, "modelled_max": 2443,
     "directions_url": "https://www.google.com/maps/dir/?api=1&destination=25.6,85.1",
     "verification_label": "Unverified directory listing", "has_published_price": false}
  ]
}
```

Protocols with no comparable CGHS/PM-JAY row return `status: "no_benchmark"`, an empty
`facilities` list and a message — the model never borrows another procedure's rate.

### State / all-India benchmark (outside Bhopal)

Provider-published prices exist for Bhopal only, so this endpoint answers with a labelled
government benchmark plus directory counts instead of inventing a local range.

```bash
curl -s "localhost:8000/api/v1/costs/benchmark?service_key=mri_brain_plain&scope=state&state=Maharashtra"
curl -s "localhost:8000/api/v1/costs/benchmark?service_key=mri_brain_plain&scope=national"
```

```json
{
  "scope": "state",
  "state": "Maharashtra",
  "national_benchmark": {
    "available": true,
    "match_quality": "exact",
    "rows": [{"code": "RI089", "procedure_name": "MRI Head / Brain – Without Contrast",
              "amount": 2475.0, "unit": "per test", "is_government_reference": true,
              "label": "Government reference rate", "source_url": "https://…"}]
  },
  "directory": {"hospitals": 4807, "speciality_hospitals": 43,
                "samples": [{"name": "…", "city": "…", "state": "Maharashtra",
                             "verification_label": "Unverified directory listing"}],
                "note": "…"},
  "verified_provider_prices": {"available": false, "cities": ["Bhopal"],
                               "note": "…provider price records exist for Bhopal only…"}
}
```

`match_quality: "none"` with `rows: []` means no CGHS/PM-JAY schedule row matches that exact
protocol — the response never substitutes a different procedure's rate. The catalogue
(`GET /costs/catalog`) exposes the same state list in `states[]`.

### Cost intelligence (model transparency)

Additive routes next to `/costs/*`. They never replace `/costs/estimate` or `/costs/modelled`:
those keep their exact shape. This one states what backs an estimate — the range, the verified
subset, the model status, the sample count, freshness, confidence, provenance, an explanation
and the limitations. Below the governed gate (300 records / 25 procedures) it returns the
published-price range and says plainly that no fitted model is served.

```bash
curl -s "localhost:8000/api/v1/costs/intelligence?service_key=ct_brain_plain&city=Bhopal"
curl -s "localhost:8000/api/v1/costs/model-comparison"
curl -s "localhost:8000/api/v1/costs/engine-status"
```

```json
{
  "status": "ok",
  "currency": "INR",
  "label": "published_price_range",
  "range_inr": {"minimum": 1704.0, "expected": 2200.0, "maximum": 2500.0,
                "currency": "INR", "source": "provider_prices_all_tiers", "samples": 5},
  "model_range": null,
  "verified_range": null,
  "observed_range": {"source": "provider_prices_all_tiers", "samples": 5},
  "model": {"name": "pulseline_cost_intelligence", "status": "insufficient_data",
            "served_for_estimates": false, "sample_count": 74, "unique_services": 57},
  "sample_count": 74,
  "service_record_count": 5,
  "data_freshness": {"records": 5, "newest_verified_at": "2026-12-20", "days_since_newest": 1},
  "confidence": {"level": "medium", "label": "Medium", "score": 0.79, "basis": ["…"]},
  "trust_tiers": {"verified_official_web": 1, "provider_published_indicative": 1,
                  "unverified_third_party": 3},
  "estimated_vs_observed": null,
  "explanation": null,
  "limitations": ["No fitted model is served: … below 300 records / 25 procedures.", "…"],
  "research_benchmark": {"label": "research_benchmark_only", "market": "US-NY",
                         "currency": "USD", "served_for_estimates": false},
  "served_for_estimates": false
}
```

`GET /costs/model-comparison` returns the model zoo with per-algorithm availability and reason,
the persisted comparison table (MAE/RMSE/R² per model on a held-out split), the governance gate
and the current counts. `GET /costs/engine-status` is the lightweight status block used by
dashboards: `status`, `model_name`, `samples`, `feature_version`, `served_for_estimates`.

Unknown `service_key` is a `404 not_found` — the same rule as `/costs/modelled`. A procedure
with zero records returns `status: "no_data"` and no number.

### Assistant

```bash
curl -s -X POST localhost:8000/api/v1/assistant/chat \
  -H 'content-type: application/json' \
  -d '{"message":"MRI brain ka kharcha kitna hai?"}'
```

Response fields: `answer`, `language`, `engine` (`pricing_engine` / `cost_engine` /
`grounded_kb_fallback` / `llm_grounded`), `safety_flags`, `sources[]`, `cards[]`,
`conversation_id`, `message_id`.
Emergency messages return `safety_flags: ["emergency_escalation"]` with 108/112 and no model call.

#### Cost + directions answers

Any cost or "where do I go" question is answered deterministically from the database — no model
call, so the numbers cannot drift:

| Situation | Engine | Amount | Directions |
| --- | --- | --- | --- |
| Bhopal + ≥3 published provider prices | `pricing_engine` | Published prices per provider | Google Maps link per provider |
| Bhopal, no/too few published prices | `cost_engine` | Labelled model estimate (schedule × tier × facility type ±18%) | Google Maps link per facility |
| Any other city / state | `cost_engine` | Same labelled model estimate | Google Maps link per facility |
| Protocol with no CGHS/PM-JAY row | `cost_engine` | **None** (`no_verified_price`) | Facilities listed with directions |

```bash
curl -s -X POST localhost:8000/api/v1/assistant/chat -H 'content-type: application/json' \
  -d '{"message":"MRI karwana hai Patna me, kitna lagega aur kahan se karwau?"}'
```

```json
{
  "engine": "cost_engine",
  "answer": "Patna me MRI Brain Plain — model estimate …",
  "cards": [{
    "kind": "facility", "name": "Arvind Hospital", "city": "Patna", "state": "Bihar",
    "amount_text": "₹2,330–₹3,360", "price_nature": "modelled_estimate",
    "phone": "9771496911",
    "directions_url": "https://www.google.com/maps/dir/?api=1&destination=25.612207,85.1980334"
  }],
  "safety_flags": ["cost_engine", "pricing_from_model_estimate", "directions_from_directory"]
}
```

`price_nature` is one of `verified_price`, `modelled_estimate`, `no_price_data`. Cards live in the
message's stored `sources` JSON (marked `kind: "facility"`), so reopening a conversation keeps its
directions. "MRI me kitna time lagta hai" is a duration question and is not turned into a price.

`POST /assistant/chat/stream` accepts the same body and returns `text/event-stream`: a `meta` event
(`conversation_id`, `message_id`, `engine`, `language`), `delta` events carrying the answer produced by
the same guarded pipeline, and a final `done` event with `answer`, `sources`, `safety_flags` and
`disclaimer`. The deltas reconstruct the stored answer exactly; nothing is generated by the client.
`POST /assistant/chat` with `"regenerate": true` and a `conversation_id` replaces the last assistant
message instead of appending a duplicate exchange. `"voice_mode": true` is additive and asks for a
short, speakable answer (2–4 sentences, no lists); the normal text contract is unchanged.

The assistant distinguishes three outcomes: verified local records (prices/providers, quoted only
from the pricing engine or curated context), general health education (allowed, clearly labelled,
with uncertainty), and an explicit missing-data/provider message. Conversation history is supplied
to retrieval and the model, so short follow-ups ("Bhopal mein?", "sabse sasta kaun hai?") reuse the
previous service instead of starting over.

Chat history (authenticated):

- `GET /assistant/conversations` → `{conversations: [{id, title, language, message_count, preview, created_at, updated_at}]}`
- `GET /assistant/conversations/{id}` → full messages, as before (404 unless the caller owns it)
- `DELETE /assistant/conversations/{id}` → `204`; `404` if missing or owned by another user

The web client uses these for its sidebar, delete-with-confirmation and regenerate actions. No schema
change was required — the existing `ai_conversations` / `ai_messages` tables are reused.

### Reports storage

`POST /reports/upload` writes the original bytes to the `report_files` table (PostgreSQL BYTEA;
SQLite BLOB in development) instead of relying on Render's ephemeral disk. `GET /reports/{id}`
returns `file_available`; when an older row has lost its file, the response includes a clear
message and the UI offers to remove the stale entry. Downloads read from the database, with a
lazy migration for files still present under `backend/storage/`. No column on `medical_reports`
was altered; `init_db` creates the new table.

### Report reading is asynchronous

OCR no longer runs inside the upload request. `POST /reports/upload` stores the bytes, sets
`status=processing`, answers **201** and then reads the values in a background task. The body
keeps its old keys (`report`, `report_id`, `status`, `ocr`, `values`, `summary`) so an older
client still parses it, and adds `message`, `next_step` and `poll_after_seconds`.

Read the result with `GET /reports/{id}`:

| Status | Meaning | What the client does |
| --- | --- | --- |
| `processing` | the OCR task is running (`processing: true`, `poll_after_seconds: 3`) | poll every ~3 s |
| `processed` | values and summary are in `extraction` | show the table |
| `needs_manual_text` | no engine could read the file, or the instance restarted mid-read | offer manual entry and `POST /reports/{id}/process` |
| `file_missing` | no stored bytes (legacy local-disk row) | ask for a re-upload |

`POST /reports/{id}/process` (202) reads a stored report again and returns the same body as the
upload. It is owner-only, and it is what the "Read the file again" button calls. A `processing`
row older than `STALE_PROCESSING_SECONDS` (180 s) is reported as `needs_manual_text` — a restart
must never leave a patient watching a spinner, and PulseLine never guesses a value it could not
read.

### Voice

- `POST /voice/transcribe` — multipart `file` (WAV, MP3, M4A/MP4, AAC, FLAC, OGG/Opus, AIFF, AMR,
  WMA or WebM; max 30 seconds and 8 MB), optional `?language=hi|en|hinglish|…`. Returns
  `{transcript, language_code, model, request_id, mime_type}`.
- `POST /voice/synthesize` — `{text, language}` → `{audio_base64, mime_type: "audio/wav", model,
  speaker, language_code, request_id}`.
- `GET /voice/status` — public capability probe used by both clients. Includes `missing_env` (names
  only) and the STT/TTS limits; it never exposes a key.
- `GET /voice/unavailable` — explains the fallback in words when Sarvam is absent.

Status codes: `503 provider_unavailable` means `SARVAM_API_KEY` is missing or Sarvam is unreachable;
`502 provider_error` means Sarvam was reached but rejected the request (bad key → 403, bad
speaker/audio → 400, rate limit → 429). The 502 message contains Sarvam's own reason, never the key.

The web chat keeps Sarvam as the primary path for both directions: `/voice/transcribe` feeds the
composer, and `/voice/synthesize` plays answers. Recording stops automatically at 30 seconds because
the synchronous Saaras endpoint rejects longer clips.

The assistant page exposes a full-screen **Voice Mode**. On browsers with `SpeechRecognition`
(Chrome/Android, recent Safari) it opens **Live** mode: partial captions are rendered while the
user speaks, and the final text is posted to `/assistant/chat` with `voice_mode: true`; spoken
answers still use `/voice/synthesize`. This path uses the browser’s speech service and does not
upload audio to PulseLine for transcription. On other browsers it falls back to the Sarvam
hands-free loop in `web/components/voice/VoiceMode.tsx`: silence detection ends each turn, audio is
transcribed by `/voice/transcribe`, and playback completion resumes listening. Both modes are
honest about their provider; if Sarvam TTS is unconfigured the answer remains as text.

TTS constants: model `bulbul:v4-flash`, `language_code` (the REST field), 22,050 Hz WAV. Speakers are
v4 persona IDs chosen per language: `simran_hi_conversation` (Hindi), `simran_en_customer` (English),
`simran_enhi_customer` (Hinglish). v3 names such as `meera` are rejected with HTTP 400. Override the
voice with `SARVAM_TTS_SPEAKER`, but the speaker must belong to the selected model.

### Plans and money

- `GET /plans`, `POST /plans`, `POST /plans/{id}/items`, `PUT /plans/{id}/items/{item_id}`
- `GET /expenses`, `POST /expenses`, `PUT /expenses/{id}`, `DELETE /expenses/{id}`
- `GET /plans/{id}/export.csv`, `GET /plans/{id}/export.pdf` (binary)

### Reports

`POST /reports/upload` (multipart, `language`) → status `processed`, `processed_manual` or
`needs_manual_text`. `POST /reports/{id}/extract-text` accepts typed values. `POST
/reports/{id}/summarize` regenerates the explanation. `GET /reports/{id}/download-token` returns
a token accepted by `GET /reports/{id}/download?token=…` (TTL ≤ 600 s).

### Admin

Admin routes require an `admin` role and are audited. Highlights:

- `POST /admin/pricing` add a manually researched record (source URL mandatory)
- `POST /admin/pricing/{id}/verify` `{action: "verify"|"reject"|"expire", comment}`
- `GET /admin/pricing/{id}/history` full audit trail
- `POST /admin/quotes/{id}/approve` turns a patient quote into `verified_quotation`
- `POST /admin/models/train` runs the training pipeline and returns the honest status
- `GET /admin/verification-statuses`, `/admin/sources`, `/admin/audit-logs`, `/admin/ai-monitor`

### Family sharing (read-only)

An owner invites a relative; the relative gets their own account and can only **view** the three data
classes the owner ticks. Full contract, error table and security notes:
[`docs/FAMILY_SHARING.md`](FAMILY_SHARING.md).

```bash
# owner: send an invitation — the token is returned exactly once
curl -X POST .../api/v1/family/invites -H "Authorization: Bearer $OWNER" \
  -H 'content-type: application/json' -d '{"email":"relative@example.in"}'
# → 201 {"invite_id":"…","token":"…","invite_path":"/accept-invite?token=…","expires_at":"…"}

# the invited person: create the account and receive a normal session
curl -X POST .../api/v1/family/invites/accept \
  -H 'content-type: application/json' \
  -d '{"token":"…","full_name":"Asha Verma","password":"Asha12345"}'
# → 200 {"status":"created","tokens":{…},"owner":{…},"permissions":{…}}

# the member reads what was shared
curl .../api/v1/family/shared/$OWNER_ID/reports -H "Authorization: Bearer $MEMBER"
# → 200 {"owner":{…},"read_only":true,"shared":true,"reports":[…]}
```

`GET /family/shared/{owner_id}/{reports|plans|appointments}` answers `403` with the specific message
("The account owner has not granted access to care plans.") when that class is switched off, so a
client can render that tab as unavailable instead of failing the whole page. There is no write
endpoint: shared records cannot be edited, deleted or downloaded from the member's account.

## Status codes we deliberately use

| Code | Meaning here |
| --- | --- |
| 200 with `status: insufficient_verified_data` | Not enough attributable data — a valid answer |
| 422 | Validation failed (weak password, negative price, missing source URL) |
| 429 | Rate limited |
| 503 | Optional dependency (Sarvam, storage) not configured — never a silent fake success |
