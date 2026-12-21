# Pricing documents — intake, triage and training outcome (2026-12-21)

Three PDFs were supplied with the request "train the model on this verified hospital data". This
document records what each file actually contains, what the intake pipeline did with it, what the
training run showed, and what is still needed before an INR model can be served.

**Bottom line: 9 rows out of ~2,000 candidate price figures are attributable to a named facility
with a per-item amount and a unit. Those 9 are now in `pricing_records` as
`unverified_third_party`, city-scoped to Nagpur, after the catalogue gained the six services they
needed. The dataset is still below the 300-record / 25-procedure gate, so no model is served.**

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
| candidate figures seen | 15 | from the Maharashtra guide only |
| **staged** | **9** | GMC Nagpur: OPD registration ₹20, general bed ₹30/day, ICU ₹400/day, RBS ₹40, serum creatinine ₹40, LFT ₹200, lipid profile ₹250, CT head plain ₹350, CT abdomen plain ₹450 |
| quarantined — fictional source | 1 doc (1,105 entries) | MP list |
| quarantined — derived from specialisation | 1 doc (892 hospitals) | AP list |
| quarantined — ambiguous protocol | 1 | "CT cardiac" may be calcium score or coronary CTA; protocols are never merged |
| quarantined — statewide rate, not facility-specific | 1 | PPP whole-body PET-CT ₹10,250 covers many facilities, so it cannot be a facility price |
| quarantined — consumable, not a patient service | 2 | CT contrast agent, MRI gadolinium |
| database writes | 9 | only after review, via `import_staged_prices --apply` |

Staging file: `data/processed/pricing_documents_2026-12-21.json` (every row carries its evidence
line, tier, source URL and reason).

## 3. Promotion: city-scoped pricing first, then 9 rows

`pricing_service.estimate()` used to load every record for a service and never filter by city — a
₹350 Nagpur CT record would have dropped the Bhopal CT minimum from ₹1,704 to ₹350. That had to be
fixed before any promotion:

* `estimate()` now resolves the requested city (default Bhopal), keeps only providers in that city,
  and returns `city_scope {requested, matched_providers, excluded_other_cities}`;
* a city with no records gets `status: "no_price_data"` naming that city — never another city's
  prices;
* `/costs/intelligence` applies the same filter to its ranges, tier counts and freshness.

The six services the guide needed were added to the catalogue first (`opd_registration`,
`ward_bed_general` (per day), `icu_bed` (per day), `blood_sugar_random`, `serum_creatinine`,
`pet_ct_whole_body`), taking the catalogue from 81 to 87 services. Units live in the service name,
so no schema change was needed.

Then `import_staged_prices --apply` inserted the 9 rows:

| After import | Value |
|---|---|
| `pricing_records` | 74 → **83** (74 Bhopal + 9 Nagpur) |
| `providers` | 19 → **20** (GMC Nagpur added) |
| `services` | 81 → **87** |
| new source | `gmcnagpur-patient-charges-2026-12`, `source_type = third_party_compilation` |
| tier of the 9 rows | **`unverified_third_party`** (never `verified_official_web`) |
| re-run of the importer | 0 inserted, 9 skipped — idempotent, nothing overwritten |

Behaviour now: Bhopal CT brain plain is still ₹1,704–₹2,500 from 5 providers (unchanged);
Nagpur CT brain plain returns **one** provider at ₹350 with `insufficient_verified_data` — one
provider is never turned into a city range.

## 4. Training runs after promotion

Both recorders were re-run on the 83-row dataset (74 Bhopal + 9 Nagpur).

Governed pipeline — `python -m app.ml.train_cost_model`:

| Metric | Value |
|---|---|
| status | `insufficient_data` |
| samples | 83 |
| dataset version | `bhopal-2026-12-21-n83` |
| median-by-procedure baseline | MAE 1,736.19 · RMSE 2,357.85 · R² 0.0757 (n_test 21) |
| xgboost benchmark (not served) | MAE 823.70 · RMSE 1,810.65 · R² 0.4550 (n_test 21) |

Cost-intelligence engine — `python -m app.ml.engine.trainer`:

| Metric | Value |
|---|---|
| status | `insufficient_data`, `served_for_estimates: false` |
| samples / procedures / verified | 83 / 64 / 54 |
| median baseline | MAE 2,392.19 |
| ridge | MAE 1,203.10 |
| random forest | MAE 1,354.53 |
| xgboost | MAE 1,751.68 |
| interval | coverage 0.7143 at nominal 0.80 (n_test 21) |

A 21-row test split cannot support a quality claim, and the gate still refuses to serve either
model — 83 < 300 records. The numbers are recorded so the next data drop can be compared against
them, not quoted as a result.

## 5. What would actually unlock a served model

1. **Official rate cards, per facility, per item, with a URL.** For each hospital: the published
   PDF/page, the item name as printed, the amount, the unit (per test / per day / package), the
   ward or patient category, and the date printed on the card. The Maharashtra guide itself lists
   the right starting points — DMER `medical-colleges-and-hospitals`, `services`, and each
   hospital's patient-charge page.
2. **Enough of them.** 300 attributable records across ≥25 procedures, with at least 8 that
   PulseLine could itself verify as `verified_official_web`. A hospital list that repeats six
   procedure names for 1,100 facilities does not add depth per procedure; per-procedure depth is
   what the model needs.
3. **~~A city-scoped pricing step~~ — done in this change** (§3).
4. **~~Catalogue decisions~~ — done for six services**; contrast agents and PET-CT still need a
   facility-specific rate before they can become price records.

Until then the product keeps answering with published records and the CGHS/PM-JAY modelled path,
and the model stays in `insufficient_data` — visibly, through `/costs/intelligence` and
`/costs/model-comparison`.

---

## 6. Commands (reproducible)

```bash
cd backend
python -m app.scripts.seed                                   # adds the 6 catalogue services (idempotent)
python -m app.scripts.ingest_pricing_documents --pdf … --out ../data/processed/pricing_documents_2026-12-21.json
python -m app.scripts.import_staged_prices --staging ../data/processed/pricing_documents_2026-12-21.json            # dry run
python -m app.scripts.import_staged_prices --staging ../data/processed/pricing_documents_2026-12-21.json --apply    # writes 9 rows
python -m app.ml.train_cost_model
python -m app.ml.engine.trainer
```

Every write here is additive and idempotent: no existing row is updated, no row is deleted, no
table is created or altered, and no row can enter with a verified tier.
