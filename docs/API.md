# API

Base URL: `http://localhost:8000/api/v1` (dev) · the web app proxies `/api/v1/*` so the browser
only talks to its own origin.

Full generated route table: [`API_ROUTES.md`](./API_ROUTES.md) (88 JSON routes, 16 groups).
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

### Assistant

```bash
curl -s -X POST localhost:8000/api/v1/assistant/chat \
  -H 'content-type: application/json' \
  -d '{"message":"MRI brain ka kharcha kitna hai?"}'
```

Response fields: `answer`, `language`, `engine` (`pricing_engine` / `grounded_kb_fallback` /
`llm_grounded`), `safety_flags`, `sources[]`, `conversation_id`, `message_id`.
Emergency messages return `safety_flags: ["emergency_escalation"]` with 108/112 and no model call.

### Voice

- `POST /voice/transcribe` — multipart `file`, requires AI consent. 503 when Sarvam is absent.
- `POST /voice/synthesize` — `{text, language}` → base64 audio. 503 when absent.
- `GET /voice/status` — public capability probe used by both clients.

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

## Status codes we deliberately use

| Code | Meaning here |
| --- | --- |
| 200 with `status: insufficient_verified_data` | Not enough attributable data — a valid answer |
| 422 | Validation failed (weak password, negative price, missing source URL) |
| 429 | Rate limited |
| 503 | Optional dependency (Sarvam, storage) not configured — never a silent fake success |
