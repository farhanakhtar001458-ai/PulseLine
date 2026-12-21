# Family login & family sharing

A patient can invite a relative to **view** their reports, care plans and appointments. The relative
gets their own PulseLine account; nothing is merged, and neither party can write to the other's
records.

This is the implementation of the functional spec in
`PulseLine फैमिली लॉगिन वेब कोड.pdf`. The spec's backend zip (`family_login.zip`) was **not** part of
this drop, so the endpoints were built here against the repository's own models, auth, audit and
error conventions rather than pasted from the zip. The three frontend files from the PDF were
adapted to the real helpers (`api()` from `web/lib/api.ts`, `useAuth()` from `web/lib/auth.tsx`)
instead of the spec's assumed `apiFetch` and `localStorage["access_token"]`.

## 1. Data model (additive, no migration)

Two new tables, created by `init_db()`'s `create_all` on the next start. No existing table, column or
index is altered, and nothing is dropped.

| Table | Purpose | Notes |
|---|---|---|
| `family_links` | one row per owner → member grant | `(owner_id, member_id)` unique; three boolean permissions; `created_at` is the "since" date |
| `family_invites` | single-use invitations | stores `token_hash` (SHA-256), never the token; `expires_at`, `accepted_at`, `accepted_by`, `revoked_at` |

Both `owner_id` and `member_id`/`owner_id` cascade on user deletion, so deleting an account removes
its shares and invitations.

## 2. Endpoints

All under `/api/v1`, all requiring a bearer token except `POST /family/invites/accept` (which accepts
either an anonymous visitor creating an account or an already-signed-in member).

| Method | Path | Who | Behaviour |
|---|---|---|---|
| GET | `/family` | member of either side | `{members, shared_with_me}` — each entry: `link_id`, `user_id`, name, email, three permissions, `since` |
| GET | `/family/invites` | owner | `{invites[], expires_in_days, note}`; each invite has `expired` and `accepted` flags |
| POST | `/family/invites` | owner | `{email}` → `201 {invite_id, email, token, invite_path, expires_at, note}` — the token exists only in this response |
| DELETE | `/family/invites/{id}` | owner | `204`; revoking an already-revoked invite is idempotent |
| PATCH | `/family/members/{link_id}` | owner | `{can_view_reports, can_view_plans, can_view_appointments}` → updated member; audited |
| DELETE | `/family/members/{link_id}` | owner **or** the member (leave) | `204` |
| POST | `/family/invites/accept` | anyone | `{token, full_name?, password?}` → `{status: "created"\|"linked", user, owner, permissions, tokens?}` |
| GET | `/family/shared/{owner_id}/reports` | granted member | `{owner, read_only: true, shared: true, reports[]}` |
| GET | `/family/shared/{owner_id}/plans` | granted member | same envelope + `plans[]` with totals |
| GET | `/family/shared/{owner_id}/appointments` | granted member | same envelope + `appointments[]` |

Errors use the app's existing envelope (`{"error": {"code", "message", "details"}}`):

| Case | Status | Message |
|---|---|---|
| invite email already in the family / duplicate active invite / own email | 409 | explains which rule fired |
| invite unknown token | 404 | "This invitation link is not valid" |
| invite revoked | 409 | "This invitation was revoked by the account owner" |
| invite already used | 409 | "This invitation has already been used" |
| invite expired (7 days) | 409 | "This invitation link has expired. Ask for a new one." |
| signed-in user with a different email than the invite | 403 | "This invitation is for a different email address…" |
| anonymous accept, email already has an account | 409 | "…Log in first, then reopen this invite link." |
| not a member of the owner | 403 | "This account has not shared anything with you" |
| permission switched off | 403 | "The account owner has not granted access to care plans." (per data class) |

## 3. Security properties

- **Read-only.** Shared data is served only from `GET` endpoints scoped by the link. Every mutation
  endpoint in the app still filters on `user_id == current user`, so a member attempting
  `PUT /plans/{owner_plan}` gets `404` (asserted in `test_family.py`).
- **Token never stored.** `secrets.token_urlsafe(32)` is returned once; only
  `sha256(token)` is persisted. The UI keeps the assembled link in React state only — it is never
  written to `localStorage`, cookies or the URL bar, and no log line prints it.
- **Single use, seven days.** `accepted_at` and `expires_at` are enforced on every accept attempt.
- **Immediate revocation.** Removing a member or switching a permission off takes effect on the next
  request; there is no session cache to wait out.
- **No account merging.** Accepting never re-uses or resets an existing account: an anonymous accept
  refuses to touch an existing email, and a signed-in accept only links the session that already
  belongs to the invited address.
- **Abuse limits.** At most 5 open invitations and 8 members per owner; invite creation and accept
  both pass through the existing per-IP rate limiter; every invite, revoke, permission change, accept
  and removal writes an `audit_logs` row.
- **Open-redirect safety.** `?next=` on the sign-in page only accepts same-origin paths beginning
  with a single `/`; `//evil.example` is rejected.

## 4. Frontend

| File | Role |
|---|---|
| `web/lib/family.ts` | types + typed helpers over `api()`; `passwordProblem()` mirrors the backend password rule; `PERMISSION_LABELS` |
| `web/app/app/family/page.tsx` | the menu destination: page header + the same `FamilySection`, so family sharing is reachable from the sidebar/drawer at **My health → Family sharing** (`/app/family`) and not only from the profile page |
| `web/components/FamilySection.tsx` | mounted in `web/app/app/profile/page.tsx` (section anchor `#family`) and on `/app/family`; invite form, one-time link banner (copy + WhatsApp), pending invites with `Expired` badge and revoke, members with three instant switches and remove, "shared with me" links, skeletons/empty/error states |
| `web/app/accept-invite/page.tsx` | `<Suspense>`-wrapped; token from the query string; new-account form (`minLength` 2 / 8 + letter+number); one-click accept when already signed in; stores tokens with `setTokens()` then `refresh()` — the same path the login page uses — and redirects to `/app` |
| `web/app/app/family/[ownerId]/page.tsx` | read-only viewer (the page the PDF said was missing): three tabs, parallel fetch, per-tab 403 handling, "Shared with you — view only" |

Navigation: the entry lives in the shell's "My health" group with a bilingual label
(`Family sharing` / `परिवार शेयरिंग`), so it appears in the desktop sidebar and the mobile drawer.
`/app/family` stays highlighted while a member is reading a shared record at
`/app/family/{ownerId}`.

Design follows the existing Flat Liquid Glass system: one frosted card per block
(`rounded-[20px]`, single 1px edge, one inner rim highlight), teal `#087F8C` for primary actions,
`#16845B` for WhatsApp, `#B42332` for removal, ≥44px touch targets, `role="switch"` toggles with
`aria-checked`, and the repo-wide `prefers-reduced-motion` rule already disables transitions. Icons
are inline lucide-geometry SVGs because the repository has no `lucide-react` dependency and every
other component draws its own icons.

## 5. Verification

| Check | Result |
|---|---|
| `pytest -q` (backend) | **330 passed, 2 skipped** — 19 new family tests |
| `npm run typecheck` | clean |
| `npm run lint` | no warnings or errors |
| `npm run build` | compiled; `/accept-invite` and `/app/family/[ownerId]` present (21 routes) |
| Live flow through the Next proxy | login → invite (201) → listed → anonymous accept (created, tokens) → owner sees member → member sees owner → shared plans/appointments visible, reports empty → member `PUT /plans/{id}` 404 → plans permission off → 403 with the per-class message → reports still 200 → member removed → 403 → anonymous 401 |
| Rendering | `/app/profile`, `/accept-invite?token=…`, `/app/family/<id>` all return 200; the signed-in sections are client-rendered behind the auth gate, so the family markup is not in the server HTML (verified by typecheck/build and the API contract instead of a screenshot — this sandbox has no browser) |

## 6. Deployment notes

- No new environment variables and no new services. The two tables appear on the next deploy via
  `init_db()`'s `create_all`; there is still no Alembic in this repository, so a future *column*
  change would need one (adding tables does not).
- Invitation links are built from `window.location.origin`, so they automatically use the production
  origin (`https://pulselin-health.vercel.app` or the custom domain) with no config.
- WhatsApp sharing opens `https://wa.me/?text=…` in a new tab; the sender's own WhatsApp account does
  the sending, so no WhatsApp API key is involved.
- Email delivery is deliberately out of scope: the link is shown once in the UI and shared by the
  owner (copy / WhatsApp). A mail provider would be a separate, additive change.
