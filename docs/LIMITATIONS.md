# Known limitations and unverified-data report

_Last updated 2026-12-20. This document is deliberately blunt: it lists what does not work,
what is unverified, and what must not be claimed._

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

## 2. Model status

- Training set: **74 attributable records**, threshold for a trustworthy model: **300**.
- Last run: `status = insufficient_data`, MAE ₹1,704.47, R² 0.239, version `20261220.0957`.
- The statistical pricing engine is authoritative. ML bands are not shown to patients while the
  registry says `insufficient_data`.
- XGBoost/CatBoost are not installed in this environment; the pipeline prefers them when
  available and falls back to scikit-learn `HistGradientBoostingRegressor`, recording which
  algorithm was actually used.

## 3. Services not configured in this deployment

| Capability | Status | Behaviour |
| --- | --- | --- |
| Gemini 2.0 Flash | `optional_not_configured` | Assistant answers from local knowledge/pricing and labels itself `grounded_kb_fallback` |
| pgvector embeddings | Table/columns exist; embeddings not generated without Gemini | Retrieval uses deterministic lexical/cosine fallback over 12 documents |
| Sarvam Saaras v4 STT | `optional_not_configured` | `/voice/transcribe` → 503 with reason; clients fall back to text/browser dictation |
| Sarvam Bulbul v4 Flash TTS | Same | `/voice/synthesize` → 503; web falls back to `speechSynthesis` |
| Google Maps Platform | Not configured | Distances use haversine from locality centroids (±1–2 km error) |
| S3 storage | Not configured | Reports stored on local disk under `backend/storage/` |
| FCM push | Not configured | Reminders are stored and shown in-app only |
| Tesseract OCR | Not installed | Image reports return `needs_manual_text`; user types printed values |

## 4. Platform constraints

- **Database**: development and tests run on SQLite. PostGIS geometry columns, `vector`
  columns and row-level security are provided as SQL (`infra/db/postgres_init.sql`) but were
  **not executed against a live PostgreSQL instance** in this environment. Application-level
  authorization is enforced in FastAPI instead, which is what the tests exercise.
- **Mobile**: TypeScript is type-checked; a device/APK build was **not** produced here (no
  Android SDK / EAS credentials). Expo config and EAS profile are included.
- **OCR**: only PDFs with a text layer are parsed automatically (pypdf). Scanned images need a
  real OCR engine or manual entry.
- **Scraping**: performed manually from public pages; no crawler, no anti-bot bypass. A manual
  price-entry workflow exists in the admin API.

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
