# Production deployment audit — All-India Hospital Directory

**Date:** 2026-12-20
**Branch:** `arena/915860a6-pulseline`
**Target:** production API `https://pulseline-api.onrender.com`, production web
`https://pulseline-seven.vercel.app`, production PostgreSQL (documented as Neon)
**Status:** **BLOCKED BEFORE ANY PRODUCTION WRITE. No migration, ETL run or SQL was executed
against production.** The production database has no hospital rows before or after this audit.
A guard-railed production workflow (`scripts/production_ingest.py`) was added and unit-tested in this
branch, but it has **not** been run against production. A Neon backup branch is reported READY
(`br-young-grass-bihvinnu`), so the source-input and backup-preparation gaps are closed; the remaining
gap is direct database access from this sandbox. The previously missing PM-JAY input has been
obtained from its documented mirror and its SHA-256 matches.

This report records only what was observed or executed. Where a fact could not be verified, it says
so instead of filling the gap.

---

## 0. Read-only preflight — 2026-12-20

Scope: verify the supplied Neon backup identity, raw-file hashes, production target identity and ETL
safety **without connecting to production**. No INSERT/UPDATE/DELETE, migration, merge or deployment
was executed in this pass.

### 0.1 Neon connector evidence (operator-supplied)

| Item | Value | Status |
| --- | --- | --- |
| Neon project | `pulseline-healthcare` (`damp-lab-85157408`) | supplied, not independently re-queried here |
| Production branch | `main` (`br-rapid-dream-bi5zk2ww`) | supplied |
| Backup branch | `pulseline-pre-directory-2026-12-20` (`br-young-grass-bihvinnu`) | supplied; parent `main`; state ready |
| Database | `pulseline` | supplied |
| Production counts | hospitals 0, medical_rates 0, providers 19, pricing_records 74, services 81 | supplied |
| Backup counts | hospitals 0, medical_rates 0, providers 19, pricing_records 74, services 81 | supplied |

The two count sets match exactly. That is consistent with a copy-on-write branch taken before any
directory import. **This sandbox could not independently connect to Neon:** `DATABASE_URL` and
`NEON_API_KEY` are unset, `psql`/`pg_dump` are absent, and `list_connector_tools("neon")` returns
`unsupported` in this session. Therefore the branch ID, state and counts above are recorded as
connector-supplied evidence, not as a second independent query from this workspace.

### 0.2 Independently verified in this workspace

| Check | Result |
| --- | --- |
| `data/raw/hospital_directory.csv` | SHA-256 `1136ffe3…2f97`, matches expected |
| `data/raw/cghs_rate_2025.pdf` | SHA-256 `7ced56e4…3b14`, matches expected |
| `data/raw/hbp_package_rates.csv` | SHA-256 `05c8f44e…fd399`, matches expected; 494,932 bytes |
| Raw-input status | `ok: true`, no missing or mismatched files |
| PM-JAY parser | 1,602 source rows → 201 blank/zero skipped → 1,401 positive, 0 duplicates |
| Guard `--preflight` | refused with exit 2 because `DATABASE_URL` is not set; no connection attempted |
| ETL destructive SQL | none found; only `ON CONFLICT DO UPDATE` on `hospitals`/`medical_rates` |
| Preflight SQL | `SELECT`/catalog introspection only; no DDL or DML |
| Test suite | **178 passed, 2 skipped** |
| PR #16 | OPEN, not merged, `MERGEABLE` / `CLEAN` |

### 0.3 Production public-API probe

The Render service returned its 503 wake page during this read-only run, so the public API did not
provide a fresh count confirmation. The last confirmed production API state remains
`total_hospitals=0`; the supplied Neon counts agree.

### 0.4 Preflight conclusion

**No production write is authorized or possible from this sandbox.** The backup branch is supplied
and internally consistent, and the raw inputs are complete. The exact remaining blocker for the
read-only DB preflight is a protected production `DATABASE_URL` (or a working Neon connector tool)
that this session can use without exposing it in chat or logs.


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
ETL. The CLI target validator was intentionally bypassed (a local Unix socket is not a Neon host).
An initial two-file run stubbed raw-input verification; after the third file was acquired, the full
three-file run used strict hash verification. The live-API check remains stubbed locally because the
preview is protected by Vercel authentication. The database, advisory lock, preflight, ETL
subprocess, post-write checks and curated hashes were real.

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

This is a local rehearsal, not production. It deliberately kept the 2,077 CGHS + curated-seed rows
separate from the PM-JAY file.

### 3.2 PM-JAY input recovery and full three-file rehearsal

The expected file is `data/raw/hbp_package_rates.csv` (git-ignored, never committed). Its documented
provenance is:

| Item | Value |
| --- | --- |
| Official source | NHA HBP 2022 master PDF: `https://nha.gov.in/strapi/uploads/HBP_2022_14bf060cbb.pdf` |
| Documented public extraction | `https://www.bestworstinsurance.com/in/documents/pmjay-package-list-hbp-2022` |
| Documented mirror | `https://raw.githubusercontent.com/vybhav72954/access-gate/main/data/reference/hbp_package_rates.csv` |
| Expected SHA-256 | `05c8f44e8599133ca751239655a50bf0061901f3f65519f8fde6212ee90fd399` |
| Observed size/hash | 494,932 bytes; hash **matches exactly** |

The file was retrieved through the GitHub API from the documented mirror, not reconstructed from the
processed backups. The official NHA host was not fetched in this sandbox. Parser result: **1,602
source rows, 201 blank/zero amounts skipped, 1,401 positive package amounts, 0 duplicate keys.**
This is the same count recorded in `data/processed/manifest.json`.

A second disposable PostgreSQL 16 cluster then ingested all three files. It produced **30,292
hospitals and 3,478 medical rates** (2,003 CGHS + 1,401 PM-JAY + 74 curated seed), with Bhopal 168,
Indore 246, Mumbai 1,317, PIN 462001 45. Curated tables were unchanged: 19 providers, 74 prices, 81
services, 11 pricing sources, 12 knowledge documents, 2 users. This is still a local database, not
production. Placing the exact file in `data/raw` does not write to Neon.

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
5. A Neon backup branch is reported READY by the connector (`br-young-grass-bihvinnu`, parent
   `main`), but this sandbox cannot query it: no `DATABASE_URL`, no Neon connector tool, and no
   `psql`/`pg_dump`. The backup is prepared; independent branch and production identity checks are
   still blocked on access.

The third input file is no longer a blocker: its exact documented bytes are now present in the
git-ignored `data/raw` directory and match the expected SHA-256 (section 3.2). The remaining blockers
are only database access and a verified backup/snapshot.

No production write was attempted, and no credentials were guessed or searched for in chat.

---

## 5. Before/after deployment status

| Item | Before | After |
| --- | ---: | ---: |
| Production hospitals | 0 | 0 (unchanged) |
| Production medical rates in ETL table | unknown, not queried | unchanged |
| Curated providers | 19 | 19 (untouched) |
| Curated prices | 74 | 74 (untouched) |
| Production backup | none | **branch `br-young-grass-bihvinnu` reported READY (connector-supplied)** |
| Production ETL execution | not run | not run |
| Full three-file raw input set | incomplete (`hbp_package_rates.csv` missing) | **complete locally; hash verified** |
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
  hashes, then queries the live production API for Bhopal, Indore, Mumbai and PIN `462001`. A
  curated-table change, a failed ETL, an empty required search, or an API that does not return
  `is_verified: false` plus `"Unverified directory listing"` is treated as failure, with the backup
  reference preserved for rollback.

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
production database; sections 3.1–3.2 record the local PostgreSQL 16 rehearsals of its database path.

---

## 7. Backup procedure (Neon branch or PITR)

Do this **before** `--execute`, from the Neon Console (or the Neon API using a key kept in a secret
manager). It is a copy-on-write branch and requires no SQL against production.

1. Open the production Neon project and confirm the branch/endpoint that Render uses. Do not create
   a branch from a different project.
2. Create a branch from the current production branch at the current time, named
   `pulseline-pre-directory-2026-12-20`. Record the branch ID (`br-…`), parent branch, creation
   timestamp and endpoint host. Keep the branch read/write; do not delete it.
3. In the branch's SQL Editor, run only reads and record the results:
   `SELECT current_database(), current_user;`,
   `SELECT count(*) FROM hospitals;`,
   `SELECT count(*) FROM medical_rates;`,
   `SELECT count(*) FROM providers;`,
   `SELECT count(*) FROM pricing_records;`.
   This proves the branch is usable. Do not run INSERT/UPDATE/DELETE here.
4. Use `--backup-kind neon_branch --backup-ref br-… --backup-verified-at <the recorded timestamp>`
   with `--execute`. If using a PITR timestamp instead, use `--backup-kind neon_pitr` and that
   timestamp; confirm the project's restore window in the Neon Console first.
5. Keep the branch until the post-write report is reviewed. If rollback is required, use Neon's
   restore/branch mechanism; **do not** hand-write `DELETE` statements. Pointing the application at
   the backup branch is an incident decision, not a normal deployment step.

`pg_dump` is not installed in this sandbox. If it is added later, take a custom-format dump to
encrypted storage outside the repository, with the password supplied through the environment (not a
command-line argument), and record its SHA-256. A logical dump alone is not a substitute for the
Neon branch if the Neon project is the recovery authority.

---

## 8. Secure database access without exposing credentials

Recommended: a **GitHub Actions environment secret**, because it keeps the credential in an
encrypted store and masks it in logs while still allowing a phone-triggered run.

1. In the GitHub mobile browser, open the repository → **Settings → Environments → New environment**
   → name it `production`; add yourself as a required reviewer.
2. Add an **environment secret** named `DATABASE_URL`. Use the Neon **direct** (non-pooler) endpoint
   with `sslmode=require`, because the ETL uses a session advisory lock. Never put it in a repository
   variable, committed `.env`, Vercel variable, issue, or chat.
3. Optionally add a separate `NEON_API_KEY` environment secret only if branch creation is automated.
   Keep it scoped to this environment.
4. A manually dispatched workflow should run `scripts/production_ingest.py --preflight` first, with
   `DATABASE_URL: ${{ secrets.DATABASE_URL }}`. A separate `--execute` job must require the
   `production` environment reviewer and the backup inputs. The workflow must not echo the secret or
   run with `set -x`.
5. If Render offers a Shell/one-off job on the current plan, running the same command there uses the
   service's existing environment variable and avoids moving the secret at all. Do not assume the
   free plan has this; check the Render dashboard.

Rejected on purpose: pasting the URL into chat, committing `.env`, putting it in Vercel's frontend
environment, printing `env`, or using a URL with the password in shell history. This sandbox has no
Neon/Render connector and its GitHub token cannot read or write Actions secrets (HTTP 403), so the
secret must be added by the repository owner from the GitHub/Render UI.

---

## 9. Vercel preview and backend compatibility

| Check | Result |
| --- | --- |
| Preview deployment | Latest Vercel preview for this PR reports **READY**; use the Vercel dashboard for the current deployment ID/head |
| Preview URL | Branch alias `pulseline-git-arena-915860a6-pulseline-farhanakhtar001458-ai.vercel.app` (Vercel authentication required) |
| Anonymous preview probe | redirected to Vercel login; visual check needs the owner's logged-in browser |
| Preview API origin | `BACKEND_URL=https://pulseline-api.onrender.com` for production/preview/development |
| Local web checks | `npx tsc --noEmit` pass; `npm run build` pass (16 routes) |
| Production backend code | still `main` @ `80f4320`; the new `is_verified` / `verification_label` fields are **not live** |
| UI compatibility | the directory card hardcodes the “Unverified listing” badge and does not depend on the new fields, so the preview renders with the old backend; API-level verification still must wait for backend deployment |
| GitHub check status | Vercel Preview Comments SUCCESS; the deployment status object is null on GitHub although Vercel reports READY; PR is `MERGEABLE`/`CLEAN` |

The preview cannot prove the post-ETL API contract while the production table has 0 rows and the
backend does not yet emit the new fields. Merge/promote the backend, then run the read-only API
checks before the ETL.

---

## 10. Pre-deployment checklist

- [x] PR #16 is open, **not merged**; see the PR for the current head.
- [x] No production database writes, migrations or destructive SQL were executed.
- [x] Exact PM-JAY file present in git-ignored `data/raw`; SHA-256 matches.
- [x] 2,077 CGHS + curated-seed rows kept separate from the 1,401 PM-JAY rows; full local total 3,478.
- [x] 178 tests pass, 2 OCR tests skipped; local `tsc` and Next build pass.
- [x] Vercel preview build READY.
- [ ] `DATABASE_URL` stored as a protected `production` environment secret (direct Neon endpoint).
- [x] Neon backup branch reported READY (`br-young-grass-bihvinnu`, parent `main`); independent query still blocked.
- [ ] `--preflight` run against production and the fingerprint recorded.
- [ ] PR merged and backend deployed so `is_verified` / `verification_label` are live.
- [ ] Backup reference and expected fingerprint passed to `--execute`.
- [ ] Post-write counts, zero duplicates, 36 states/703 labels, four searches and curated hashes checked.
- [ ] Live API returns `is_verified=false` and the unverified label; no price/rating/doctor fields.
- [ ] Report signed off; backup branch retained.

**Current status: blocked only on database access and a verified backup.** The source-data gap is
closed; production deployment is still not claimed.

---

## 11. What is needed to finish

1. Give the guarded runner access to the production Neon database through a protected
   `production` environment secret (section 8), with SSL enabled and a read/write role. Do not paste
   it into chat. A read-only role is enough for the preflight, but not for the later ETL.
2. Independently query the supplied backup branch `br-young-grass-bihvinnu` with a read-only role
   and record its counts/timestamp; then use that branch as the `--backup-ref`.
3. Re-verify that `data/raw/hbp_package_rates.csv` still matches the SHA-256 above immediately
   before the run. It is git-ignored and must not be committed.
4. Run `python scripts/production_ingest.py --preflight --raw-dir data/raw` and record the printed
   target fingerprint. This is read-only.
5. Create the Neon branch/PITR snapshot and run `--execute` with `--expected-fingerprint`,
   `--backup-kind`, `--backup-ref` and `--backup-verified-at` as shown in section 6.
6. Confirm the post-write JSON: imported counts, zero duplicate keys, state/city coverage, the four
   searches, unchanged curated counts/hashes, and `is_verified=false` plus the unverified label from
   the live API.
7. Deploy only if every check passes. Keep the Neon branch until the verification report is signed
   off.

The staging command, the guard-railed workflow, the complete local input set and the schema are
ready. The only missing inputs are safe production access and a verified backup mechanism.
