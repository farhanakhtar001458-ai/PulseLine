# Known limitations and unverified-data report

_Last updated 2026-12-21. This document is deliberately blunt: it lists what does not work,
what is unverified, and what must not be claimed. The complete gap ledger — including missing
product flows and operations — is [`GAPS.md`](./GAPS.md)._

## 1. Data that is unverified or absent

| Item | State | Consequence |
| --- | --- | --- |
| Diwakar Specialty Hospital CT ₹2,600 / CBC ₹250 | Seen in research notes, **not confirmed on an attributable page** | Not promoted to verified; may appear only as third-party context |
| RKMCHRC prices | Site publishes departments but **no price table** | Zero price rows for RKMCHRC |
| X-ray prices | Official pages did not expose a per-protocol table | X-ray services stay unpriced |
| Doctor consultation fees, surgeon fees, ICU/day, surgery packages | Not collected | Never estimated; the planner lets the patient enter a real quote |
| Bed / ICU / ambulance availability | No live feed exists | Emergency page says so explicitly; no fake availability |
| Medifee centre figures | Third-party, unverified, may be stale | Always badged `third_party_unverified`; cannot lift confidence above Medium |
| Google ratings / reviews | Not ingested | Finder shows no star ratings |
| Facility accreditation for every provider | Partial | Only where a source confirmed it |

The seeded demo prices are **real published figures from the cited pages**, not synthetic
numbers. The only synthetic content is the demo patient's plan/appointment history, which is
labelled as demo data in the UI and README.

### Coverage outside Bhopal (estimator location selector)

The estimator lets a user pick **Bhopal**, **any state/UT** or **all India**. What changes:

- **Bhopal** keeps the original contract: a min/expected/max range built only from attributable
  provider price records (≥ 3 fresh providers, otherwise `insufficient_verified_data`).
- **Any other state / all India** deliberately produces **no local range**, because zero
  provider price lists exist outside Bhopal. It returns the closest **CGHS/PM-JAY government
  schedule row** (`procedure_name`, `code`, `amount`, `unit`, `source_url`, labeled
  `Government reference rate`) plus the number of directory facilities listed in that state
  (and how many publish a matching speciality), with up to five sample rows.
- The government amounts are a **national schedule** computed at the recorded tier-Y / NABH /
  semi-private multipliers. They are not state-specific and they are not a hospital quote; the
  UI says so next to every figure. Two schemes (CGHS vs PM-JAY) can differ by an order of
  magnitude for the same procedure — both are shown, labeled with their own source.
- Matching is deterministic keyword/anatomy matching, not a model. **71 of 81 catalogue
  protocols** map to a schedule row. The remaining ten return `match_quality: "none"` with no
  amount rather than borrowing another procedure's rate: `mri_brain_screening`,
  `mri_brain_epilepsy`, `mri_brain_stroke`, `mri_whole_abdomen`, `mrcp`, `ct_whole_body`,
  `usg_upper_abdomen`, `usg_lower_abdomen`, `usg_nt_scan`, `xray_digital`.
- Directory counts are unverified listings (AIKosh/NIHFW as published), not operational or
  priced facilities.

## 2. Model status

- Training set: **74 attributable records**, threshold for a trustworthy model: **300**.
- Last run: `status = insufficient_data`, dataset `bhopal-2026-12-20-n74`.
- XGBoost 3.2 **is** installed and the pipeline fits it as a benchmark:
  MAE ₹965.07, RMSE ₹2,058.44, R² 0.4021 on 19 held-out rows
  (`cost_model_benchmark.joblib`, `used_for_predictions: false`). The sklearn median baseline
  scores MAE ₹1,704.47 / R² 0.239.
- The statistical pricing engine remains authoritative. No ML number is shown to patients while
  the registry says `insufficient_data`.

## 3. Services not configured in this deployment

| Capability | Status | Behaviour |
| --- | --- | --- |
| Gemini 2.0 Flash | `optional_not_configured` | Assistant answers from local knowledge/pricing and labels itself `grounded_kb_fallback` |
| Gemini embeddings | `optional_not_configured` | 768d offline multilingual hashing is used and labelled `local_multilingual_hash_v2` (not a neural model) |
| Sarvam Saaras v4 STT | `optional_not_configured` | `/voice/transcribe` → 503 when the key is absent, 502 with Sarvam's reason when it rejects the audio; clients keep text input available (no substitute speech provider) |
| Sarvam Bulbul v4 Flash TTS | Same | `/voice/synthesize` → 503 when absent, 502 on a rejected key/speaker; no substitute TTS provider, text stays available |
| Google Maps Platform | Not configured | Distances use haversine from locality centroids (±1–2 km error) |
| S3 storage | Not configured | Report bytes are stored in PostgreSQL (`report_files`, BYTEA) so Render restarts do not orphan them; legacy local files under `backend/storage/` are migrated on first read |
| FCM push | Not configured | Reminders are stored and shown in-app only |
| Sarvam Vision OCR | Endpoint not provisioned | PaddleOCR PP-OCR v4 models run locally via RapidOCR/ONNX and are labelled as such |

## 4. Platform constraints

- **Database**: the default and the test suite use SQLite. The application was also executed
  against a real **PostgreSQL 16.2 + pgvector 0.6.2** server booted from the `pgserver` wheel:
  all tables created, seeded, 12 vectors written to `knowledge_vectors` with an HNSW cosine
  index, and retrieval served by `pgvector_cosine`. The unified RAG migration was applied
  twice to that server; `embedding_vec`, generated `search_vector`, HNSW and GIN indexes were
  present and hybrid retrieval returned `backend=pgvector`, `vector_used=true`. **PostGIS is
  not included** in that build, so `infra/db/postgres_init.sql` (PostGIS + RLS) is reviewed
  but not executed; distances use haversine in Python. Row-level policies are still
  application-enforced and tested on SQLite.
- **Unified RAG is not production-indexed yet.** The schema and pipeline are additive and
  locally verified; the production dry run, migration, bulk embedding run and post-deploy
  smoke tests remain approval-gated. Until indexing runs, the assistant uses the existing
  12-document knowledge path as a fallback. `text-embedding-004` is a legacy model; changing
  the embedding model requires a planned re-index because vectors from different models are
  not comparable.
- **Mobile**: TypeScript is type-checked; a device/APK build was **not** produced here (no
  Android SDK / EAS credentials). Expo config and EAS profile are included.
- **OCR**: text-layer PDFs use pypdf; images and scanned PDFs use PaddleOCR PP-OCR v4 models
  through RapidOCR + ONNX Runtime (offline). Extreme blur, handwriting and non-Latin-only
  layouts can still fail and fall back to manual entry, which remains the honest path.
- **Scraping**: performed manually from public pages; no crawler, no anti-bot bypass. A manual
  price-entry workflow exists in the admin API.
- **Render free-tier cold start**: the Vercel rewrite can return an HTML 502 while the backend
  wakes. The reports client retries idempotent GETs three times and shows a named "backend
  starting" message plus a Retry button. Uploads are **not** auto-retried (to avoid duplicate
  reports). Since the OCR moved out of the upload request (see `docs/REPORT_OCR_PIPELINE.md`),
  the 201 no longer waits for the engine, so a slow or cold instance cannot turn a saved file
  into an error; if a 502 still hits, the page refreshes the list before asking for the file
  again, because the row may already be stored.

## 5. Clinical and legal boundaries

- PulseLine does not diagnose, prescribe, dose, or triage beyond "call 108/112".
- Report summaries explain printed values; they are not interpretations of disease.
- **DPDP Act 2023**: consent capture, purpose limitation, deletion and audit are implemented as
  engineering controls. This is **not** a legal compliance certification, and no DPDP audit has
  been performed. A DPIA and counsel review are required before production use with real PHI.
- No medical-device claim (CDSCO) is made. This is navigation software, not a diagnostic device.

## 6. Reliability caveats

- Pricing depends on the last verification date; records older than the freshness window drop
  out of estimates, which can legitimately make a range disappear.
- The rate limiter is in-process (per worker). Behind multiple workers, use Redis.
- JWT refresh tokens are stateless; revocation relies on short expiry and account deletion.
- The web app's landing page reads live data at request time; if the API is down it renders a
  degraded state rather than a cached price.

## 7. What would make this production-ready

1. 300+ attributable price records with two-source corroboration, including government rate
   cards where they apply.
2. PostgreSQL with PostGIS + pgvector, RLS enabled and tested, managed backups.
3. Gemini, Sarvam and Maps keys in the server environment with cost/latency monitoring.
4. Tesseract or a managed OCR service plus human review queue for abnormal values.
5. DPIA, consent copy review by counsel, and a security assessment (SAST/DAST, pen test).
6. A signed EAS Android build tested on low-end devices in Hindi.
