# Production deployment audit — All-India Hospital Directory

**Date:** 2026-12-20
**Branch:** `arena/915860a6-pulseline`
**Target:** production API `https://pulseline-api.onrender.com`, production web
`https://pulseline-seven.vercel.app`, production PostgreSQL (documented as Neon)
**Status:** **BLOCKED BEFORE ANY PRODUCTION WRITE. No migration, ETL run, backup or SQL was executed
against production.** The production database has no hospital rows before or after this audit.
A guard-railed production workflow (`scripts/production_ingest.py`) was added and unit-tested in this
branch, but it has **not** been run against production and cannot be until the access and backup
requirements in section 4 are met.

This report records only what was observed or executed. Where a fact could not be verified, it says
so instead of filling the gap.

---

## 1. Production inventory before the audit

Observed at **16:58 UTC on 2026-12-20** through the public production API. The Render service was
asleep; the first request returned the Render wake-up page (503) and the next request after startup
returned JSON.

| Check | Observed value |
| --- | --- |
| Production API health | `status=degraded` only because `cost_model=not_trained`; `database=ok` |
| Database engine evidence | `vector_store.backend=pgvector`; report storage `postgres_bytea`; therefore PostgreSQL, not SQLite |
| Curated pricing dataset | **74 price records, 19 providers, 81 services** |
| Knowledge vectors | 12/12 documents, 768 dims |
| `GET /api/v1/hospitals/search/cities` | `total_hospitals=0`, `total_cities=0` |
| `GET /api/v1/hospitals/search?q=Bhopal` | `total=0`, `results=[]` |
| Production web deployment | `main` at `80f43208b70ad34b45808e3aa3a568e8a9fa1045`, target `production`, `READY` |
| Production web `/app/directory` | HTTP 200, client redirects unauthenticated visitors to `/login` |
| Production web → API rewrite | `https://pulseline-seven.vercel.app/api/v1/hospitals/search/cities` returns the same 0 rows |

The API route exists and returns the expected response shape, which proves the `hospitals` table
exists with the columns required by the search query. Exact DDL, indexes, constraints, row counts of
`medical_rates`, users, appointments and other private tables could **not** be inspected because no
database connection or admin credentials were available. They were not modified.

The public Vercel project configuration exposes only `BACKEND_URL=https://pulseline-api.onrender.com`.
It does not contain the database URL.

---

## 2. Script audit (`scripts/ingest_healthcare_data.py`)

| Requirement | Finding |
| --- | --- |
| Writes only two tables | `hospitals` and `medical_rates`. Curated `providers`, `pricing_records`, `services`, `pricing_sources`, users, appointments, plans, reports and audit tables are never referenced by the ETL. |
| Destructive SQL | **None.** No `DELETE`, `DROP`, `TRUNCATE`, table rename or migration. `init_db()` calls SQLAlchemy `create_all()`, which only creates missing tables. |
| Duplicate prevention | Hospitals: unique `external_id`; rates: unique `(source_name, code, procedure_name)`. Rows are also deduped in memory before insert. |
| Upsert behavior | PostgreSQL `INSERT ... ON CONFLICT DO UPDATE` on those unique keys. Existing keys are updated in place; `id` and `created_at` are excluded from the update set. Rows not present in the source are left untouched. |
| Dry run | `--dry-run` still parses and writes the cleaned backup, but skips `init_db()` and both upserts. Verified against a staging DB whose SHA-256 did not change. |
| Environment credentials | `DATABASE_URL` and optional `REDIS_URL` are read only from the environment. The manifest redacts a database password. |
| Backup | Writes gzipped JSONL backups and a manifest to `--processed-dir` **before** touching the database. This is an export of the incoming dataset, **not** a database snapshot. |
| Scope of update | The upsert updates all non-key columns, including `updated_at` and `verification_status`. This is intentional for re-ingestion, but it means a future source change can change the label of an existing row with the same key. |
| PostgreSQL integer bounds | A PostgreSQL 16 rehearsal exposed a source row whose `Total_Num_Beds` exceeds 32-bit `INTEGER`; SQLite had silently accepted it. The parser now stores `NULL` and counts `hospitals.implausible_beds` (accepted range 1–100,000). Out-of-range `Establised_Year` values are likewise nulled and counted. No value is guessed. |

Conclusion: the ETL is non-destructive to curated tables and safe in principle to run after a real
database backup. The missing piece is production access, not script behavior.

### Label correction made during this audit

Directory rows are now explicitly marked unverified:

- ETL status for source rows: `unverified_directory` (previously `official_directory`).
- Curated Bhopal seed rows copied into the directory: `unverified_curated_seed`.
- API responses add `is_verified: false` and `verification_label: "Unverified directory listing"`
  for every row, including rows written before this label change.
- The web card shows an **Unverified listing** badge.
- Directory responses contain no `price`, `amount`, `rating`, `quality_score`, `doctors` or
  `availability` keys. The `hospitals` table has no price/rating/doctor columns.

---

## 3. Staging test (SQLite, production-like schema)

A fresh SQLite database was created with the full application schema and the real seed
(`19 providers`, `74 prices`, `81 services`, `2 users`, `12 knowledge documents`). One extra sentinel
hospital row (`external_id=sentinel:keep-me`) was inserted to prove that unrelated rows survive.

Raw inputs used: the exact AIKosh mirror CSV (SHA-256 `1136ffe3…`, 30,273 rows) and the exact CGHS PDF
(SHA-256 `7ced56e4…`). Staging command:

```bash
DATABASE_URL=sqlite:////tmp/pulse_staging.db \
  .venv/bin/python scripts/ingest_healthcare_data.py --skip-download \
  --raw-dir /tmp/pulse_raw --processed-dir /tmp/staging_processed
```
PM-JAY `hbp_package_rates.csv` was not present on this branch, so the staging
medical-rate count is 2,077 (CGHS + provider seed) rather than the full 3,478. That is a staging-input
gap, not an ETL error.

| Run | Hospitals | Medical rates | Duplicate keys |
| --- | ---: | ---: | ---: |
| Before ETL | 1 (sentinel only) | 0 | 0 |
| First ETL run | 30,293 (30,292 imported + sentinel) | 2,077 | 0 |
| Second ETL run | 30,293 | 2,077 | 0 |

- **Rows changed outside the two ingestion tables:** none. Providers (19), pricing records (74),
  services (81), users (2), pricing sources (11), knowledge documents (12), appointments (0), plans
  (0), plan items (0), reports (0) and consent records (0) kept identical counts **and identical
  row-content SHA-256 hashes**.
- The sentinel hospital kept its name, city, source and raw payload.
- Coverage: **36 states/UTs**, **703 city/district labels**.
- Searches on the staging API: Bhopal **169** (168 source rows + sentinel), Indore **246**,
  Mumbai **1,317**, PIN **462001 46**.
- Every directory response had `is_verified=false`; no price/rating/doctor fields were present.
- `--dry-run` produced parsed backups without changing the staging database file hash.

### 3.1 PostgreSQL 16 rehearsal

SQLite is not sufficient evidence for a PostgreSQL deployment, so the workflow was rehearsed on a
disposable local **PostgreSQL 16 + pgvector** cluster (`pgserver`), with the real seed and the real
ETL. The CLI target validator was intentionally bypassed (a local Unix socket is not a Neon host);
raw-input strictness and the live-API check were stubbed for this rehearsal, while the database,
advisory lock, preflight, ETL subprocess, post-write checks and curated hashes were real.

The first run failed with `psycopg.errors.NumericValueOutOfRange: integer out of range` on an
AIKosh row whose bed count exceeds 32-bit. That row exists in `hospital_directory.csv` and had been
silently accepted by SQLite. The ETL now nulls implausible bed counts and years and counts them
under `hospitals.implausible_beds` / `hospitals.implausible_established_year`; a regression test was
added. The second run:

| Check | Value |
| --- | ---: |
| Hospitals | 30,292 |
| Medical rates (CGHS + seed; PM-JAY file absent) | 2,077 |
| Bhopal | 168 |
| Indore | 246 |
| Mumbai | 1,317 |
| PIN `462001` | 45 |
| Curated tables changed | **none** (`providers` 19, `pricing_records` 74, `services` 81, `pricing_sources` 11, `knowledge_documents` 12, `users` 2) |

This is a local rehearsal, not production, and the PM-JAY gap remains.

---

## 4. Exact production blocker

No safe production database access is configured in this environment:

1. `DATABASE_URL`, `NEON_DATABASE_URL`, `POSTGRES_URL`, `SUPABASE_DB_URL`, `RENDER_API_KEY` and
   `VERCEL_TOKEN` are all absent from the sandbox environment.
2. The Vercel connector is authenticated, but the PulseLine project has only one environment variable,
   `BACKEND_URL`; there is no database URL or team-level shared variable.
3. There is no Neon or Render connector. `list_connector_tools("neon")` and
   `list_connector_tools("render")` both return `unsupported`.
4. The Render service environment cannot be read without a Render API key. The GitHub token cannot
   read Actions secrets (`gh secret list` → HTTP 403).
5. Without a database connection there is no way to create a Neon branch/PITR snapshot or run a
   `pg_dump`; `pg_dump` is also not installed in this sandbox. Therefore the required pre-deployment
   backup/snapshot is unavailable.
6. Even with database access, the third source file (`hbp_package_rates.csv`) is not present in this
   checkout. It has never been obtained on this branch. The workflow requires its exact SHA-256
   (`05c8f44e8599133ca751239655a50bf0061901f3f65519f8fde6212ee90fd399`) and will refuse a partial
   input set, so the full `3,478` medical-rate figure cannot be claimed from the current inputs.

No production write was attempted, and no credentials were guessed or searched for in chat.

---

## 5. Before/after deployment status

| Item | Before | After |
| --- | ---: | ---: |
| Production hospitals | 0 | 0 (unchanged) |
| Production medical rates in ETL table | unknown, not queried | unchanged |
| Curated providers | 19 | 19 (untouched) |
| Curated prices | 74 | 74 (untouched) |
| Production backup | none | none |
| Production ETL execution | not run | not run |
| Full three-file raw input set | incomplete (`hbp_package_rates.csv` missing) | incomplete |
| Guard-railed workflow | not present | present, unit-tested, **not run** |
| Deployment status | blocked | **blocked** |

This is **not** a deployment. It is a completed audit, staging proof and explicit blocker report.

---

## 6. Guard-railed production workflow (ready, not run)

`scripts/production_ingest.py` is a separate wrapper around the audited ETL. It is intentionally
stricter than the ETL itself:

- **Target refusal:** `DATABASE_URL` must be PostgreSQL, must use a host ending in `.neon.tech`, and
  must carry `sslmode=require` (or `verify-ca` / `verify-full`). SQLite, localhost and arbitrary
  PostgreSQL hosts are refused. The workflow never prints the URL, password or exception text; the
  only target identifier printed is a SHA-256 fingerprint of host + database + role.
- **Read-only preflight:** checks the actual database identity (`current_database()`,
  `current_user`), required tables/columns, the two unique keys used by the upsert, row counts,
  duplicate keys, state/city coverage, the four sample searches (Bhopal, Indore, Mumbai, `462001`)
  and count-plus-content-hash snapshots of curated tables.
- **Backup proof:** `--execute` requires `--backup-kind` (`neon_branch`, `neon_pitr`,
  `managed_snapshot` or `pg_dump`), a non-empty `--backup-ref`, and a timezone-aware
  `--backup-verified-at`. There is no flag to skip this.
- **Exact inputs:** all three raw files must match the SHA-256 values validated during staging. A
  missing or altered file stops the run before any write.
- **Write isolation:** `--execute` compares the target fingerprint with the operator-supplied
  `--expected-fingerprint`, takes a PostgreSQL advisory lock, re-checks the target, and only then
  runs the ETL. The ETL uses the reviewed `ON CONFLICT DO UPDATE` paths; the workflow never issues
  `DELETE`, `TRUNCATE`, `DROP` or a schema migration.
- **Post-write proof:** after the ETL it re-reads counts, duplicates, coverage, searches and curated
  hashes, then queries the live production API. A curated-table change, a failed ETL, or an API that
  does not return `is_verified: false` plus `"Unverified directory listing"` is treated as failure,
  with the backup reference preserved for rollback.

Commands (only after section 4 is resolved):

```bash
export DATABASE_URL='postgresql://...neon.tech/...?sslmode=require'

# 1. Read-only identity, schema, counts and raw-input status.
python scripts/production_ingest.py --preflight --raw-dir data/raw

# 2. Record the Neon branch/PITR ID and its verification time, then execute.
python scripts/production_ingest.py --execute \
  --expected-fingerprint sha256:<from preflight> \
  --backup-kind neon_branch --backup-ref br-<id> \
  --backup-verified-at 2026-12-20T18:00:00Z \
  --raw-dir data/raw --processed-dir data/processed-prod-2026-12-20 \
  --api-base https://pulseline-api.onrender.com --report-file /tmp/pulseline-prod-report.json
```

The live API check must be run **after** the backend code that emits `is_verified` /
`verification_label` is deployed to production. Until PR #16 is merged and promoted, production is
still `main` at `80f43208b70ad34b45808e3aa3a568e8a9fa1045`, and the API check would correctly fail.

Test coverage: `backend/app/tests/test_production_ingest_workflow.py` (12 tests) covers URL refusal,
driver selection, fingerprint non-disclosure, scrub behaviour, partial-input detection, timezone
validation and rejection of verified/valued API rows. The workflow was not executed against the
production database; section 3.1 records the local PostgreSQL 16 rehearsal of its database path.

---

## 7. What is needed to finish

1. Make a **`DATABASE_URL`** for the production Neon database available to this session as an
   environment variable (not pasted into chat), with SSL enabled. A read/write role is required for
   the ETL; a read-only role cannot complete it.
2. Create a **Neon branch or PITR snapshot** immediately before the run, or provide a way to run
   `pg_dump`. Record its identifier/timestamp.
3. Provide the missing `hbp_package_rates.csv`, or explicitly accept a partial PM-JAY import in
   writing. The workflow refuses to guess or silently omit it.
4. Run `python scripts/production_ingest.py --preflight --raw-dir data/raw` and record the printed
   target fingerprint. This is read-only.
5. Create the Neon branch/PITR snapshot and run `--execute` with `--expected-fingerprint`,
   `--backup-kind`, `--backup-ref` and `--backup-verified-at` as shown in section 6.
6. Confirm the post-write JSON: imported counts, zero duplicate keys, state/city coverage, the four
   searches, unchanged curated counts/hashes, and `is_verified=false` plus the unverified label from
   the live API.
7. Deploy only if every check passes. Keep the Neon branch until the verification report is signed
   off.

The staging command, the guard-railed workflow and the schema are ready. Missing inputs are safe
production access, a verified backup mechanism, and the absent PM-JAY raw file.
