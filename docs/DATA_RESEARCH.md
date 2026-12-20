# Data research — what we verified, and what we did not

Collected 2026-12-20 for Bhopal, Madhya Pradesh. Every price row in
`backend/app/data/seed/pricing_records.json` carries a source URL, source type, retrieval date,
verification status, confidence and collector notes. Nothing in the estimator exists without
such a row.

## Sources used (11 registered)

| Source | Type | What it gave us | Trust treatment |
| --- | --- | --- | --- |
| Choice Pathlab (`choicepathlab.com`) | Official website | MRI 20, CT 10, ultrasound 8, pathology 15 published rows with standard **and** ~40% discounted columns | `official_verified` for the published figure; discount stored separately |
| MRI Bhopal (`mribhopal.com`) | Official website | CT head ₹2,500, HRCT chest ₹5,500, CT abdomen/pelvis ₹6,500, CT PNS ₹5,000, plus category "starts from" figures | Official but partly self-labelled "Estimated Price" → `official_published` / category-level, flagged non-protocol-specific |
| Medifee (3 centre pages) | Third party | Mediscan TT Nagar, Sanket MP Nagar, Venus Shivaji Nagar — CT/MRI/USG figures | `third_party_unverified`, never counted toward official share |
| RKMCHRC | Official website | Department descriptions only | **No price rows inserted** — the site publishes no price table |
| Diwakar Specialty Hospital | Third party | CT ₹2,600, CBC ₹250 referenced in our research notes | Remains **unverified at source**; not promoted |
| Madhya Pradesh health dept., NABH/NABL directories | Reference | Facility legitimacy, accreditation context | Context only, no prices |

## What the database contains

- **19 providers** — hospitals, imaging centres and labs, each with a `listing_status`
  (`active_priced`, `active_unpriced`, `research_target_no_verified_source`).
- **81 services** across MRI, CT, ultrasound, X-ray, pathology, cardiac and procedures.
- **74 price records** → catalogue coverage **70.4%**. The remaining 29.6% intentionally have
  no price and return "insufficient verified data".
- **11 sources**, **12 knowledge documents** for the assistant.

Prices that survive estimation today (executed behaviour):

| Service | Range | Expected | Confidence | Providers |
| --- | --- | --- | --- | --- |
| MRI brain plain | ₹4,098 – ₹6,000 | ₹6,000 | Medium | 4 |
| MRI brain with contrast | ₹8,500 – ₹9,000 | ₹8,500 | Low | 2 distinct providers |
| CT brain plain | ₹1,704 – ₹2,500 | ₹2,500 | Medium | 5 |
| USG whole abdomen | quoted from live records | — | Medium | — |
| CBC, HbA1c | **insufficient_verified_data** | — | — | price published only as third-party single rows |
| Procedures (e.g. dialysis session) | **no_price_data** | — | — | — |

## Gaps we are not papering over

1. No government-mandated price list is published for private Bhopal hospitals; CGHS/MP state
   rates apply to empanelled facilities and are not the market rate.
2. Most hospitals do not publish prices. Their absence is recorded as
   `research_target_no_verified_source`, not filled with an estimate.
3. Medifee figures may be stale or promotional; they are always shown with the third-party badge.
4. X-ray and a few ultrasound protocols could not be scraped from the official pages we were
   permitted to read; those service keys stay unpriced.
5. Doctor-level fees, package prices (surgery bundles) and ICU day rates are **not** in this
   dataset. Do not infer them from the test prices.
6. Extraction was manual/assisted, not a crawler farm: we respected robots and terms, and used
   public pages only. No login walls were bypassed.

## Reproducing

```bash
cd backend
python -m app.scripts.build_research_dataset   # regenerates JSON with provenance
python -m app.scripts.seed                     # idempotent upsert into the database
python -m app.ml.train_cost_model              # reports insufficient_data below 300 rows
```

`GET /api/v1/costs/data-quality` and `GET /api/v1/admin/sources` expose the same provenance to
the UI, so a patient can see exactly which URL a number came from.
