# UI rebuild audit — PulseLine 2.0 ("Clinical Intelligence")

Audited on branch `arena/4310ae66-pulseline` from `a590af8`. Scope was **presentation only**: no backend
route, schema, migration, pricing algorithm, retrieval path, auth contract or safety guard was changed.
Every URL that existed in 1.x still resolves.

## 1. Route inventory (verified in source)

| Route | File | Lines (before) | Purpose | API bindings |
| --- | --- | --- | --- | --- |
| `/` | `web/app/page.tsx` | 286 | Marketing + data-quality proof | `GET /costs/data-quality` (server side) |
| `/login` | `web/app/login/page.tsx` | — | Glass sign-in | `POST /auth/login` |
| `/register` | `web/app/register/page.tsx` | — | Glass registration | `POST /auth/register` |
| `/app` | `web/app/app/page.tsx` | 322 | Dashboard | `GET /plans`, `GET /appointments` |
| `/app/assistant` | `web/app/app/assistant/page.tsx` | 1329 | Conversational surface | `POST /assistant/chat`, SSE stream, `/assistant/conversations`, `/assistant/status`, voice endpoints |
| `/app/compare` | `web/app/app/compare/page.tsx` | 271 | Provider comparison | `GET /costs/catalog`, `GET /costs/providers`, `POST /comparison/hospitals` |
| `/app/directory` | `web/app/app/directory/page.tsx` | 341 | National directory | `GET /hospitals/search`, `…/cities`, `…/states` |
| `/app/emergency` | `web/app/app/emergency/page.tsx` | 133 | Emergency numbers + nearby | `GET /emergency/guidance`, `GET /emergency/nearby` |
| `/app/estimator` | `web/app/app/estimator/page.tsx` | 1014 | Cost estimator (Bhopal / city / state) | `GET /costs/catalog`, `POST /costs/estimate`, `GET /costs/modelled`, `GET /hospitals/search/cities` |
| `/app/finder` | `web/app/app/finder/page.tsx` | 223 | Nearby facilities | `GET /hospitals/nearby`, `GET /costs/catalog` |
| `/app/planner` | `web/app/app/planner/page.tsx` | 387 | Plans, expenses, reminders | `/plans`, `/plans/{id}/items`, `/expenses`, `/appointments`, `…/export.csv`, `…/export.pdf` |
| `/app/profile` | `web/app/app/profile/page.tsx` | 226 | Health profile, consent, deletion | `/users/me`, `/users/me/health-profile`, `/users/me/consents` |
| `/app/provider-prices` | `web/app/app/provider-prices/page.tsx` | 158 | Provider price records | `GET /costs/provider-records` |
| `/app/rates` | `web/app/app/rates/page.tsx` | 206 | CGHS / PM-JAY reference rates | `GET /costs/reference-rates` |
| `/app/reports` | `web/app/app/reports/page.tsx` | 415 | Upload, OCR, values, summary | `/reports`, `/reports/{id}`, `…/extract-text`, `…/summarize`, `…/download-token` |
| `/admin` | `web/app/admin/page.tsx` | 663 | 8-tab governance console | `/admin/analytics`, `/admin/pricing`, `/admin/pricing/queue`, `/admin/sources`, `/admin/providers`, `/admin/models`, `/admin/ai-monitor`, `/admin/feedback`, `/admin/audit-logs`, `GET /health` |
| **`/app/specialities`** | `web/app/app/specialities/page.tsx` | new | Speciality + department discovery over the catalogue | `GET /costs/catalog` |

Shared components before the rebuild: `Shell.tsx` (407), `ui.tsx` (331), `chat/Composer.tsx`,
`chat/Markdown.tsx`, `voice/{VoiceMode,LiveVoiceMode,VoiceExperience}.tsx`, `GlassAuth.tsx` +
CSS module. Mobile: `App.tsx`, `src/api.ts`, `src/theme.ts`, `src/components.tsx`, six screens.

## 2. Problems found (presentation-level)

1. **Two competing identities.** Indigo/violet gradients (hero, buttons, assistant bubbles, avatar,
   scrollbar-free dark rail) against clinical subject matter; `.aurora-mesh` used as a full-page
   background on the assistant rail and the marketing "rules" band.
2. **Navigation grouped by data type, not by task.** Groups were "Plan your care / Explore the data /
   Understand / Help & account", which put the estimator next to the finder and the reference rates
   next to the price records. Users had to know the data model to find a screen.
3. **No honest empty states on the dashboard.** Plan and appointment cards rendered nothing when the
   API returned empty arrays, and API failures were silently swallowed into empty arrays.
4. **Fabricated fallback numbers.** `rates` showed `3,478` and `provider-prices` showed `74` when the
   request had not returned — a hardcoded dataset size presented as live data.
5. **A broken class name** (`className="13px font-medium"`) on the report values heading.
6. **Directory ignored inbound links.** `/app/directory?q=…` (and the shell search) did not prefill the
   query; only `?state=` was read.
7. **Assistant had no mobile route home** in its bare (full-height) surface; only the drawer offered
   "Back to app".
8. **Reminders read like bookings.** The planner described appointments without saying PulseLine does
   not book with providers.
9. **Fonts were never loaded.** `--font-sans`/`--font-display` referenced Inter/Noto Devanagari but no
   font was shipped, so the system fell back to platform UI fonts.
10. **Cards were inconsistent**: five different shadow/radius recipes, random per-card gradient colours,
    `font-bold` at display sizes, `tracking-[-0.05em]` on numerals.

## 3. What the rebuild changed

- **Tokens** (`web/tailwind.config.ts`, `web/app/globals.css`): teal primary `#087F8C`, deep teal
  `#07545B`, mint `#E5F5F1`, canvas `#F6F9F8`, surface white, ink `#172B32`, muted `#62757B`, line
  `#E2EBE9`, success/warning/error/info. Legacy semantic class names were kept and re-valued so no
  screen silently lost styling.
- **Typography**: self-hosted Inter Variable + Noto Sans Devanagari (fontsource) — no Google Fonts
  request at build or runtime.
- **Shell**: task-based IA (Home / Find care / Cost intelligence / My health / Support + Admin), light
  surface rail, breadcrumbs, global search, profile menu with language switcher and sign-out, mobile
  drawer + 5-slot bottom bar, skip link, always-visible 108 pill.
- **Dashboard**: real `/plans` + `/appointments` data with explicit empty states, budget progress from
  `plan.totals`, provenance explainer, emergency card, honest API-failure notice.
- **Estimator**: scope switch in the header, 7-step evidence trail (`Service → Protocol → Location →
  Evidence → Range → Providers → Directions`), a dedicated "Modelled estimates, clearly separated"
  block, anchors (`#service`, `#location`, `#modelled`, `#result`), `?q=` prefill.
- **Find care**: shared mode switcher across nearby / directory / specialities / compare; directory
  accepts `?q=`, `?city=`, `?state=`; city chips capped at 12 with an explicit count; new Specialities
  surface built only from `catalog.specialities` and catalogue departments.
- **Cost intelligence**: rates and provider prices keep their separate screens, each labelled with its
  own evidence type; hardcoded totals removed; tabs and filters restyled.
- **Assistant**: light history rail, teal thread, mobile home affordance, unchanged streaming, history,
  sources, regenerate, delete, voice and safety behaviour.
- **Reports / planner / emergency / profile / admin**: same tokens, page headers with breadcrumbs,
  honest reminder copy, `#privacy` anchor, tab semantics for admin.
- **Mobile**: `src/theme.ts` re-valued to the same tokens (SecureStore, API config and screens intact).

## 4. Visual comparison

Captured with headless Chromium against a local build of `main @ a590af8` (port 3001) and this branch
(port 3000), both talking to the same seeded API (`19 providers · 74 price records · 81 services`),
signed in as the demo patient (or the admin account for `/admin`). Full-page, 1440 px desktop and
390 px mobile.

### Dashboard (`/app`)
![Dashboard before and after](ui-2.0/01-home-before-after.jpg)

### Cost estimator (`/app/estimator`)
![Estimator before and after](ui-2.0/02-estimator-before-after.jpg)

### Assistant (`/app/assistant`)
![Assistant before and after](ui-2.0/03-assistant-before-after.jpg)

### National directory (`/app/directory`)
![Directory before and after](ui-2.0/04-directory-before-after.jpg)

### Admin console (`/admin`)
![Admin before and after](ui-2.0/05-admin-before-after.jpg)

### Marketing (`/`)
![Landing before and after](ui-2.0/06-landing-before-after.jpg)

### Mobile dashboard (390 px)
![Mobile dashboard before and after](ui-2.0/07-mobile-home-before-after.jpg)

## 5. Assistant, sources and voice — second pass

The assistant answers were already price-first, but three things were still wrong for a chat people
actually use: only the first five priced providers reached "verified sources", the cheapest option was
only named when the question said "compare", and both chat cards and voice mode were plain white cards
inside a dark full-screen voice page. This pass fixes the data selection and rebuilds the surfaces in
glass.

**Backend (one service file, no route/schema/data change).** `assistant_cost_service` now:

- returns every attributable price for the protocol (limit raised from 5 to 20) — Bhopal holds four
  published MRI prices today, and all four now reach the sources list, each titled with its amount
  (`Choice Pathlab — ₹4,098`);
- appends the rest of the city's directory providers as cards labelled **price not published**, so a
  Bhopal answer shows all 16 listed providers, not only the priced ones;
- always states the lowest option (`Sabse sasta published price: ₹4,098 — Choice Pathlab`, and
  `Lowest modelled estimate` for other cities), independent of how the question is phrased;
- drops raw Google Maps URLs from the prose (both voice and text read badly) — the map link stays on
  the card and in its source record;
- refuses to inherit the Bhopal default for a named city it cannot resolve (`"Indore me"` is answered
  as Indore with what is missing, never with Bhopal prices).

**Frontend.** A shared `glass-panel` / `glass-tile` / `glass-bar` language on the clinical wash:
thread composer, facility cards, sources panel, header, and both voice overlays (live browser-caption
mode and the Sarvam hands-free fallback). Facility cards are a two-column glass grid; the cheapest
option carries a teal ring and a **LOWEST** chip; directions stay a one-tap button; the sources panel is
collapsed by default and shows each price with its verification status.

### Assistant thread and facility cards
![Chat before and after](ui-2.0/08-chat-before-after.jpg)

### Voice mode
![Voice mode before and after](ui-2.0/09-voice-before-after.jpg)

### Mobile chat (390 px)
![Mobile chat before and after](ui-2.0/10-chat-mobile-before-after.jpg)

## 6. Mobile estimator (`/estimator`)

A standalone, mobile-first single-page estimator at `/estimator` (the seven-step in-app flow at
`/app/estimator` is untouched and remains the app's estimator — the quick page is an additional surface,
not a replacement). 416px max width, flat liquid glass: one `backdrop-filter` layer on the
two top-level cards only, a single 1px white border plus inset rim light, 20/18/12px radii, teal reserved
for the Calculate button. Controls are 48px with visible focus rings, and the page ships solid-surface
fallbacks for `prefers-reduced-transparency` / `prefers-contrast` and stops the orbs and shimmer under
`prefers-reduced-motion`.

Data is live, never placeholder: `POST /api/v1/costs/estimate` supplies the published range and its
provider source links; when a place has no attributable price the page asks the labelled
`/costs/modelled` endpoint and says "modelled estimate — not a provider quote", and if that has no
benchmark either it shows the API's own message plus any individual real records instead of inventing a
range.

![Mobile estimator — idle and live result at 390px](ui-2.0/11-mobile-estimator.jpg)

Re-verified on commit `9f68f82` (the commit production is built from) after a clean install: `/estimator`,
`/app/estimator` and `/app/assistant` all return 200, the estimator still resolves `MRI Brain Plain`
Bhopal to ₹4,098 / ₹6,000 / ₹6,000 from 4 real provider records, and the assistant still answers with the
lowest published price plus 16 facility cards — zero console errors at 390px.

![Verification on 9f68f82 at 390px](ui-2.0/12-verify-9f68f82.jpg)

The quick page sits outside the app shell, so its header carries a single "← Dashboard" link back to `/app`.
It is deliberately not wired into navigation: the app keeps sending people to `/app/estimator`, which owns the
pricing engine, provider prices, facility directions and the full facility list.

### The same material on the real estimator (`/app/estimator`)

The in-app flow now wears the same flat liquid-glass skin without a single change to its engine, state or
requests — screening scope (Bhopal / city / state), the CGHS/PM-JAY modelled band, provider price rows,
comparability warnings, facility tables, `directions_url` links and cost breakdown all behave exactly as
before. Concretely:

- a soft mint→aqua stage (`linear-gradient(158deg, #F3FBFA → #C3E6E6)`) with two slow, blurred, transform-only
  orbs sits behind the content and is clipped horizontally, so 360–390px never scrolls sideways;
- the four top-level cards get the one permitted `backdrop-filter: blur(20px) saturate(1.45)`, a single 1px
  white border, an inset rim light and 20px radius; secondary panels are flat frosted `rgba(255,255,255,0.8)`
  at 18px — no glass-on-glass;
- the seven-step rail becomes a flat frosted strip, and the category / body-part / protocol chip rows become
  one swipeable rail at phone width and go back to wrapping at `sm`, which takes the 390px page from 4,893px
  to 4,439px without hiding a single control;
- solid `#FFFFFF` surfaces plus no orbs under `prefers-reduced-transparency: reduce` / `prefers-contrast: more`,
  and the orbs stop under `prefers-reduced-motion: reduce`.

![Flat liquid glass on the in-app estimator at 390px](ui-2.0/13-app-estimator-glass.jpg)

## 7. Live voice call (assistant)

Voice is now launched from the composer: a dedicated **Live** button (flat teal, 12px radius, waveform icon) sits
next to Send and opens a full-screen call, while the small mic button stays what it was — optional dictation that
drops text into the composer. The call itself is the Gemini-Live shape: one tap, then a continuous hands-free loop.

| Stage | What happens |
| --- | --- |
| Open | The tap handler calls `primeVoiceAudio()` before the overlay mounts, unlocking the shared `<audio>` element inside the gesture so iOS/Android never block the first answer. The session auto-starts. |
| Listening | Browser `SpeechRecognition` runs continuously with interim results; partial captions stream into the strip. A decorative `getUserMedia` analyser maps live mic RMS to `--voice-level`; if the browser refuses that second stream the call carries on. |
| Thinking | As soon as the recogniser finalises an utterance it is sent to `POST /api/v1/assistant/chat` with `voice_mode: true`, the current `conversation_id` and `language`. |
| Speaking | `POST /api/v1/voice/synthesize` audio plays through the unlocked element **and** the answer appears in the caption strip, so the call still works with sound off. |
| Barge-in | Recognition keeps running during playback. Two or more words that are not an echo of the answer stop playback instantly and return to listening; tapping the orb does the same. |
| Controls | Mute (flat neutral glass, subtle rose when muted), a keyboard toggle for typing a turn, End call (flat crimson). The header carries the live `MM:SS` timer, a transcript sheet and a settings sheet that states the engine honestly. |

Design — **flat liquid glass, light clinical**, replacing the previous dark overlay:

- backdrop `radial-gradient(120% 75% at 50% -8%, #F0FAF9 → #DCF1F0 → #C2E5E6)` with two static light pools;
- central orb `158px`, single `1px solid rgba(255,255,255,0.75)` border, `backdrop-filter: blur(22px) saturate(1.5)`,
  rim light `inset 1px 1px 0 rgba(255,255,255,0.88), inset -1px -1px 0 rgba(8,127,140,0.14), 0 20px 44px -20px rgba(6,78,86,0.28)`
  — one glass layer, no second border;
- painted 5-bar equalizer inside the orb with a distinct tempo per state (listening / thinking / speaking / muted /
  idle) and an expanding 1px ripple ring while the call is active;
- caption strip: frosted `rgba(255,255,255,0.56)`, 16px radius, one crisp edge, role label (`You` / `PulseLine AI`);
- dock buttons 54px minimum, 14px radius, flat (no gloss): Mute `rgba(255,255,255,0.66)` → `#B42332` tint when muted,
  End call `rgba(180,35,50,0.92)`;
- `prefers-reduced-transparency` / `prefers-contrast` swap every surface to solid white, no blur; `prefers-reduced-motion`
  stops the equalizer, ripple and dot animations;
- phase text is `aria-live="polite"`, focus rings are teal, and the existing safety line (`Not diagnosis · Emergency
  108 / 112`) stays on the chat behind the call.

The server VAD loop (`VoiceMode.tsx`, `/voice/transcribe`) keeps its own screen but wears the same skin and the same
shared audio element, so the two transports can never play over each other.

![PulseLine Live call at 390px](ui-2.0/15-live-voice-glass.jpg)

![Same call on desktop](ui-2.0/16-live-voice-desktop.jpg)

Honest limits: with no `SARVAM_API_KEY` the settings sheet says "Sarvam speech not configured — captions and text
only", answers are shown and not faked as audio, and the server-voice screen keeps its Start button disabled rather
than silently failing.

## 8. Deliberately unchanged

- Login and registration keep the glass treatment the user approved; only the accent ramp moved from
  violet/indigo to teal/mint.
- All API calls, payload shapes, auth flows, SSE handling and safety guards.
- Pricing engines, RAG retrieval, matching rules, and database contents.
- The one backend change is the assistant cost answer described in section 5; no route, schema,
  migration, seed or pricing rule was touched.

## 9. Verification

| Check | Result |
| --- | --- |
| `tsc --noEmit` | clean |
| `next build` | 19 routes compiled |
| `pytest -q` (backend) | 233 passed, 2 skipped (3 new tests for sources, lowest price, unknown city) |
| Route smoke test (`next start`) | `/`, `/login`, `/register`, `/app`, all 12 app routes, `/admin` → 200 |
| App entry points | drawer, bottom bar, landing CTAs and dashboard action still open `/app/estimator` (unchanged); `/estimator` keeps its own "← Dashboard" link |
| Live call (390×844 and 1280×900) | composer Live button opens the overlay and auto-starts; timer runs `MM:SS`; typed turn returns the real ₹4,098 answer into the caption strip and the chat; mute → subtle rose + grey orb; orb tap interrupts playback; End call removes the overlay and clears the audio source; zero console errors, no page overflow, controls ≥ 46px (dock 54px) |
| Reduced motion / transparency | equalizer, ripple and dot animations stop; surfaces become solid white with no backdrop-filter |
| Estimator skin | Bhopal scope → ₹4,098 / ₹6,000 / ₹6,000, 4 provider rows, directions intact; city scope (`Indore`) still renders the modelled estimate; no horizontal overflow at 390px; zero console errors |
| API bindings | health, catalog, reference-rates, provider-records, hospitals/nearby, hospitals/search(+cities/states), emergency/guidance, costs/modelled → 200 |
| Banned patterns | no `indigo|violet|fuchsia` classes in app/components; no full-page navy; no gradient text |
