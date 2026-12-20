# Security and privacy

## Implemented controls (executed in tests)

| Control | Implementation | Evidence |
| --- | --- | --- |
| Password hashing | bcrypt, cost 12, direct `bcrypt` (no passlib shim) | `tests/test_security.py` |
| Password policy | ≥ 10 chars, not all digits, not a known-weak list | weak & digits-only ⇒ 422 |
| Authentication | Short-lived JWT access (30 min) + separate refresh token | refresh ≠ access asserted |
| RBAC | `require_role("admin")` dependency; role escalation blocked at registration | patient → `/admin/*` ⇒ 403 |
| Object-level auth | Every plan/report/appointment query filtered by `user_id` | cross-user report ⇒ 404 |
| Signed downloads | Single-use-style token, TTL ≤ 600 s; bogus token ⇒ 403 | tested |
| Rate limiting | Sliding window per IP+route via middleware | 3rd call in window returns 429 |
| Security headers | `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, HSTS in prod, Permissions-Policy | asserted on `/health` |
| CORS | Explicit origin allowlist (`WEB_ORIGIN`); no `*` with credentials | config |
| Audit trail | `audit_logs` append-only for admin price actions, consent, account deletion | admin tests |
| Consent | `consents` table with type, granted flag, policy version, timestamps | profile tests |
| Account deletion | Cascades plans, appointments, reports, conversations, expenses; anonymises audit actor | tested |
| Secrets | Only `NEXT_PUBLIC_*`-safe values in the browser; all provider keys server-side | code review |
| Error shape | Uniform `{"error": {code, message, details}}`; no stack traces in responses | tests |
| Input validation | Pydantic v2 models, negative price ⇒ 422, source URL required | tests |

## Authorization model

- **Patient**: own profile, consents, plans, expenses, appointments, reports, conversations;
  read-only public pricing/directory.
- **Admin**: everything above plus pricing verification, sources registry, audit logs,
  model registry/training, feedback resolution, analytics.
- Admin-only routes are mounted under `/api/v1/admin/*` and guarded at router level, so a new
  route cannot accidentally ship unprotected.

## Row-level security (production)

Application-level checks are the primary control. Defence in depth is provided by the SQL in
`infra/db/postgres_init.sql`:

```sql
ALTER TABLE plans ENABLE ROW LEVEL SECURITY;
CREATE POLICY plans_owner ON plans
  USING (user_id = current_setting('app.user_id', true));
```

The API sets `app.user_id` per transaction when running on PostgreSQL. This has **not** been
executed against a live Postgres cluster in this environment (SQLite dev DB), so treat it as
reviewed-but-unverified until the first staging deploy.

## Data handling

- Health profile fields are optional; nothing is required to use the estimator.
- AI consent is a separate toggle from terms acceptance; withdrawing consent stops new AI calls.
- Report files are private: no public bucket, no guessable URLs, download via expiring token.
- Logs deliberately exclude message bodies and report text; only counts, engines and flags are
  aggregated for the AI monitor.
- No third-party analytics SDK is embedded in the web or mobile clients.

## Voice and AI data flow

In the Sarvam fallback, audio is uploaded to **your** API, which calls Sarvam server-side. The
browser never sees a Sarvam key. In **Live** voice mode the browser's own `SpeechRecognition`
service produces the transcript, so that audio is handled by the browser/OS speech provider and
is not uploaded to PulseLine for transcription; the UI says this explicitly. Assistant prompts
include only the message plus retrieved context — no email, phone or user id is sent to Gemini.
When a key is missing the product degrades honestly instead of silently calling another vendor.

## DPDP Act 2023 — position

Engineering controls implemented: notice at signup, granular consent, purpose limitation,
data minimisation, deletion, audit, breach-ready logging (no PII in logs).

**We do not claim compliance.** No DPIA, no grievance-officer appointment, no data-processing
agreements with Gemini/Sarvam/S3, and no consent-manager integration exist yet. Those are
organisational and legal deliverables, listed in `docs/LIMITATIONS.md`.

## Reporting a vulnerability

Open a private security advisory on the repository. Do not file public issues containing
patient data, credentials, or reproduction steps against a live deployment.
