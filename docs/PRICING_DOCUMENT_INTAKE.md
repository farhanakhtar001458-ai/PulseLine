# Pricing documents — intake, triage and training outcome (2026-12-21)

Three PDFs were supplied with the request "train the model on this verified hospital data". This
document records what each file actually contains, what the intake pipeline did with it, what the
training run showed, and what is still needed before an INR model can be served.

**Bottom line: 4 rows out of ~2,000 candidate price figures are attributable to a named facility
with a per-item amount. The dataset is therefore still below the 300-record / 25-procedure gate, so
no model is served. No row was written to `pricing_records`.**

---

## 1. What the documents say about themselves

Read directly from the PDF text layer (not from the file names).

### 1.1 `MP_Ayushman_Zilawar_v2.pdf` — **prices are fictional**

> कुल 1105 प्रविष्टियाँ, 51 ज़िले। **इलाज और कीमत अभी असली नहीं हैं।**
> … (last page) डिस्क्लेमर: **इलाज और कीमत काल्पनिक हैं। इन पर भरोसा न करें।**

1,105 hospital entries, 2,210 `₹` tokens, 51 district groups — and a header plus footer saying the
treatment and price columns are **not real / fictional**. Importing these would create prices no
hospital ever published. Intake verdict: **rejected in full** (`source_declares_prices_fictional`).

### 1.2 `Recognized_Hospitals_with_Diseases_and_Expenses.pdf` — **money column is compiler-derived**

> Note: The source PDF (Directorate of Medical Education, A.P.) **does not contain disease or
> expense data**. The disease and expense columns here are indicative private-hospital price ranges
> (INR) taken from public web sources (Yashoda Hospitals price list, ImpactGuru, AB PM-JAY HBP 2.0,
> AP High Court order) and attached according to each hospital's recognized specializations.
> **They are not the actual charges of that hospital.**

892 facilities, each with an expense span such as `11,000-15 L` assembled from specialisation
ranges. Attributing that span to the named hospital would be inventing a hospital price. Intake
verdict: **rejected for provider attribution** (`price_derived_by_compiler_not_the_hospital`).

### 1.3 `Maharashtra_Government_Hospitals_Treatment_Price_Guide_2026.pdf` — **14 per-item figures**

A 6-page compiled guide dated 21 Dec 2026 that quotes specific figures and cites its sources,
including the hospital's own page:

> GMC Nagpur — Patient charges: gmcnagpur.org/page/hospital/patient-charges

Per-item figures present: OPD registration ₹20, general bed ₹30, ICU ₹400, RBS ₹40, serum creatinine
₹40, LFT ₹200, lipid profile ₹250, CT head plain ₹350, CT abdomen plain ₹450, CT cardiac ₹1,100,
statewide PPP whole-body PET-CT ₹10,250, CT contrast agent ₹420/₹830, MRI gadolinium ₹950.

This is the only document with rows that name a facility **and** a per-item amount. It is still a
*compilation*: PulseLine has not fetched `gmcnagpur.org` itself (this environment's network egress
does not reach it), so every row is staged as `unverified_third_party`, never
`verified_official_web`.

## 2. What the intake pipeline produced

```
cd backend && ../.venv/bin/python -m app.scripts.ingest_pricing_documents \
  --pdf <mp.pdf> --pdf <ap.pdf> --pdf <mh.pdf> \
  --out ../data/processed/pricing_documents_2026-12-21.json
```

| Outcome | Rows | Detail |
|---|---:|---|
| candidate figures seen | 14 | from the Maharashtra guide only |
| **staged** | **4** | `lft` ₹200, `lipid_profile` ₹250, `ct_brain_plain` ₹350, `ct_abdomen` ₹450 — all GMC Nagpur, all `unverified_third_party` |
| quarantined — fictional source | 1 doc (1,105 entries) | MP list |
| quarantined — derived from specialisation | 1 doc (892 hospitals) | AP list |
| quarantined — service not in catalogue | 5 | OPD registration, general bed, ICU, RBS, serum creatinine |
| quarantined — ambiguous protocol | 1 | "CT cardiac" may be calcium score or coronary CTA; protocols are never merged |
| quarantined — consumable, not a patient service | 2 | CT contrast agent, MRI gadolinium |
| database writes | **0** | staging JSON only |

Staging file: `data/processed/pricing_documents_2026-12-21.json` (every row carries its evidence
line, tier, source URL and reason).

## 3. Why the 4 staged rows were not promoted into live pricing

`pricing_service.estimate()` loads every record for a service and does **not** filter by city
(`load_records` → `build_provider_prices`), only warning when `city != "Bhopal"`. Adding a ₹350
Nagpur CT record would therefore drop the Bhopal CT range minimum from ₹1,704 to ₹350 — a
government-schedule figure silently entering a private-city range. Promotion needs city-scoped
pricing first, and that is a change to the core pricing engine, so it is not smuggled in here.

## 4. Training run that was actually executed

```
cd backend && ../.venv/bin/python -m app.scripts.train_with_documents \
  --staging ../data/processed/pricing_documents_2026-12-21.json
```

Training-only: the 4 document rows are overlaid in memory, nothing is written to the database, and
no bundle is persisted or served.

| Input | Rows |
|---|---:|
| existing attributable records | 74 |
| staged document rows | 4 |
| **total** | **78** (59 procedures, 54 verified) |

| Model | MAE (INR) | RMSE | R² | n_test |
|---|---:|---:|---:|---:|
| median by procedure (baseline) | 2,187.10 | 3,077.75 | −0.0623 | 20 |
| ridge | 2,037.12 | 2,741.89 | 0.1569 | 20 |
| random forest | 1,411.45 | 2,302.83 | 0.4053 | 20 |
| xgboost | 1,270.40 | 2,072.84 | 0.5181 | 20 |

Status: **`insufficient_data`**, `served_for_estimates: false`. With 20 test rows these numbers are
a smoke test, not evidence of quality — and they may not be quoted as a model result anywhere in
the product.

## 5. What would actually unlock a served model

1. **Official rate cards, per facility, per item, with a URL.** For each hospital: the published
   PDF/page, the item name as printed, the amount, the unit (per test / per day / package), the
   ward or patient category, and the date printed on the card. The Maharashtra guide itself lists
   the right starting points — DMER `medical-colleges-and-hospitals`, `services`, and each
   hospital's patient-charge page.
2. **Enough of them.** 300 attributable records across ≥25 procedures, with at least 8 that
   PulseLine could itself verify as `verified_official_web`.
3. **A city-scoped pricing step** (small, testable change) before multi-city records can live in
   `pricing_records` without contaminating the Bhopal range.
4. **Catalogue decisions** for items that do not exist yet (OPD registration, bed-day, ICU-day,
   RBS, serum creatinine, PET-CT, contrast agents). These are real priced services; they need their
   own catalogue entries and units before they can be modelled.

Until then the product keeps answering with published records and the CGHS/PM-JAY modelled path,
and the model stays in `insufficient_data` — visibly, through `/costs/intelligence` and
`/costs/model-comparison`.
