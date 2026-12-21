# Healthcare data ingestion (hospitals + medical rates)

_Last run: 2026-12-20. The numbers in this document are the actual output of the script, not a
projection. The raw government files are in `data/raw/` (git-ignored); cleaned backups and the
manifest are in `data/processed/`._

## 1. Existing storage that was reused

The repository already has one storage layer and the script writes into it; no second database
was created.

| Layer | Existing implementation | What the ETL does |
| --- | --- | --- |
| Database config | `backend/app/config.py` → `DATABASE_URL` (SQLite locally, PostgreSQL/Neon/Supabase in production) | Reads the same environment variable. No credential is hardcoded. |
| ORM | SQLAlchemy 2 `backend/app/models/entities.py`, `Base.metadata.create_all` via `init_db()` | Adds two models to the same metadata: `hospitals`, `medical_rates`. |
| Curated Bhopal data | `providers`, `services`, `pricing_records`, `pricing_sources` | **Untouched.** A national directory row is not allowed to silently become a price-comparable Bhopal provider. |
| Cache | No Redis in this repository; rate limiting is in-process, with an interface designed to swap to Redis | If `REDIS_URL` is set, writes the requested lookup keys. Otherwise reports `not_configured`; nothing is faked. |
| Seed backups | `backend/app/data/seed/*.json` | Read as an additional real Bhopal source (19 providers, 74 published prices). |

Why `hospitals` / `medical_rates` instead of reusing `providers` / `pricing_records`:

- `providers` is the **curated, Bhopal-only** discovery table. Bulk-loading 30,000 NHP rows into it
  would change `/hospitals`, `/comparison` and the estimator without any price provenance.
- `pricing_records` is a **provider-specific published price**. CGHS/PM-JAY are scheme reference
  schedules; mixing them into provider comparison would create a fake “provider” or a misleading
  city average.
- Both new tables live in the **same database**, use the same session/engine and have source URLs.

## 2. Tables

### `hospitals`

`external_id` (unique), `name`, `hospital_category`, `care_type`, `ownership`, `address`, `city`,
`district`, `state`, `pincode`, `phone`, `emergency_phone`, `email`, `website`, `lat`, `lon`,
`geo_precision`, `specialties` (JSON), `facilities` (JSON), `accreditation`, `beds`,
`established_year`, `source_name`, `source_url`, `source_retrieved_at`,
`verification_status`, `raw_payload` (JSON), timestamps.

Deduplication: `external_id` (e.g. `aikosh_hospitals:1`). Bad coordinates are kept as `NULL` with
`geo_precision = missing | unparseable | out_of_range | null_island`; the row is not dropped just
because the source's coordinate field is `Error`.

### `medical_rates`

`source_name`, `source_url`, `code`, `procedure_name`, `category`, `specialty`, `base_amount`,
`amount`, `currency`, `unit`, `city_tier`, `accreditation`, `ward`, the three applied multipliers,
`multiplier_policy`, `source_amounts` (JSON), `inclusions`, `notes`, `is_indicative`, timestamps.

Deduplication: `(source_name, code, procedure_name)` exactly as requested.

Categories are restricted to **`consultation`, `lab_test`, `imaging_scan`, `surgery`, `room_rent`**.
`amount` is the Bhopal default (Tier **Y**, NABH, semi-private); `base_amount` is the published
schedule amount and is never overwritten. Every row has `is_indicative = true`.

## 3. Official multipliers

Applied to scheme rows only (`multiplier_policy = cghs_2025_reference`):

```
tier:          X = 1.00 | Y = 0.90 | Z = 0.80
accreditation: non-NABH = 0.85 | NABH = 1.00 | Super Speciality = 1.15
ward (IPD):    General = 0.95 | Semi-Private = 1.00 | Private = 1.05

amount = base_amount × tier × accreditation × ward
```

CGHS rule 2(e) says consultations, investigations, radiotherapy and day-care/minor procedures do
not vary by ward. The script therefore applies the ward factor only to `surgery` (IPD) rows. The
Annexure-III room/ICU table is exact (`multiplier_policy = exact_schedule`) because those charges
are already quoted per ward.

Provider-published Bhopal prices (`multiplier_policy = none_provider_published`) are **not**
multiplied: they are already the provider's actual quote. Discounting them again would understate
the price a patient will be asked to pay.

CGHS rows use the **NABH Tier-I semi-private** column as `base_amount`; the non-NABH and Super
Speciality columns are preserved in `source_amounts`. This is why the derived non-NABH value
matches the PDF (e.g. `LB001`: 100 NABH → ×0.85 = 85, PDF non-NABH = 85).

PM-JAY package amounts are national HBP 2022 package amounts. The script stores them with a
CGHS-style tier/accreditation reference factor for a single comparable Bhopal value, but the note
on every PM-JAY row says this is **not** an NHA-published Tier-Y rate. `is_indicative` is true.

## 4. Sources and status on this run

| Source | Status | Rows |
| --- | --- | ---: |
| AIKosh National Hospital Directory (geo-coded) | Ingested from public mirror (official host unreachable here) | 30,273 |
| PulseLine curated Bhopal seed | Ingested (additional real Bhopal rows) | 19 |
| CGHS revised rates (03.10.2025) | Ingested; 1,998 table rows + 5 Annexure-III charges | 2,003 |
| PM-JAY HBP 2022 master | Ingested from public extracted CSV; 201 blank amounts skipped | 1,401 |
| Bhopal provider published prices | Ingested from existing seed | 74 |
| Dataful HMIS facility table | **Skipped: aggregate counts only** | 0 |
| Kaggle Hospitals in India | **Skipped: login/CAPTCHA** | 0 |
| Kaggle Readmission 2015–2024 | **Skipped: login/CAPTCHA; synthetic billing is not a verified price** | 0 |
| ABDM HFR | **Skipped: schema/API reference only, no bulk records** | 0 |
| CGHS quick-lookup portal | **Skipped: HTML duplicate of the master PDF** | 0 |
| CGHS radiology PDF | **Skipped on this run: host blocked; parser ready for `data/raw/cghs_radiology_2023.pdf`** | 0 |
| CGHS Bhopal PDF | **Skipped on this run: host blocked; parser ready for `data/raw/cghs_bhopal_2024.pdf`** | 0 |

The exact URLs and manual-download instructions are in `data/raw/README.md` and in the script's
`SOURCES` tuple. The manifest records every outcome, so a skipped source cannot be mistaken for
an ingested one.

## 5. Run

```bash
# From the repository root. Uses the existing DATABASE_URL.
python scripts/ingest_healthcare_data.py                 # download missing sources, ingest
python scripts/ingest_healthcare_data.py --skip-download # use ./data/raw only
python scripts/ingest_healthcare_data.py --dry-run       # parse + backups, no DB writes
python scripts/ingest_healthcare_data.py --allow-mirrors # only if a government host blocks you
```

The script prints: detected backend/database (password redacted), existing curated tables,
hospitals total, Bhopal count, states, coordinate coverage, rates per category, rows per source,
`is_indicative` status, skipped URLs with manual action, invalid/missing price counts, backups and
manifest path.

### Production runs

Do not point the bare command above at production. Use the guard-railed wrapper, which refuses
non-Neon/non-TLS URLs, requires a verified Neon branch/PITR snapshot reference, requires the exact
three input hashes, holds an advisory lock and verifies curated-table hashes before and after:

```bash
python scripts/production_ingest.py --preflight --raw-dir data/raw
python scripts/production_ingest.py --execute \
  --expected-fingerprint sha256:<from preflight> \
  --backup-kind neon_branch --backup-ref br-<id> \
  --backup-verified-at 2026-12-20T18:00:00Z \
  --raw-dir data/raw --processed-dir data/processed-prod-2026-12-20
```

The wrapper never prints the database URL, password or exception text. See
`docs/PRODUCTION_DEPLOYMENT_REPORT.md` for the exact production blocker and the full runbook.

## 6. Results of the 2026-12-20 run

```
Detected storage: SQLAlchemy SQLite (DATABASE_URL=sqlite:////tmp/pulse_ingest.db, password redacted)
Hospitals ingested: 30,292
  Bhopal: 165
  states/UTs: 36
  with valid source coordinates: 10,849
  AIKosh/NHP rows: 30,273; curated Bhopal rows: 19
Medical rates ingested: 3,478
  consultation: 5
  lab_test:     505
  imaging_scan: 282
  surgery:     2,673
  room_rent:     13
  CGHS: 2,003; PM-JAY: 1,401; provider-published: 74
  every row is_indicative = true
```

The database was opened again after a second run: still 30,292 hospitals and 3,478 rates, i.e. the
upsert is idempotent.

## 7. Searching the ingested data

The ingested rows are exposed through two public read endpoints on the existing API:

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/hospitals/search?q=&city=&state=&limit=&offset=` | Paginated search over `hospitals`; `q` matches name, city, district, state and pincode. Limit 1–50. |
| `GET /api/v1/hospitals/search/cities?q=&limit=` | City/district labels with row counts, plus `total_cities` and `total_hospitals` for the directory header. |

The web app has a **Hospital directory** page at `/app/directory`. It debounces the search box,
shows up to 20 rows per page, links every row to its `source_url`, and labels the data as an
unverified directory listing rather than a price or quality claim. The API adds
`is_verified: false` and `verification_label: "Unverified directory listing"` to every row, and the
response has no price, rating, doctor or availability fields. The Bhopal-specific
**Find care** page still uses the curated `providers` table (prices, localities, directions);
the national directory is deliberately kept separate.

Verified against a scratch SQLite database loaded from `data/processed/` (30,292 hospitals,
703 city/district labels, 36 states/UTs):

```
q=Bhopal       → 168 rows (165 have city exactly "Bhopal"; the rest match district/name)
city=Indore    → 244 rows
q=462001       → 45 rows
q=Mumbai       → 1,317 rows
```

If `/app/directory` returns no rows while the header says 0 listings, the ingestion command has
not been run against that database yet. `init_db()` creates the empty `hospitals` table on
startup, but it does not import data; run `scripts/ingest_healthcare_data.py` with the production
`DATABASE_URL`.

## 7a. Loading the committed backups (no download needed)

`scripts/ingest_healthcare_data.py` parses the government sources from `data/raw` and then writes both the
cleaned backups (`data/processed/*.jsonl.gz`) **and** the database rows. The backups are committed, the sources
are not, so any environment that cannot reach `aikosh.indiaai.gov.in` (CI, a Vercel build, a sandbox) ends up
with the 30,292 directory rows on disk and an empty `hospitals` table — the "National directory" surface then
renders as empty while the data looks present.

Use the loader for those environments:

```bash
python scripts/load_processed_directory.py --dry-run      # expect 30,292 hospitals / 3,478 rates
python scripts/load_processed_directory.py                # upsert into hospitals + medical_rates
python scripts/load_processed_directory.py --limit 500    # debug
python scripts/load_processed_directory.py --skip-rates   # hospitals only
```

It reads only the committed backups, upserts on the same keys as the ETL (`external_id`; then
`source_name` + `code` + `procedure_name`), never deletes a row, never touches `providers` /
`pricing_records` and **creates no price**. Running it twice changes nothing. It prints the processed-file
hashes, the parsed/dropped counts, Bhopal and state coverage, and the resulting table totals.

## 7b. Promoting the directory into the provider registry

`providers` is the table every product surface reads (discovery, compare, quote requests,
admin price entry). To let every one of the 30,292 directory facilities appear there — and to
give the estimator a city/state/service picker over the whole country — run:

```bash
cd backend
python -m app.scripts.import_directory_providers --dry-run     # count first
python -m app.scripts.import_directory_providers               # ~30k rows, batched commits
python -m app.scripts.import_directory_providers --undo        # remove them again
```

The script is idempotent (slug `dir-<external_id>`), keeps the source URL and retrieval date on
every row, and sets `listing_status = "directory_listing"`. **It creates no price record.** Every
price surface (`GET /hospitals`, `/hospitals/nearby`, recommendations, `/costs/catalog`
localities, the RAG provider index and the admin provider list) excludes
`directory_listing` rows unless explicitly asked (`?include_directory=true`), so the 19
curated Bhopal providers and their 74 price records stay exactly as they were.

### Costs for the whole country — modelled, never fabricated

`GET /api/v1/costs/modelled` computes a per-facility indicative amount from the published
CGHS/PM-JAY schedule × city tier × facility type, returns it with `price_nature =
"modelled_estimate"` and the label *"Modelled estimate — not a published price"*, and attaches a
Google Maps directions link to each facility. Nothing is written to `pricing_records`, so no
directory row can ever look like a facility that published a price. Protocols with no
comparable schedule row return `status: "no_benchmark"` instead of borrowing another rate.

## 8. Honest limitations

- **Not all 2,584 CGHS procedures:** the publicly reachable PDF contains the Tier-I table with
  1,998 rows plus Annexure-III charges. The remaining procedures/Tier-II/III tables are not in
  this copy. The script reports the parsed count; it does not claim 2,584.
- **Only 1,401 of 1,602 PM-JAY rows have a positive package amount.** 201 blank/zero amounts were
  skipped and counted, not filled with a guess.
- **Bhopal-specific CGHS PDF and radiology PDF were not downloadable from this sandbox.** Parsers
  exist; put the PDFs in `data/raw/` and rerun. Bhopal still receives the Tier-Y 0.90 factor on
  the main schedule, but the city-specific 2024 table is not claimed as ingested.
- **Dataful is not a hospital directory.** It publishes district/facility-type counts; creating
  named hospitals from it would be fabrication, so it is skipped with the reason in the report.
- **Kaggle readmission is synthetic billing.** It was deliberately not ingested as a rate source.
- **Coordinate quality is the source's.** 19,430 rows have an unusable coordinate string; they
  are stored with `NULL` coordinates and counted under `hospitals.bad_coordinates_kept`. The
  source also contains a few clearly misplaced coordinates (e.g. a Bhopal-named row with a
  Bengaluru point). The script preserves the source value and marks precision; it does not
  geocode or invent a better point.
- **No production deployment was performed.** The run above is a fresh SQLite QA database; the
  same command with `DATABASE_URL` pointed at the production PostgreSQL will upsert into Neon.
- **Redis was not present**, so no cache keys were written. With `REDIS_URL` set and the `redis`
  package installed, the script writes `hospitals:city:<city>`, `rates:category:<cat>` and
  `estimate:<tier>:<accreditation>:<code>` (TTL 24 h) and reports the counts.
