# PulseLine — Product Goal & Specification

**One-line goal:** PulseLine is India's evidence-first healthcare cost and navigation companion — helping patients and families understand *what care could cost*, *where to go*, and *what their lab report says* in English, Hindi, or Hinglish, without ever inventing a price, ranking care by cost, or giving medical diagnosis.

---

## 1. The Problem

Healthcare pricing in India is opaque and fragmented. Before visiting a diagnostic centre or hospital, a patient usually has no reliable way to know:
- whether a quoted ₹6,000 scan is typical or double the published price across town,
- which facilities near them actually offer the service and how to reach them,
- what reference values on a blood test or lab report actually mean in plain language,
- or how to share care plans and reports safely with family members.

Most apps either hide behind opaque lead-gen forms or invent "average" price bands with no source.

## 2. Our Core Product Goal

Build a single, calm, trustworthy workspace that answers four patient questions using **verifiable, attributed data**:

1. **Cost intelligence ("What should this cost?")** — Show real provider price lists where available, government schedule rates (CGHS / PM-JAY) as national benchmarks, and clearly labelled modelled estimates across India's 703 cities/districts when no direct quote exists.
2. **Facility discovery & comparison ("Where can I go?")** — Search 30,292+ facilities across 36 states/UTs and compare published provider prices side by side with source links, verification dates, and Google Maps directions.
3. **Calm understanding ("What does this mean?")** — Read uploaded lab PDFs/images with offline PaddleOCR (showing only extracted values beside printed reference ranges), plus a Hindi/English/Hinglish assistant with strict emergency (108/112) and no-diagnosis guards.
4. **Care planning & family sharing ("How do I keep track?")** — Personal plans, budgets, expenses, CSV/PDF exports, personal appointment reminders, and read-only, revocable family sharing with per-data-class permissions.

## 3. The Four Evidence Tiers (Non-Negotiable Rules)

Every figure rendered in the API, web app, and mobile app carries one of four distinct labels and is **never blended** into an unlabelled average:

| Evidence Tier | Meaning | Never confused with |
| --- | --- | --- |
| **Published provider price** | Attributable price from a provider's website, rate list, or verified quotation, with URL, protocol, and date. | Modelled estimate or national benchmark |
| **Government reference rate** | CGHS or PM-JAY schedule rate (3,478 rows). A public benchmark, not a private hospital quote. | A guaranteed bill at a private hospital |
| **Modelled estimate** | Computed band (`schedule × city tier × facility type ± 18%`) for cities without direct provider quotes. | A published or verified price |
| **No price on record / Directory listing** | Shown explicitly when no comparable price or schedule row exists. | Zero cost or a borrowed rate |

## 4. Explicit Non-Goals (Safety & Integrity)

PulseLine does **not**:
- diagnose conditions, interpret symptoms clinically, or prescribe medicines;
- rank hospitals as "best" or use lower price as a quality signal;
- claim live bed, ICU, or ambulance availability;
- fabricate prices, ratings, reviews, doctors, or AI audio when credentials are absent;
- replace emergency services — urgent symptoms bypass AI and direct users to **108 / 112**.

## 5. Current Scope vs. Expansion Path

- **Geography:** National directory (30,292 facilities, 703 cities/districts, 36 states/UTs) and national CGHS/PM-JAY benchmarks (3,478 rows). Verified provider price lists currently cover **Bhopal** and **Nagpur** (20 providers, 87 catalogue services, 83 attributed records) and expand city-by-city as attributable sources are reviewed and promoted.
- **ML Governance:** The XGBoost/scikit-learn cost engine remains gated (`insufficient_data`) until **≥ 300 verified records across ≥ 25 procedures** are collected. Statistical median-of-published-prices and labelled government benchmarks remain authoritative until then.
- **External Integrations (Honest Degradation):** Gemini (LLM & embeddings), Sarvam (Hindi/English STT & TTS), Google Maps, S3, and FCM push degrade transparently to deterministic record-grounded answers, offline PaddleOCR, public Maps deep links, database byte storage, and in-app reminders whenever keys are not configured.

## 6. Success Criteria

- Zero unattributed prices across API, web, and mobile.
- Zero broken routes, dead links, or silent error swallowing.
- Consistent **Clinical Intelligence** UI across every page (landing, auth, estimator, dashboard, assistant, directory, reports, planner, family, admin).
- WCAG 2.2 AA accessibility basics: visible labels, keyboard focus rings, ≥ 44px touch targets on primary mobile controls, honest live regions (`role="status"` / `role="alert"`).
- All backend tests, web lint, typecheck, production build, and live browser QA pass cleanly in CI on every push and pull request.
