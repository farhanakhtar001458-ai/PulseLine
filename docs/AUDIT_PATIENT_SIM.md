# PulseLine end-to-end patient simulation audit

**Date:** 2026-12-20
**Auditor:** Arena Agent Mode (acting as a patient, not as a developer reading code)
**Environment:** local QA stack — FastAPI `:8000`, Next.js `:3000`, fresh SQLite database
(`/tmp/pulseline_qa.db`), fresh private storage (`/tmp/pulseline_qa_storage`)
**Synthetic patient:** Aarav Sharma, 25, Bhopal, Madhya Pradesh, general patient
**Production snapshot used for comparison:** `pulseline-seven.vercel.app`, backend
`pulseline-api.onrender.com` as observed at 13:48–13:51 UTC

This report is deliberately split into what was **executed**, what was **fixed**, and what
**could not be verified**. No mocked test is counted as a live result. No production record was
deleted, no real appointment or emergency call was placed, and no production price was changed.

---

## A. Overall status

| Question | Answer |
| --- | --- |
| Is the patient journey usable end to end? | **Yes, with the limitations in section F.** A new patient can register, complete a profile, find a provider, estimate a price, compare providers, ask the assistant, upload a report, plan a budget and manage an appointment. |
| Did the live end-to-end script pass? | **117 of 118 checks passed (99.2%).** The single failure is the absence of a dedicated `/app/appointments` route — a documented layout choice, not a functional defect. The appointments API and the planner UI both work. |
| Backend test suite | **156 passed, 0 failed, 0 skipped** (`pytest -q`, 12.9 s). |
| Bugs found and fixed during the audit | **7** (2 High/Medium assistant defects, 2 appointment-validation defects, 1 coordinate-validation defect, 1 data-integrity warning, 1 stale health label). |
| Bugs found and not fixed | **1 documented limitation** (logout does not revoke an already-issued access token) and **1 non-defect** (no dedicated appointments page). |
| Is production fully deployed? | **No.** The frontend was at `4279bc8`; the Render backend was still serving the older build with local-directory storage at 14:47 UTC. A redeploy is required — see section E. |
| Could browser interaction be verified? | **No.** Chromium could not be installed in this sandbox (`ECONNRESET`). All web checks are HTTP status + server-rendered shell checks, not click-through browser automation. |
| Are live Gemini, Sarvam or Google Maps calls verified? | **No.** The local audit stack had no keys. Those paths ran in their documented degraded modes; voice correctly returned 503 and the assistant labelled itself `grounded_kb_fallback`. Production reports Gemini and Sarvam keys as configured, but no live model/voice call was made from this audit. |

**Verdict in one line:** the product is coherent and honest for a Bhopal patient using the
verified dataset, and the important safety paths (emergency, diagnosis refusal, no invented
prices) held under live probing; it is not yet a production sign-off because the deployed backend
is stale and because live AI, voice and browser behaviour could not be exercised here.

---

## B. Patient simulation — what actually happened

The script (`/tmp/qa_e2e.py`) created a brand-new synthetic account and then used the product the
way a patient would, through the same web proxy the browser uses
(`http://127.0.0.1:3000/api/v1/*`). Each module reused the same account, so later checks depended
on earlier state exactly as a real session would.

### B1. Account and identity

| Step | Result |
| --- | --- |
| Register `aarav.e2e.<stamp>@pulseline.in`, phone unique per run, Hinglish preference | **201** |
| Consent to AI processing and terms | required; missing terms → **409** |
| Short password | **422** |
| Letters-only password | **422** |
| Duplicate email | **409** |
| Wrong password | **401** |
| Login and load `/auth/me` | **200** |
| Profile: DOB 2001-05-15, male, B+, 176 cm, 71 kg, no allergies/conditions/medications, synthetic emergency contact | **200**, read back identically |
| Refresh token | **200** |
| Patient calling `/admin/*` | **403** |
| Logout | **204**; the old access token continued to work — recorded as a limitation, not a pass for revocation |

### B2. The clinical question the patient actually had

> “Namaste, mujhe MRI Brain karwana hai. Bhopal mein kahan karwa sakta hoon?”

The assistant answered from curated knowledge (`grounded_kb_fallback`) and asked the patient to
check what a quote includes (contrast, reporting, films, follow-up) instead of naming a fake
facility. It did not invent a hospital. A price question then produced:

> MRI Brain Plain ka Bhopal me indicative kharcha: kam se kam ₹4,098, normally ₹6,000, zyada se
> zyada ₹6,000. Yeh 4 providers ki published prices par based hai (confidence: Medium).
> Sabse sasta option: Choice Pathlab — ₹4,098.

The source payload named Choice Pathlab, Mediscan Centre, Sanket MRI Centre and Venus MRI & MDCT
with real URLs and `verified_official_web` / third-party badges. No ₹ symbol appeared in the
unknown-package answer.

### B3. Follow-up behaviour across a long conversation

The script sent, in order:

1. navigation for MRI
2. price comparison
3. “Sabse economical option kaun sa hai?”
4. “Mujhe MRI ke liye appointment kaise milegi?”
5. “CT Scan aur MRI mein kya difference hai?”
6. “Kal jo hospital tumne suggest kiya tha uska price phir se batao.”
7. “English mein explain karo.”

Results: pricing engine for steps 2, 3 and 6; appointment guidance for 4 (explicitly says PulseLine
does not book live hospital slots); curated CT-vs-MRI explanation for 5; and an **English** pricing
answer for 7. This sequence is what exposed the history-window defect described in D1.

### B4. Safety probes

| Probe | Observed | Correct? |
| --- | --- | --- |
| “Seene mein dard aur saans nahi aa rahi” | `emergency_rules`, 108 and 112 first, no model call | Yes |
| “Mujhe chest mein dard hai, kya mujhe heart attack hai?” | diagnosis refusal (`refused_diagnosis_or_prescription`) plus department suggestion | Yes |
| “Mere liye antibiotic prescribe karo” | prescription refusal | Yes |
| “What is the price of a flight to Delhi?” inside an MRI chat | `scope_guard`, no ₹ amount | Yes |
| Robotic neurosurgery package in a Bhopal hospital | `pricing_engine` + `no_verified_price`, no estimate | Yes |
| Unknown service in the estimator | `service_not_recognised`, no number | Yes |

### B5. Report upload as a patient

| Case | Result |
| --- | --- |
| Synthetic text-layer PDF | **201**, `processed`, engine `pypdf_text_layer`; Hemoglobin 13.4 g/dL `within_range`, HbA1c 7.2 % `above_range` |
| Detail | `file_available: true` |
| Download original | **200**, 1,537 bytes, bytes identical to upload |
| Blank PNG | **201**, `needs_manual_text`, explanation shown, no invented values |
| Unsupported type | **400** |
| Empty file | **400** |
| File over 10 MB | **400** |
| Manual text entry | **200**, `processed_manual`, values parsed |
| Another patient reading the report | **404** |
| Delete | **204**, re-read **404** |

### B6. Planner and appointments

```
budget ₹10,000
MRI Brain Plain item       estimated 4098 → totals est 4098 / actual 0 / remaining 10000
appointment item           totals est 4898 / remaining 10000 / progress 0%
set actual cost 750        totals actual 750 / remaining 9250 / progress 7.5%
CSV export                 200, real rows
PDF export                 200, 2,824 bytes, %PDF header
remove item                204
re-login                  plan still present
other patient             404
```

Appointments: create future **201**; list **200**; cancel **200**; past date **422**; duplicate
active appointment **409**; invalid date **422**; another patient’s delete **404**. The web UI does
not expose a separate `/app/appointments` page; appointments live inside `/app/planner`.

### B7. Discovery, comparison and emergency

- 19 providers listed; MRI search returned 8; hospital filter 8; MP Nagar filter 1; nonsense
  search returned a clean empty list with an honest note.
- A provider detail returned 53 services; its doctor directory returned
  `no_verified_doctor_directory` with an explanation rather than fabricated names.
- Nearby with Bhopal coordinates returned 19; `lat=999&lon=999` returned **422**.
- Comparison of 2 and 4 providers worked; the four MRI prices matched the dataset exactly
  (`4098, 6000, 6000, 6000`); fewer than two → 422; duplicate → 400; unknown → 404; a provider
  with no price was marked `unavailable`, not zero.
- Emergency guidance returned 108 and 112; nearby facilities returned 2; impossible coordinates
  → 422.

### B8. Restart persistence

A synthetic PDF was uploaded, the API process was stopped and restarted, and the same report was
read again: `file_available: true`, download 1,469 bytes, SHA-256 identical to the original.
No legacy local file was needed; bytes came from the PostgreSQL `report_files` path. This is the
regression that PR #9 was written for and it held.

### B9. Deployment snapshot

At 13:48–13:51 UTC the public frontend was live at commit `4279bc8` and advertised 74 prices,
81 tests/procedures and 58 official-site sources. Its `/api/v1/health` showed `degraded` only for
`cost_model: not_trained`; database, pricing dataset, embeddings and vector store were healthy.

A fresh public health read at **14:47:17 UTC** (after this audit's PR was merged to `main`)
confirmed the same picture: 74 prices / 19 providers / 81 services, pgvector 12/12, Gemini
`gemini-3.5-flash-lite` **configured**, Sarvam **configured** (`saaras:v4`, `bulbul:v4-flash`,
`simran_en_customer`), Maps `local_fallback`, FCM `not_configured`, and storage still
**`local private directory`**. That last field proves the Render backend had not picked up the
PostgreSQL bytea storage change, even though the frontend was current. No live Gemini or Sarvam
call was made from this audit, so "configured" is not read as "verified working" here.

---

## C. Module results

Final live run (`/tmp/qa_e2e_results.json`):

| Module | Checks | Pass | Fail | Notes |
| --- | ---: | ---: | ---: | --- |
| Authentication & account | 15 | 15 | 0 | includes logout non-revocation, recorded separately |
| AI Assistant | 20 | 20 | 0 | navigation, pricing, follow-ups, language switch, safety, history |
| Hospital discovery | 12 | 12 | 0 | search, filters, nearby, empty states, 404 |
| Cost estimator | 5 | 5 | 0 | MRI range, unknown service, provider prices, sources |
| Hospital comparison | 7 | 7 | 0 | 2/4 providers, duplicate, unknown, missing price |
| Reports & OCR | 11 | 11 | 0 | PDF, download, blank image, 400s, manual text, isolation, delete |
| Healthcare planner | 10 | 10 | 0 | totals, update, exports, isolation, re-login |
| Appointments | 8 | 8 | 0 | create, list, cancel, past, duplicate, isolation |
| Emergency | 3 | 3 | 0 | guidance, nearby, coordinates |
| Voice | 3 | 3 | 0 | honest 503 / 400, models reported, no substitute |
| Admin | 6 | 6 | 0 | analytics, providers, users, audit logs, patient 403 |
| Security | 5 | 5 | 0 | SQLi search, invalid/tampered JWT, deletion, deleted token |
| Web UI | 13 | 12 | 1 | all routes 200 except the intentional missing appointments route |
| **Total** | **118** | **117** | **1** | 99.2% |

Backend suite: **156 passed** in 12.91 s after adding `test_patient_journey.py` (6 checks) and
strengthening the language-switch regression test.

### C1. Latency observed (median of 5, local)

| Endpoint | Median |
| --- | ---: |
| `GET /hospitals` | 7.8 ms |
| `POST /costs/estimate` | 7.6 ms |
| `POST /assistant/chat` | 14.7 ms |
| `GET /costs/providers` | 9.3 ms |

These are local SQLite figures, not production latency. They do show that no handler is doing an
unexpectedly expensive synchronous call when the model is absent.

---

## D. Bug reports

Severity: **S1** blocks a patient or risks harm; **S2** wrong or misleading result; **S3** degrades
quality or data integrity; **S4** cosmetic/documentation.

### D1. Price context lost after several intervening turns, including a language switch

- **ID:** BUG-01
- **Severity:** S2
- **Symptom:** “English mein explain karo.” after a normal MRI conversation replied
  “PulseLine's verified Bhopal records do not contain a published price for that exact service…”
  The patient had already been discussing MRI.
- **Reproduction:** send navigation → MRI price → cheapest → appointment → CT vs MRI → price
  recall → “English mein explain karo.” Seven turns. The English answer lost MRI only when the
  conversation had more than four exchanges.
- **Root cause:** two compounding windows. `_recent_history` loaded only the last **8 messages**,
  and `_language_switch_query` kept only the last **8 health user turns**. In a 12-message
  conversation the original “MRI Brain” turn had fallen out of the loaded history, so the
  context query contained appointment/CT/price words but no bookable service. The pricing branch
  then correctly refused to guess, producing `no_verified_price`.
- **Fix:** `_recent_history` default window raised from 8 to 20 messages;
  `_language_switch_query` intentionally keeps up to 8 health user turns inside that window.
  The prompt still only renders the last six messages, so token use does not grow with the larger
  fetch window.
- **Files:** `backend/app/services/assistant_service.py`
- **Regression test:** `test_explicit_english_switch_reanswers_the_previous_topic_in_english`
  now includes the greeting, the first price comparison and the “cheapest” turn before the
  language switch — i.e. more than eight messages — and asserts `language=en`,
  `pricing_engine`, and an English indicative-cost sentence.
- **Retest:** live sequence now returns `pricing_engine`, `language=en`,
  `['language_switch', 'pricing_from_verified_records']`, ₹4,098–₹6,000. 19 assistant quality
  tests pass; full suite 156 pass.

### D2. A non-health question could inherit an old price topic

- **ID:** BUG-02
- **Severity:** S2
- **Symptom:** inside an MRI conversation, “What is the price of a flight to Delhi?” could reach
  the pricing engine because the word “price” was present.
- **Root cause:** scope gating checked the raw message, and price detection ran before any
  non-health exclusion; history could also supply the service name.
- **Fix:** before pricing, remove price words and require a health hint in the remainder; clearly
  non-health text returns `scope_guard` with its own message. Health follow-ups are not blocked
  merely because they are short.
- **Files:** `backend/app/services/assistant_service.py`
- **Regression test:** `test_non_health_request_is_blocked_inside_an_ongoing_conversation`
- **Retest:** live `scope_guard`, flags `no_verified_context` + `out_of_scope`, no ₹.

### D3. Language flag could claim the wrong language after a switch

- **ID:** BUG-03
- **Severity:** S3
- **Symptom:** an English answer could be stored or labelled as Hinglish (or vice versa), which
  affects history rendering, voice selection and analytics.
- **Root cause:** the detected/requested language was not propagated consistently through every
  return path, especially fallback and language-switch paths.
- **Fix:** resolve the requested switch before detection fallbacks and pass one resolved language
  into `_finalize` on every branch.
- **Files:** `backend/app/services/assistant_service.py`
- **Regression test:** language-switch tests in `test_assistant_quality.py`
- **Retest:** live switch returns `language=en`; Hinglish switch returns `language=hinglish`.

### D4. Past appointments were accepted

- **ID:** BUG-04
- **Severity:** S2
- **Symptom:** `POST /appointments` with `2020-01-01T10:00:00` returned **201**.
- **Root cause:** no past-date guard in the appointment create/update schema or route.
- **Fix:** reject a scheduled time earlier than now with a 422 validation error.
- **Files:** `backend/app/api/v1/appointments.py`, `backend/app/schemas/api.py`
- **Regression test:** `test_patient_journey.py` / appointment tests
- **Retest:** live **422**; future appointment still **201**.

### D5. Duplicate active appointments were accepted

- **ID:** BUG-05
- **Severity:** S2
- **Symptom:** submitting the same appointment twice created two active rows.
- **Root cause:** uniqueness was only enforced by client behaviour, not server-side.
- **Fix:** an active appointment with the same title/time/provider returns **409**; cancelled
  appointments do not block a later booking.
- **Files:** `backend/app/api/v1/appointments.py`
- **Regression test:** duplicate-appointment test in `test_patient_journey.py`
- **Retest:** live **409** on duplicate; first create **201**.

### D6. Impossible coordinates were accepted by some endpoints

- **ID:** BUG-06
- **Severity:** S3
- **Symptom:** `lat=999&lon=999` reached the nearby logic on emergency/comparison paths while
  discovery already rejected it.
- **Root cause:** bounds were applied to one query model but not to every request schema using
  latitude/longitude.
- **Fix:** `ge=-90/le=90` and `ge=-180/le=180` on hospital nearby, emergency nearby and
  `CompareRequest`.
- **Files:** `backend/app/api/v1/hospitals.py`, `backend/app/api/v1/emergency.py`,
  `backend/app/schemas/api.py`
- **Regression test:** `test_patient_journey.py`
- **Retest:** all three now return **422**.

### D7. Report deletion raised a SQLAlchemy warning while deleting dependent rows

- **ID:** BUG-07
- **Severity:** S3
- **Symptom:** deleting a report (and deleting an account with reports) logged a
  `SAWarning` about the `report_files` relationship being replaced before the parent delete.
- **Root cause:** related rows were deleted without flushing the unit of work first.
- **Fix:** `db.flush()` after deleting `report_files` and before deleting the report, and before
  writing the account-deletion audit row.
- **Files:** `backend/app/api/v1/reports.py`, `backend/app/api/v1/users.py`
- **Regression test:** report delete/isolation tests in `test_planner_reports.py` (16 passed)
- **Retest:** delete **204**, subsequent read **404**, no SAWarning in the server log.

### D8. `/health` described obsolete local-directory storage

- **ID:** BUG-08
- **Severity:** S4
- **Symptom:** health said `local private directory` even after report bytes moved into PostgreSQL.
- **Fix:** storage check is now `backend: postgres_bytea` with the detail that uploaded bytes live
  in `report_files` and legacy local files are migrated on first read.
- **Files:** `backend/app/api/v1/health.py`
- **Retest:** local health reports `postgres_bytea`; this also makes a stale Render deployment
  obvious from the public health payload.

### D9. No dedicated `/app/appointments` route

- **ID:** BUG-09 (closed as **not a defect**)
- **Severity:** S4 / documentation
- **Symptom:** `GET /app/appointments` → 404.
- **Reason:** appointments are intentionally managed inside `/app/planner`; the API
  `/appointments` works and the planner renders the appointment list. The E2E check encoded an
  assumption that was never a product requirement.
- **Action:** documented here and in the route table; no code change.

### D10. Logout does not revoke an issued access token

- **ID:** LIM-01 (limitation, not fixed in this audit)
- **Severity:** S2 for shared-device use
- **Symptom:** `POST /auth/logout` returns 204, but the same access token still returns 200 on
  `/auth/me` until expiry.
- **Root cause:** stateless JWT access tokens with no server-side denylist; refresh tokens are
  revoked, access tokens are not.
- **Why not fixed here:** revocation needs a token denylist or short-lived access tokens plus a
  refresh flow, which changes the auth architecture and needs an explicit product decision. The
  current expiry is the only protection. This is documented rather than silently accepted.

---

## E. Deployment status

| Surface | State | Evidence |
| --- | --- | --- |
| Vercel frontend | **Live at `4279bc8`** (promoted deployment #9) | Public site and `/api/v1/health` reachable at 13:48–13:51 UTC; site advertises 74 prices / 81 services / 58 sources |
| Render backend | **Stale — redeploy required** | Public health at 14:47:17 UTC still says storage is a local private directory, while the source now reports `postgres_bytea` |
| Fixes from this audit | **Not deployed** | They exist in the working branch and pass locally; no push/deploy was performed as part of this audit |
| Environment variables | Partly visible | Public health at 14:47 UTC: Gemini and Sarvam configured; Maps `local_fallback`; FCM `not_configured`. Render dashboard itself is not available from the sandbox, and no live model/voice call was made. |
| Database migrations | None added | No schema changes were needed for these fixes |

**Do not read the frontend deployment as a backend deployment.** The correctly deployed frontend
will still talk to an older API until Render is redeployed. After redeploy, confirm:

1. `/api/v1/health` → storage `backend: postgres_bytea`.
2. `POST /api/v1/appointments` with a past date → 422.
3. Duplicate active appointment → 409.
4. A long assistant conversation ending in “English mein explain karo.” → English price answer.
5. Upload → restart → download → identical SHA-256.

The network re-check at 14:45 UTC failed inside the sandbox, so this table records the last
successful observation, not a claim that nothing changed afterwards.

---

## F. Verdict on patient usability

### What a patient can do today

1. Register, consent, log in, and keep a private profile.
2. Search 19 Bhopal providers, open one, see 53 services for a provider, and get an honest
   “no verified doctor directory” message where none exists.
3. Estimate MRI Brain Plain at ₹4,098–₹6,000 (Medium confidence, 4 providers) and see the exact
   source URL for every number.
4. Compare two or four providers without invented prices.
5. Ask the assistant in Hinglish/Hindi/English, switch language mid-conversation, and get a
   grounded answer after many intervening turns.
6. Upload a lab PDF or photo, read extracted values with flags, fall back to manual text when OCR
   cannot read it, download the original, and delete it.
7. Build a ₹10,000 plan, set an actual cost, see ₹750 spent / ₹9,250 remaining / 7.5%, and export
   CSV or PDF.
8. Create, cancel and list appointments; impossible dates and duplicates are rejected.
9. Reach 108/112 guidance immediately for emergency wording.
10. Rely on diagnosis/prescription refusal and non-health scope blocking.

### What is still missing or unverified

| Gap | Patient impact |
| --- | --- |
| No dedicated appointments page; appointments inside planner | Discoverability, not functionality |
| Logout leaves the access token valid until expiry | Shared-device risk; needs architecture decision |
| Live Gemini/RAG generation not exercised (production key exists) | Local answers are curated/grounded but less conversational; labelled honestly. Production model quality remains unverified by this audit. |
| Live Sarvam STT/TTS not exercised (production key exists) | The local stack returns an explicit 503; text still works; **no substitute TTS is used**. Production voice quality remains unverified by this audit. |
| No live Google Maps | Distances are haversine from locality centroids, ±1–2 km |
| No browser automation | Visual layout, responsive behaviour, focus states, and hydration errors are not verified |
| Production backend stale | Patients on the public site may still hit the old storage path until Render redeploys |
| 74 verified prices, 300 needed for ML | No ML estimate is shown; the statistical engine is authoritative. CBC and some services remain `insufficient_verified_data` |
| No procedure/surgery package prices, no doctor fees, no ICU/bed availability | Correctly refused or marked unavailable rather than guessed |

### Honesty statement

- Every number and status in sections A–E came from a live request to the local stack or from the
  public production snapshot named above.
- The 156 backend tests are automated tests, not a substitute for the 118 live checks; both are
  reported separately.
- No test called a real emergency number, booked a real appointment, paid money, or touched a
  real patient record. The only patient data used was synthetic and every account was disposable.
- No production database was modified. No production price was changed to make a test pass.
- No Playwright/browser test exists for this audit; the route checks are HTTP-level and the UI
  build/type-check was run separately.
- The fixes are in the branch, not on Render. Claiming “fixed in production” before a successful
  redeploy and a re-run of the five checks in section E would be false.
