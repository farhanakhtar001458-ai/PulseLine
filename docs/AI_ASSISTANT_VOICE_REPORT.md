# PulseLine AI assistant and continuous voice — implementation report

Date: 2026-12-20 · Branch: `arena/35786bdb-pulseline` · Base: `1762862`

## Short answer (Hinglish)

Chat ka repeated fallback ek single hard-coded line se aa raha tha, aur usse pehle scope gate
common health questions ko hi block kar deta tha. Ab jawab teen categories me differentiate hote
hain: verified local record, general health education (saaf label ke saath), aur specific
missing-data/provider error.

Voice mode ke do paths hain. Jahan browser `SpeechRecognition` deta hai (Chrome/Android aur recent
Safari), wahan **Live** mode partial transcript stream karta hai aur user ke pause par seedha
`/assistant/chat` ko text bhejta hai — audio upload ka wait nahi. Baaki browsers me Sarvam
hands-free turn loop chalta hai: mic start, silence par turn end, Sarvam STT, `/assistant/chat`,
Sarvam TTS, playback ke baad listening auto-resume. Live mode browser ke speech service se
transcribe karta hai, isliye wahan audio PulseLine ko nahi bheja jaata; answer phir bhi PulseLine
records se aata hai.

## 0. UI rebuild and voice changes (2026-12-20, Aurora branch)

- New **Aurora** theme: cool porcelain canvas, indigo/violet action colour, midnight navigation rail,
sans display type and 44–48 px primary controls. The old cream/teal/serif identity is retired.
- Chat surface rebuilt with a dark history rail, a grounded-record badge, visible engine provenance
(`pricing_engine`, `grounded_kb_fallback`) and a larger composer.
- Estimator no longer auto-runs an MRI estimate on load and no longer shows a one-option city
`<select>`; Bhopal is displayed as the locked launch city with an all-India directory link. Results
render below the form and include provider/official/directory/updated counts.
- Dashboard’s automatic “Live cost check” block was removed; the estimator is the single place that
calculates a range, so full provider data is not split between two surfaces.
- Voice: live browser captions when supported; Sarvam hands-free fallback. Audio is unlocked inside
  the Start tap for iOS autoplay, and “Type instead” returns to the text composer.

## 1. Root cause of the repetitive Hindi fallback

The exact line came from the last-resort strings in
`backend/app/services/assistant_service.py` (`_grounded_fallback` / `_missing_local_answer`).
It was reachable for three separate reasons:

1. **The scope gate was too narrow.** The pipeline only treated a message as health-related when
   it matched a service catalogue key, an emergency term, a diagnosis/prescription term or a price
   term. Common symptom questions in Hindi/Hinglish often matched none of those, so the request
   never reached the model.
2. **The model prompt was over-restricted.** `_build_prompt` told Gemini to answer *only* from the
   supplied context. When no curated document matched, the model returned a refusal — and that
   refusal was replaced by the same fixed line. The model was also never given conversation
   history, so "Bhopal mein?" or "sabse sasta kaun hai?" could not inherit the previous topic.
3. **One model path could fail before answering.** The direct REST fallback sent
   `HARM_CATEGORY_MEDICAL`, which is not a valid Gemini safety category, so that path could receive
   HTTP 400 and drop straight to the fixed fallback.

This was a combination bug, not one string. Deleting the fallback alone would have made the app
worse (500s or invented answers).

## 2. What the assistant does now

Order of resolution:

1. Emergency triage (deterministic, before any model call) → 108/112.
2. Diagnosis/prescription refusal, with specialty navigation when possible.
3. Verified pricing intent → pricing engine + curated provider records; follow-up questions reuse
   the service from recent user turns.
4. Retrieval over the curated knowledge documents (Neon/pgvector in production) + recent
   conversation history → Gemini.
5. General medical education is allowed and labelled; verified-local facts are never invented.

Failures now have distinct, human-readable outcomes and machine flags:

| Situation | Flag / engine | User-visible behaviour |
| --- | --- | --- |
| Verified price found | `pricing_from_verified_records` / `pricing_engine` | Range + provider, with "confirm final amount" |
| Price follow-up | `conversation_followup` | Reuses the previous service; cheapest provider for "sasta" |
| Local records missing, general guidance useful | `general_medical_education`, `no_verified_local_records` | General explanation, uncertainty stated, no fake local detail |
| No relevant document and no reliable general answer | `explicit_missing_local_data` | Names what is missing instead of the old sentence |
| Gemini unavailable | `llm_unavailable_fallback` / `provider_error` | Says Gemini could not respond, asks to retry |
| Gemini empty | `llm_empty_response` | Says the model returned an empty answer |
| Retrieval/pgvector failure | `retrieval_unavailable` | Continues with general education; no 500 |
| Pricing table failure | `pricing_lookup_failed` | No invented estimate; no 500 |
| Out of scope | `out_of_scope` / `scope_guard` | Explains PulseLine's health-only scope |

Safety is preserved: emergencies still escalate first, diagnosis/prescription requests are still
refused, and prices still come only from the pricing engine. `voice_mode: true` only changes answer
length (2–4 sentences, about 60 words, no markdown, smaller token budget).

## 3. Root cause of the voice problem

The old web and mobile voice flow was **one-shot**: tap record → upload → transcript → chat → maybe
speak. There was no state machine, no silence detection, no automatic re-listen, no barge-in, no
echo suppression and no guard against overlapping STT/TTS. Each turn needed another mic tap. The
Sarvam REST APIs themselves are synchronous (Saaras: 30 s per request; Bulbul returns a complete
WAV), so native token-level real-time streaming is not available through these endpoints.

## 4. Continuous Voice Mode (web)

New file: `web/components/voice/VoiceMode.tsx`, opened from the assistant header.

- Full-screen dark, premium layout with a large animated orb; states: idle, requesting permission,
  listening, recording, processing, thinking, speaking, paused, muted, error.
- One Start tap opens the microphone. RMS voice-activity detection starts the turn (threshold
  0.035) and ends it after 1.25 s of silence; 28 s hard cap (Sarvam's REST limit is 30 s).
- Flow: MediaRecorder clip → `POST /voice/transcribe` → `POST /assistant/chat`
  (`voice_mode: true`) → `POST /voice/synthesize` → data-URL WAV playback → automatically back to
  listening.
- Barge-in: while the AI is speaking, sustained user voice (0.11 RMS for 320 ms) stops playback,
  aborts the TTS request, and starts a new turn. The microphone is never recorded while TTS audio
  is playing, and a short guard prevents the speaker output from being re-captured.
- Mute stops the current recorder and discards the clip; unmute returns to listening. Clips shorter
  than 450 ms or 1,200 bytes are discarded so accidental noise is not uploaded twice.
- Online/offline status, API error messages, retry, and a "Play answer" button if Chrome blocks
  autoplay. End conversation stops tracks, the audio element, the AudioContext and any fetch.
- Transcript panel shows both sides; the same chat is updated through `addVoiceExchange()`.

**This is continuous turn-based voice, not native streaming.** The UI copy says "turn-based" and
does not claim real-time streaming.

No browser speech synthesis or alternative provider is used. The old one-shot "speak" button on the
assistant page now also uses Sarvam only, and reports its error instead of substituting
`speechSynthesis`.

## 5. Files changed

| File | Change |
| --- | --- |
| `backend/app/services/assistant_service.py` | Scope detection, history-aware retrieval/prompt, price follow-ups, differentiated fallbacks, savepoints around retrieval/pricing, voice shortening |
| `backend/app/services/gemini_service.py` | New system prompt, valid Gemini safety categories, malformed-response handling |
| `backend/app/api/v1/assistant.py` | Passes `voice_mode` to both chat routes; updated status guardrails |
| `backend/app/schemas/api.py` | Additive `voice_mode: bool = False` |
| `backend/app/tests/test_assistant_quality.py` | **New** 14 quality tests (language, memory, failures, five turns) |
| `web/components/voice/VoiceMode.tsx` | **New** full-screen continuous turn-based voice client |
| `web/app/app/assistant/page.tsx` | Voice launcher, transcript integration, Sarvam-only playback |
| `web/app/globals.css` | Orb, ripple and reduced-motion styles |
| `web/lib/chat.ts` | `plainText()` for speakable text |
| `backend/app/services/sarvam_service.py`, `backend/app/api/v1/voice.py` | Removed stale browser-fallback wording |
| `docs/API.md`, `docs/TEST_RESULTS.md`, `docs/ARCHITECTURE.md`, `docs/LIMITATIONS.md`, `docs/TECH_STACK.md` | Updated contracts and honest limitations |

No database schema or migration change. No new npm/pip package was added. Mobile
`AssistantScreen.tsx` still has the old one-shot recorder; the continuous UI is web-only in this
change.

## 6. Test evidence

Run in this workspace; commands below are the real ones.

| Check | Result |
| --- | --- |
| Full backend suite (`cd backend && ../.venv/bin/python -m pytest -q`) | **141 passed, 0 failed, 0 skipped**, 6 deprecation warnings |
| Assistant + quality (`test_assistant.py test_assistant_quality.py`) | **29 passed** |
| New quality tests | **14 passed** |
| `npx tsc --noEmit` (web) | exit 0 |
| `npm run build` (web) | exit 0, 16 routes, `/app/assistant` 114 kB page / 210 kB first load |
| OCR tests | run with `opencv-python-headless`; no skips |

The five-turn test (`test_five_turn_mixed_health_conversation_keeps_context`) uses the real FastAPI
app, SQLite test database, pricing engine and retrieval, with **mocked Gemini**. Sequence:

1. "MRI brain plain ka price kya hai?" → verified pricing engine.
2. "Bhopal mein sabse sasta kaun hai?" → same conversation, `conversation_followup`, cheapest
   verified provider.
3. "MRI se pehle kya prepare karna chahiye?" → Gemini prompt contains history.
4. "Aur agar main claustrophobic hoon?" → still in scope (history hint).
5. "Kya mujhe MRI ke baad kuch problem ho sakti hai?" → still in scope.

Assertions: one conversation id, five replies, no old generic fallback, later prompts contain
earlier user text.

Other new coverage: Hindi/English/Hinglish prompts and detected language, voice-mode instruction
and token budget, price follow-ups, provider failure vs empty response, generic-refusal retry,
diagnosis still refused with Gemini configured, retrieval failure, pricing-table failure.

### What was not tested live

| Item | Status |
| --- | --- |
| Real Gemini call (D1–D8 with live model) | **NOT TESTED** — no `GEMINI_API_KEY` in this sandbox; tests are mocked |
| Real Sarvam STT/TTS call | **NOT TESTED** in this sandbox — no `SARVAM_API_KEY`; endpoint contract tests only |
| Continuous voice ≥5 turns (D9) | **NOT TESTED live** — no browser automation/device; state loop is implemented, not E2E-verified |
| Auto mic resume (D10) | **NOT TESTED live** |
| Interruption during TTS (D11) | **NOT TESTED live** |
| Mute/unmute (D12) | **NOT TESTED live** |
| Android browser playback (D13) | **NOT TESTED live** — implementation uses HTMLAudioElement with a gesture-unlocked first turn and a fallback tap button |
| Session termination (D14) | **NOT TESTED live** |
| Network disconnect/reconnect (D15) | **NOT TESTED live** — online/offline handlers exist |

These are marked separately from the passing automated tests; no claim of real-device verification.

## 7. Deployment status

- **Vercel:** PR #6 was merged as `9481815`. The production deployment
  `dpl_DBearP7siG1rV85jso1pPPjfR6eo` is **READY/PROMOTED** at
  `https://pulseline-seven.vercel.app` (built from `9481815`; the public `/login` page returns
  HTTP 200). A preview build of the feature commit `fe78d95` also succeeded
  (`dpl_8hGGyBEXdRt1Czcejp6mr3BZ4Bhx`).
- **Render backend:** still on the old commit. This sandbox has no Render access, so the user must
  run a Manual Deploy. Until then, production's new assistant/voice-mode behaviour is not live even
  though the web build is. This is the one deployment step the agent could not perform.
- No database migration is required for this change.

## 8. Remaining limitations

- Voice is continuous **turn-based**, limited by Sarvam's synchronous REST endpoints; no native
  streaming, no partial transcripts, no sub-second barge-in guarantee.
- VAD uses fixed RMS thresholds (plus clip-size guards). Very noisy environments can still produce
  false starts; those clips are discarded rather than uploaded.
- Mobile native app still uses the one-shot recorder; continuous voice is web-only.
- Real provider behaviour (Gemini safety blocks, Sarvam speaker/language rejection) can only be
  confirmed with live keys and a deployed backend.
- The `/assistant/chat/stream` endpoint still computes the full answer and replays it in chunks; it
  is not token-level streaming (unchanged).
