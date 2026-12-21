# What is not done — honest gap ledger

Last updated 2026-12-20. This is the answer to "kya kya nahi hua". It lists everything that is
missing, unverified, or only partially built, with the reason and what closing it would take.
Nothing here is hidden in marketing language.

Legend: **A** = blocked by environment/keys, **B** = not built, **C** = data gap,
**D** = operations/legal, **E** = test gap.

## A. Implemented, but the live vendor call was never executed

| # | Gap | Why | To close |
| --- | --- | --- | --- |
| A1 | Gemini answers (RAG + LangChain chain) never ran against the real API | No `GEMINI_API_KEY` | Add key, ask a Hinglish + Hindi question, verify citation behaviour and latency |
| A2 | Gemini multilingual embeddings never ran | Same key | Add key, re-run `python -m app.scripts.index_vectors`, confirm 768d vectors and `gemini:text-embedding-004` in `/health` |
| A3 | Sarvam Saaras v4 STT never transcribed audio | No `SARVAM_API_KEY` | Add key, upload Hindi + Hinglish clips, check WER and consent gating |
| A4 | Sarvam Bulbul v4 Flash TTS never produced audio | Same key | Add key, verify Devanagari pronunciation and audio format handling |
| A5 | Sarvam Vision OCR never called | Endpoint not provisioned on the account | Confirm the exact Vision endpoint and payload; RapidOCR is what actually runs |
| A6 | Google Maps distances/places/geocoding never called | No `GOOGLE_MAPS_API_KEY` | Add key, compare against haversine, check quota costs |
| A7 | S3 upload/download never exercised | No bucket credentials | Point `STORAGE_*` at a bucket, test signed URLs and deletion |
| A8 | FCM push never delivered to a device | No Firebase project / device token | Add FCM creds, register a device token (endpoint also missing — see B4), send a reminder |
| A9 | PostGIS never enabled | Bundled PostgreSQL 16 build ships only pgvector | Use Neon/Supabase/RDS, run `infra/db/postgres_init.sql` |
| A10 | Row-level security policies never executed | They need PostgreSQL and a non-owner role | Enable RLS on staging, test with a restricted role, prove cross-user SELECT fails |
| A11 | Vercel / Render / Expo EAS never deployed | No credentials used, no resources created | Deploy, run the post-deploy checklist in `docs/DEPLOYMENT.md` |
| A12 | Unified RAG not migrated or bulk-indexed in production | Additive migration/indexing is approval-gated; no production `DATABASE_URL` in the build sandbox | Run the dry run, approve the write plan, migrate, index in batches, resume failures (see `docs/UNIFIED_RAG.md`) |

## B. Not built at all

| # | Gap | Impact | To close |
| --- | --- | --- | --- |
| B1 | No password reset / forgot-password flow | A user who forgets the password is locked out | Email provider + single-use, expiring reset token |
| B2 | No email or phone verification, no OTP | Anyone can register with someone else's email | Verify endpoint + rate-limited OTP provider |
| B3 | No legal pages (`/privacy`, `/terms`, DPDP notice) | Consent references a policy that has no page | Draft with counsel, publish, version the consent record |
| B4 | Mobile has no FCM token registration | Push cannot work even with keys | Device token endpoint + Expo notifications wiring |
| B5 | No doctor directory entries | `GET /hospitals/{id}/doctors` returns an honest empty state | Verify individual doctors from attributable sources; do **not** invent them |
| B6 | No booking, payment, or real appointment confirmation | Planner appointments are personal reminders only | Provider integration or a phone-confirmation workflow |
| B7 | No automated price re-verification | Freshness depends on an admin revisiting sources | Scheduled job + expiry alerts + verification SLA |
| B8 | No Alembic migrations | `create_all` cannot evolve an existing production schema; the unified RAG schema uses an additive, idempotent SQL migration instead | Introduce Alembic before the next non-additive schema change |
| B9 | No CI pipeline | Nothing runs tests automatically on push | GitHub Actions: pytest, `tsc`, `next build`, migration check |
| B10 | No admin MFA | A stolen admin password exposes the pricing dataset | TOTP for admin accounts |
| B11 | No background worker / queue | OCR and exports run inside the request | Celery/RQ/Arq once volume grows |
| B12 | No full Hindi UI | Only nav, assistant, report summaries and emergency copy are bilingual | Reviewed Hindi copy per screen; no runtime machine translation of medical text |
| B13 | No offline mode in the mobile app | Poor connectivity breaks the dashboard | Cached last estimate + queued actions |
| B14 | No Play Store assets (icon set, screenshots, listing, demo video) | Cannot publish | Design pass + EAS build + store listing |
| B15 | No scheduled unified-index refresh | Source edits are picked up only when the CLI is run | Add a cron/worker running `index_rag index --execute` with checkpoint/health alerts |

## C. Data gaps

| # | Gap | State | To close |
| --- | --- | --- | --- |
| C1 | Only 74 attributable price records (target 300+) | 70.4% catalogue coverage | Continue manual, source-cited collection |
| C2 | No X-ray prices | Official pages exposed no per-protocol table | Find a publishable source or leave unpriced |
| C3 | No doctor consultation, surgeon, ICU/day or package prices | Not collected | Research hospital tariff sheets; never infer from test prices |
| C4 | Diwakar ₹2,499/₹1,499/₹999, RKMCHRC ₹2,600 CT / ₹250 CBC | Unverified at source | Verify on the provider's own page before promotion |
| C5 | Third-party figures may be stale | Medifee rows badged `third_party_unverified` | Re-check and date-stamp; keep them out of `high` confidence |
| C6 | Government CGHS/PM-JAY rate cards | 3,478 rows ingested (2,003 CGHS + 1,401 PM-JAY + 74 provider); MP state rates absent | Keep rates labelled as benchmarks, never hospital quotes; add state rates only from attributable sources |
| C7 | No live bed / ICU / ambulance availability | No such feed exists publicly | Partner integration only; until then the UI says so |
| C8 | Model still `insufficient_data` | 74 < 300 samples | Reach the threshold before any ML number is served |

## D. Operations, security and legal

| # | Gap | Current state |
| --- | --- | --- |
| D1 | No DPIA, no DPDP audit, no consent-manager integration | Engineering controls only; compliance explicitly not claimed |
| D2 | No penetration test, SAST/DAST, or dependency audit in CI | Out of scope here |
| D3 | No load or soak testing | Unknown behaviour beyond a handful of users |
| D4 | Rate limiting is in-process per worker, per IP | Swap to Redis for multi-instance; add per-user limits |
| D5 | No monitoring, alerting, or error tracking (Sentry/Prometheus) | `/health` only |
| D6 | No backup/restore drill | Neon PITR mentioned, never executed |
| D7 | No secret rotation procedure | Env vars only |
| D8 | No data-retention or purge job | Deletion is user-initiated; no scheduled retention |
| D9 | No accessibility audit (WCAG) | Keyboard focus styles exist; never tested with a screen reader |

## E. Test gaps

| # | Gap |
| --- | --- |
| E1 | No browser end-to-end suite (Playwright): the UI was exercised with HTTP checks, not clicks |
| E2 | No mobile UI or device tests |
| E3 | No PostgreSQL-specific test run in CI (the suite runs on SQLite; pgvector was verified manually) |
| E4 | No coverage measurement |
| E5 | No assistant quality/safety evaluation set (beyond scripted pytest cases) |
| E6 | No OCR accuracy benchmark against real, varied lab reports |
| E7 | Voice, Maps, FCM and S3 paths have no automated tests because they need credentials |

## What is genuinely done

For balance: the estimator, provenance and insufficient-data rules, provider comparison,
discovery, assistant with emergency/scope guards and citations, report OCR (PaddleOCR) and
summaries, planner and expenses, exports, appointment reminders, admin verification workflow
with audit trail, RBAC, consent, deletion, pgvector retrieval, XGBoost benchmark pipeline, and
the bilingual shell — all run today, with **92 passing backend tests**, a clean web build and a
clean mobile typecheck. See `docs/TEST_RESULTS.md` for the executed output.
