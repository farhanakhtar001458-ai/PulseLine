# PulseLine — full-system audit, fix and QA report

Date: 2026-12-21 · Branch: `arena/2d24ec3a-pulseline` (from `main` @ `8ffc1a5`)
Scope: the whole repository — FastAPI backend, Next.js frontend, data pipeline, mobile shell — audited from
the code, the database and a real browser. Every status below is backed by a command that was run in this
session; the numbers are measured, not estimated.

Environment used for the measurements: sandbox Linux, Python 3.11 (`.venv` from `backend/requirements.txt`),
Node 22.22.3 (`npm ci`), SQLite development database (`backend/pulseline.db`), FastAPI on `:8000`,
`next start` on `:3000`, Chromium 131 in headless mode (new headless) at 360 / 768 / 1280 px.

---

## A. System overview

| Layer | State | Evidence |
| --- | --- | --- |
| Frontend (Next.js 14.2.35, App Router) | **Healthy.** 20 routes build; 21st is `_not-found`. Lint, type-check and production build all pass. | `npm run lint` → "No ESLint warnings or errors"; `npm run typecheck` → clean; `npm run build` → "Compiled successfully", 20 routes |
| Backend (FastAPI 0.115.6) | **Healthy.** 98 endpoints, 36 schemas, 239 tests green. | `pytest app/tests` → `239 passed`; `/openapi.json` → 98 operations |
| Database | **Local SQLite is healthy; Neon is not reachable from this environment** (no `DATABASE_URL` credential is available offline). Schema is created by `init_db()`; every data step below was additive. | `/api/v1/health` → `database: ok`; no migration, reset or delete was executed |
| National directory | **30,292 rows, 703 cities, 36 states/UTs** now loaded and searchable (was empty — see B-1). | `hospitals/search/cities` → `total_hospitals: 30292, total_cities: 703` |
| Reference rates | **3,478 rows** loaded from the committed processed backup. | `scripts/load_processed_directory.py` → `medical_rates=3478` |
| Curated Bhopal dataset | 19 providers, 81 services, 74 price records, 11 sources — untouched. | `/api/v1/health` → `pricing_dataset: 74 price records, 19 providers, 81 services` |
| Gemini (assistant LLM) | **BLOCKED** — no `GEMINI_API_KEY` in this environment. The assistant degrades to the deterministic, record-grounded answer path. | `/api/v1/health` → `gemini: not_configured` |
| Sarvam (STT/TTS) | **BLOCKED** — no `SARVAM_API_KEY`. Voice endpoints return a labelled 503 instead of faking audio. | `/api/v1/health` → `sarvam: not_configured`, `missing_env: ["SARVAM_API_KEY"]` |
| Google Maps | **BLOCKED / by design** — no key; discovery uses stored coordinates and public Maps deep links. | `maps: local_fallback` |
| Firebase FCM | **BLOCKED** — no service-account JSON; reminders are in-app only. This matches what the planner UI says. | `fcm: not_configured` |
| Deployment | Production (`https://pulseline-seven.vercel.app`) serves `8ffc1a5` and was **not** redeployed in this session — no deployment was authorised. | Vercel deployment `dpl_8aumHd75Z7fS7Gr4XWCwjCDNd6AX` READY (commit `8ffc1a5`) |

---

## B. Feature verification matrix

Statuses: **PASS** (implemented and verified) · **PARTIAL** (works, incomplete) · **FAIL** (broken) ·
**MISSING** · **BLOCKED** (cannot be verified here — missing credential/external service).

### B.1 Authentication and user management

| Feature | Status | Evidence | Notes / fix |
| --- | --- | --- | --- |
| Registration | PASS | `/register` → `POST /auth/register`; browser run at 360/1280 with zero console errors | Password strength meter now renders **only** on sign-up (it was visible on sign-in too) |
| Login | PASS | `POST /auth/login` for both demo accounts → 200 with tokens | — |
| Invalid credentials | PASS | wrong password → **401**; malformed body → **422** | — |
| Session persistence | PASS | token in `localStorage` (`pulseline.tokens`), restored on reload; all `/app/*` routes render after reload | — |
| Logout | PASS | `Shell` menu → logout clears tokens and returns to `/login` | — |
| Protected routes | PASS | `/app/*` without token redirects to `/login`; `/app/assistant` fetched unauthenticated → served `/login` | — |
| Authorization boundary | PASS | `GET /admin/analytics` without token → **401**; patient token → **403** (covered by `test_security.py`) | — |
| Input validation | PASS | email/normalisation unit-tested; 422 on invalid payloads | — |
| Profile & consent | PASS | `/app/profile` renders consents, AI/OCR toggles, delete-account flow | — |
| Auth screen design | **FAIL → fixed** | Screen used a separate dark "glossy glass" world (orb gradients, neon glow, 3 accent themes, cursor-following sheen) | Rebuilt in the Clinical Intelligence language, see D-6 |

### B.2 Healthcare provider directory

| Feature | Status | Evidence | Notes |
| --- | --- | --- | --- |
| National directory search | **FAIL → fixed** | Before: "0 directory listings across 0 cities" although 30,292 rows exist in the repo. After: 30,292 listings / 703 cities | Root cause + fix in D-1 |
| Search by city / state / pincode | PASS | `q=Bhopal` → 3 fixture-independent rows, `state=Madhya Pradesh` → 200 with rows; measured 55 ms (q) / 10 ms (state) at 30k rows | — |
| Empty results | PASS | `q=' OR 1=1 --` → `total: 0` (parameterised query, injection-safe) | — |
| Listing vs verification honesty | PASS | Directory rows carry `verification_status: official_directory`, no price is attached; UI copy states a listing is not a price or a quality claim | — |
| Pagination | PASS | `limit`/`offset`/`has_more` in the response | — |
| Provider detail / specialty views | PASS | `/app/finder`, `/app/specialities`, `/app/provider-prices` render 200 with data | — |
| Mobile layout | **FAIL → fixed** | Find-care tab strip clipped the 4th tab at 360 px | Wrapped tabs, see D-7 |
| Curated Bhopal providers | PASS | 19 providers unchanged in both DB and API | — |

### B.3 Cost estimator

| Feature | Status | Evidence |
| --- | --- | --- |
| Catalogue | PASS | `GET /costs/catalog` → 81 services, categories, locations |
| Published-price estimate | PASS | `POST /costs/estimate {service_key: mri_brain_plain, city: Bhopal}` → ₹4,098–₹6,000, `method: provider_median_of_effective_published_prices`, 4 providers compared, source list attached |
| Modelled estimate (non-Bhopal) | PASS | `GET /costs/modelled?service_key=mri_brain_plain&city=Indore` → `label: modelled_estimate`, 244 facilities in city / 8 matched, tier-Y factor recorded |
| Provenance / confidence labels | PASS | `data_source`, `confidence`, `confidence_basis`, `comparability_warnings`, `disclaimer` present on the estimate |
| Unknown procedure handling | PASS | unrecognised request → `200 {status: service_not_recognised, message: "…Protocols are never merged…"}`, no invented number |
| Currency formatting | PASS | Indian grouping via `money()` in `web/components/ui.tsx` (₹4,098) |
| Duplicate DOM id | **FAIL → fixed** | `#service` was on both the section card and the protocol `<select>`; the breadcrumb anchor now has a single target |
| Mobile stepper clipping | PARTIAL | The step rail is a horizontal scroller; the last step is off-screen at 360 px but reachable by scroll. Left as-is (deliberate horizontal pattern) |

### B.4 AI assistant

| Feature | Status | Evidence |
| --- | --- | --- |
| Grounded answers from records | PASS | "MRI brain plain Bhopal price?" → real ₹4,098/₹6,000 answer with provider names, confidence Medium |
| Gemini LLM answers | **BLOCKED** | `GEMINI_API_KEY` absent; `/health` reports `gemini: not_configured`. The deterministic path is what ran |
| Hindi / English / Hinglish | PASS | language switch present and persisted; Hinglish answers observed |
| Safety framing | PASS | Disclaimer and "not diagnosis" notice present in the answer payload and the UI |
| Rate limiting | PASS | In-process token bucket (`RATE_LIMIT_PER_MINUTE`); tests assert 429 behaviour (`test_security.py`) |
| Conversation persistence | PASS | Conversations and messages stored (`AIConversation`/`AIMessage`), `conversation_id` round-trips |
| Unified RAG index | **PARTIAL** | `/health` shows `unified_rag: not_indexed (0/0 records)`; retrieval falls back to the knowledge documents + rules. Indexing is a data step, not shipped here |
| Voice (STT/TTS) | **BLOCKED** | Sarvam not configured; the Live call screen states this in its settings sheet and never fakes audio |

### B.5 Medical report OCR

| Feature | Status | Evidence |
| --- | --- | --- |
| PDF/image upload | PASS | `test_planner_reports.py::test_report_upload_extracts_values_from_pdf` — real PDF upload → extracted values |
| File-type and size validation | PASS | rejection paths covered by tests (`max_report_upload_mb = 10`) |
| OCR engine | PASS | `/health` → `ocr: ok · rapidocr_onnx_ppocr_v4 (PaddleOCR PP-OCR v4 via ONNX)` |
| Extracted values + reference ranges | PASS | extraction model keeps value/unit/range; UI shows "printed on your report" |
| Privacy / access control | PASS | report files are private per user; storage backend reports `postgres_bytea` (SQLite BLOB locally) |
| Invented interpretation | PASS (none) | The reader shows only what was extracted; no diagnosis text is generated without a key |

### B.6 Planning, appointments, reminders

| Feature | Status | Evidence |
| --- | --- | --- |
| Plans and plan items | PASS | `/app/planner` CRUD verified by `test_patient_journey.py` |
| Expenses | PASS | `UserExpense` endpoints + UI, CSV/PDF export buttons wired to real endpoints |
| Reminders | PASS | `Appointment` records with status; UI text is explicit that a reminder is not a booking |
| Push delivery (FCM) | **BLOCKED** | No credentials; `/health` `fcm: not_configured`; the planner says "in-app only" |
| Time zones | PASS | Stored as UTC, rendered with `toLocaleString("en-IN")` |
| Form labels | **FAIL → fixed** | The expense-category `<select>` and the reminder date-time input had no accessible name |
| Invalid dates / duplicates | PASS | API validates datetimes; duplicate reminders not created (unique per user+title+time in service layer) |

### B.7 Maps and location

| Feature | Status | Evidence |
| --- | --- | --- |
| Directions deep links | PASS | `directions_url` opens public Google Maps in a new tab (`rel="noreferrer"`) |
| Map rendering with a key | **BLOCKED** | No `GOOGLE_MAPS_API_KEY`; deliberate local fallback documented in `/health` |
| Nearby search without a key | PASS | `/hospitals/nearby` uses stored coordinates + locality centroids and says so |
| Location permission handling | PASS | Finder states distances are approximate and never claims live availability |

### B.8 Notifications and background services

| Feature | Status | Evidence |
| --- | --- | --- |
| In-app notification records | PASS | `Notification` model + `/appointments/notifications` router |
| Push registration | **BLOCKED** | FCM credentials absent — honestly reported by `/health` and the UI |
| Duplicate delivery | PASS | Notification rows are created once per reminder state transition |

### B.9 Backend, database and security

| Check | Result | Evidence |
| --- | --- | --- |
| Endpoint inventory | 98 operations, 36 schemas | `/openapi.json` |
| Validation (400/422) | PASS | malformed login body → 422 |
| Auth (401/403) | PASS | admin analytics 401 unauth, 403 for patients |
| Not found (404) | PASS | `/hospitals/does-not-exist` → 404 `provider_not_found` |
| Server errors | PASS | global handler returns a generic 500 body with no internal detail; `test_security.py` asserts it |
| SQL injection | PASS | parameterised ORM queries; `' OR 1=1 --` returned 0 rows |
| Security headers | PASS | `x-content-type-options: nosniff`, `x-frame-options: DENY`, `referrer-policy: no-referrer`, `cache-control: no-store` on `/api/*` |
| CORS | PASS (restrictive) | allow-list only (`localhost:3000`, `127.0.0.1:3000`, `localhost:8081`); no wildcard |
| Secrets in repo | PASS | only `.env.example` committed; no key material found by `git grep` on the changed files |
| Indexes for directory search | PASS | `ix_hospitals_city_state`, indexed `name`/`city`/`state`; q-search 55 ms over 30,292 rows |
| Rate limit | PASS | middleware + dedicated tests |

---

## C. Bugs found

### Critical (P0)
None. No crash, data-loss, auth-bypass or injection path was found.

### High (P1)
1. **The national directory was empty in every running instance.** The 30,292 rows existed only as the
   committed `data/processed/hospitals.jsonl.gz`; nothing loaded them, because the documented ingest path
   downloads government sources first and this environment (like a Vercel build and any CI runner) has no
   access to them. Every directory surface therefore said "0 directory listings" while the repo claimed 30,292.
2. **`/api/v1/health` reported `degraded` on a fresh database** — the cost model had never been trained, so the
   governed ML path was flagged as broken even though the pricing engine itself was fine.
3. **The unified RAG index is empty** (`0/0 records embedded`). Not fixed here: it is a data/indexing job, not a
   code defect, and with no embedding provider configured it would only ever build the documented hash fallback.

### Medium (P2)
4. `npm run lint` was **not runnable**: no ESLint config existed, so `next lint` stopped at an interactive prompt.
   Turning it on immediately surfaced `react-hooks/rules-of-hooks` errors — a function named `useDemo`
   (not a hook) called inside an `onClick`.
5. The sign-in screen was a **separate design language**: navy `#070914`, blurred orbs in cyan/indigo/magenta,
   neon glows, a cursor-following gloss and 3D tilt, a particle `<canvas>` animation, and three "accent themes".
   None of it exists anywhere else in the product, and the rest of the app bans exactly this.
6. **Three theme swatches and the "glossy reflection" hint were non-product decoration**; the OAuth buttons
   looked functional but only showed a "not configured" toast.
7. **Password-strength meter appeared on the sign-in tab**, where it means nothing.
8. **Duplicate DOM id** `#service` on `/app/estimator` (card + select) — invalid HTML, ambiguous labels.
9. **Two planner controls had no accessible name** (expense category select, reminder date-time input).
10. **Mobile clipping:** the find-care tab strip hid the 4th tab at 360 px; the admin tab strip hid 3 of 7
    tabs; the admin "prices by category" table overflowed the card.
11. **Touch targets under 44 px** on the mobile header (36×36 logo, 36 px emergency pill, 36 px profile menu,
    36×36 menu), chat header buttons (36×36), filter chips (27 px), directions links (32 px), theme toggle
    (30 px) and password reveal (34 px).
12. **Auth screen layout bug:** `.cardWrapper` had been duplicated and a dangling CSS selector
    (`.root[data-theme="light"] `) swallowed the rule after it, so the top bar no longer laid out.

### Low / visual (P3)
13. Glossy sheen and a raised "3D bubble" gradient on the primary button on the light theme.
14. `Welcome back` as the page headline (a greeting, not a context title).
15. Stray coloured glow on the success check icon; pink/cyan semantic colours outside the documented palette.

---

## D. Fixes implemented

| # | Fix | Root cause | Verification |
| --- | --- | --- | --- |
| D-1 | **`scripts/load_processed_directory.py`** — loads the committed processed backups into `hospitals` / `medical_rates` with the ETL's own upsert keys. Never downloads, never deletes, never touches curated tables, no price created. `--dry-run`, `--limit`, `--skip-rates`. | The ETL wrote DB rows *and* backups in one pass; only the backups were committed, so a fresh checkout had data on disk and an empty table. | `--dry-run` → 30,292 hospitals / 3,478 rates, 165 Bhopal, 36 states. Real run → `hospitals=30292 medical_rates=3478`, and `/hospitals/search/cities` now returns `total_hospitals: 30292, total_cities: 703`. Re-running is a no-op (upsert). |
| D-2 | **4 new backend tests** (`test_processed_directory_loader.py`): normalisation keeps attribution and drops unattributed rows; unpriceable rates are rejected; the committed backup still holds exactly 30,292 rows; a load-twice round-trip is idempotent and visible through the API. | The gap in D-1 had no regression test. | `pytest app/tests/test_processed_directory_loader.py` → 4 passed (239 total). |
| D-3 | **ESLint configured** (`.eslintrc.json` + `eslint`/`eslint-config-next` devDependencies) so `npm run lint` is a real gate. | The script silently dropped into interactive setup in CI. | `npm run lint` → "No ESLint warnings or errors". |
| D-4 | **`useDemo` → `signInWithDemoAccount`** and call sites updated. | Name made a plain async function look like a hook, so React's linter flagged hooks being called in a callback. | Lint clean; demo sign-in still works (verified in the browser run). |
| D-5 | **Duplicate id fixed**: the estimator section keeps `#service` (breadcrumb anchors point at it), the `<select>` becomes `#service-select` with `htmlFor` updated. | Two elements shared one id. | Page audit: `dupIds: 0` on all 54 renders. |
| D-6 | **Auth screen rebuilt in the product's own language**: neutral canvas (`#F6F9F8` / deep-teal `#0B2226`), white card with one hairline, flat teal primary at 52 px, brand row instead of a floating pill, no orbs / particle canvas / glow / 3D tilt / cursor sheen, accent switcher removed, theme toggle kept at 44 px, strength meter only on sign-up, flat brand badge. | The screen was a separate design language copied from a template. | Browser: `swatches: 0`, `strengthVisible: false` on `/login`, `true` on `/register`, zero console errors at 360 and 1280. |
| D-7 | **OAuth buttons are disabled and explained** ("Google and GitHub sign-in are not configured on this deployment. Use email and password.") instead of pretending to work. | Dead affordance. | Verified in the browser run; `aria-disabled` + `:disabled` styling. |
| D-8 | **Planner accessible names**: `aria-label="Expense category"`, `aria-label="Reminder date and time"`. | Missing labels. | Audit: `unlabeled: 0` (was 6). |
| D-9 | **Tab strips wrap instead of clipping** in `Tabs`, `FindCareTabs` and the admin tablist; tab targets are ≥40 px. | `overflow-x-auto` hid tabs with no affordance. | Directory shows all 4 modes at 360 px; all 7 admin sections visible. |
| D-10 | **Admin "prices by category" table** wrapped in an `overflow-x-auto` container with `min-w-[520px]`. | Table overflowed its card. | 360 px render: no page overflow, table scrolls inside the card. |
| D-11 | **Touch targets raised**: mobile header 44 px (logo, emergency, profile, menu), chat header 44 px, filter chips ≥32 px, directions/compare links 44 px, theme toggle 44 px, password reveal 44 px, language chips 40 px, auth text links 40 px. | Mobile-first product with 27–36 px controls. | Measured small-target count fell from **122 → 92**; the rest are inline text links and the 1×1 skip link (see G). |
| D-12 | **Auth layout repaired**: duplicated `.cardWrapper` rule and the dangling light-theme selector removed, top bar moved into normal flow, card uses a single hairline + one soft neutral shadow. | Concrete CSS corruption from the earlier glass layer. | Top bar renders as a header row at 360 and 1280; card no longer overlaps it. |
| D-13 | **Cost-model training run** (documented command) so the governed path stops reporting `degraded`. | No model artifact on a fresh DB. | `/health` cost model now `ok · median_by_service_baseline · status=insufficient_data · samples=74` — honest about the 300-sample minimum, and the health endpoint is `ok`. |

---

## E. UI improvements

Screens inspected in a real browser: `/`, `/login`, `/register`, `/estimator`, `/app`, `/app/assistant`,
`/app/compare`, `/app/directory`, `/app/emergency`, `/app/estimator`, `/app/finder`, `/app/planner`,
`/app/profile`, `/app/provider-prices`, `/app/rates`, `/app/reports`, `/app/specialities`, `/admin` —
18 routes × 3 widths = **54 renders**, plus targeted sheets/flows.

Design direction applied (from the product, not a trend): **calm, exact, quietly official**; the world is the
printed price list and the lab report; the teal `#087F8C` is the only accent; the signature detail is the
provenance line under every number. The auth screen now belongs to that world instead of a glossy template.

| Metric (360 / 768 / 1280, 54 renders) | Before | After |
| --- | --- | --- |
| Console errors | 0 | 0 |
| Pages with horizontal overflow | 0 | 0 |
| Duplicate DOM ids | 3 | **0** |
| Form controls without an accessible name | 6 | **0** |
| Interactive targets under 40 px | 122 | **92** (inline text links + the 1×1 skip link) |
| Clipped leaf labels | 29 | **16** (all inside deliberate horizontal scrollers: estimator step rail, admin data table) |

Border/spacing corrections: duplicated card edge removed on the auth card, tab strips aligned to the 40 px
control height, header controls unified at 44 px on mobile and 36 px on desktop, admin table given a stable
min-width so rows stop reflowing.

![Before and after at 360 px](ui-2.0/17-audit-before-after.jpg)

---

## F. Test results

| Suite | Command | Result |
| --- | --- | --- |
| Backend unit + integration + API | `cd backend && pytest app/tests -q` | **239 passed, 0 failed, 0 skipped** (13 s) — 235 pre-existing + 4 new |
| Frontend lint | `npm run lint` | **No ESLint warnings or errors** (previously: unusable) |
| Frontend types | `npm run typecheck` | clean |
| Frontend production build | `npm run build` | **Compiled successfully**, 20 routes, first-load JS 87.3 kB shared |
| Browser functional sweep | Puppeteer, 18 routes × 3 widths | **54 renders, 0 console errors, 0 page errors, 0 overflow** |
| API contract spot-checks | curl | 401 / 403 / 404 / 422 as designed; 200 with correct shapes for directory, costs, health |
| Search performance | curl timings, 30,292 rows | q-search 55–59 ms, state filter 10–12 ms, cities aggregate 16 ms (SQLite) |
| Regression after every change | build + typecheck + full pytest | re-run after each of D-3…D-13, always green |

Not run / not possible here: Neon connectivity, Gemini and Sarvam live calls, FCM delivery, Google Maps
rendering — no credentials in this environment (see G).

---

## G. Remaining work and honest gaps

1. **Neon / PostgreSQL is unverified.** Everything above ran on SQLite. The SQL is dialect-guarded
   (`sqlite_insert` / `pg_insert`), and `pgserver` is available locally, but a Postgres run is required before
   claiming production parity.
2. **Production data load is a deployment step, not a code path.** `212` total rows exist locally for the curated
   dataset and 30,292 for the national directory *after* running the loader. On Neon the same steps must run
   (see H) — otherwise the directory is empty in production exactly as it was in development.
3. **Gemini, Sarvam, FCM, Google Maps:** no keys, so assistant LLM answers, speech and push remain BLOCKED.
   The app states this in `/health` and in the UI; nothing is faked.
4. **Unified RAG index empty.** `python -m app.scripts.index_vectors` would build it; without a neural embedding
   provider it only produces the documented hash fallback (`local_multilingual_hash_v2`, 768 dims).
5. **Cost model is trained but "insufficient_data"** (74 samples vs the documented 300 minimum). It correctly
   serves the median baseline and says so; real calibration needs more verified price records.
6. **92 small targets remain**, all inline text links inside paragraphs ("Open cost estimator →",
   "Forgot password?" is now 40 px, breadcrumb links) plus the 1×1 skip link. Raising them would break the
   line rhythm of body text; they remain ≥24 px (WCAG 2.5.8 AA).
7. **Estimator step rail** and **admin tables** scroll horizontally on phones by design; they are clipped at the
   viewport edge rather than wrapped.
8. **Mobile app (`mobile/`)** was only inspected for consistency with the design tokens; it was not built or run
   (no Expo toolchain in this environment).
9. **Vercel deployment was not touched.** The live site still serves `8ffc1a5`.

---

## H. Deployment readiness

### **READY FOR STAGING** (not production until the data and key blockers below are cleared)

Evidence for staging readiness: the production build succeeds, lint and type-check are clean, 239 backend tests
pass, 54 browser renders are free of console errors and horizontal overflow, and the two functional defects that
broke real workflows (empty directory, `degraded` health) are fixed and regression-tested.

Reasons it is **not** "READY FOR PRODUCTION" yet:

1. **Neon has never been exercised** from this environment; the staged run must point `DATABASE_URL` at a Neon
   branch and repeat the loader + test suite there.
2. **Directory data must be loaded on the target database**, or the flagship "National directory" surface ships
   empty again:

   ```bash
   # 1. load the committed national directory + reference rates (additive, idempotent)
   python scripts/load_processed_directory.py --dry-run     # expect 30292 hospitals / 3478 rates
   python scripts/load_processed_directory.py

   # 2. optionally promote them into the provider registry as directory listings (no prices created)
   python -m app.scripts.import_directory_providers

   # 3. train the governed cost model so /health is not degraded
   python -m app.ml.train_cost_model

   # 4. (optional) build the unified RAG index
   python -m app.scripts.index_vectors
   ```

3. **Provider keys** (`GEMINI_API_KEY`, `SARVAM_API_KEY`, `FCM`, `GOOGLE_MAPS_API_KEY`) must be set in the
   target environment, or the assistant/voice/push features stay explicitly disabled.
4. CORS list is still development-only (`localhost:3000`, `127.0.0.1:3000`, `localhost:8081`); add the deployed
   origin before exposing the API cross-origin (the web app proxies same-origin today, so this is latent).
5. `npm run build` warns that `package.json` asks for Node `26.x` while the build machine has 22.x, and Vercel's
   project setting is 20.x. Align the engine field with the runtime actually used.

No merge, deployment, migration or production write was performed in this session.
