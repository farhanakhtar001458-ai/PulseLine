# Production deployment audit — All-India Hospital Directory

**Date:** 2026-12-20
**Branch:** `arena/915860a6-pulseline`
**Target:** production API `https://pulseline-api.onrender.com`, production web
`https://pulseline-seven.vercel.app`, production PostgreSQL (documented as Neon)
**Status:** **BLOCKED BEFORE ANY PRODUCTION WRITE. No migration, ETL run, backup or SQL was executed
against production.** The production database has no hospital rows before or after this audit.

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
| Deployment status | blocked | **blocked** |

This is **not** a deployment. It is a completed audit, staging proof and explicit blocker report.

---

## 6. What is needed to finish

1. Make a **`DATABASE_URL`** for the production Neon database available to this session as an
   environment variable (not pasted into chat), with SSL enabled. A read/write role is required for
   the ETL; a read-only role cannot complete it.
2. Create a **Neon branch or PITR snapshot** immediately before the run, or provide a way to run
   `pg_dump`. Record its identifier/timestamp.
3. Run a final read-only preflight against production:
   `SELECT COUNT(*) FROM hospitals;`, `SELECT COUNT(*) FROM medical_rates;`, and table/constraint
   introspection for the two tables.
4. Run the ETL with an explicit production URL, `--skip-download`, and the validated raw directory:
   `DATABASE_URL=... python scripts/ingest_healthcare_data.py --skip-download --raw-dir <raw> --processed-dir <backup>`.
5. Verify the counts, 36-state/703-label coverage, the four sample searches and `is_verified=false`
   in API responses; confirm curated table counts/hashes are unchanged.
6. Deploy only if every check passes. Keep the Neon branch until the verification report is signed
   off.

The staging command and schema are ready; the only missing input is safe production access.
