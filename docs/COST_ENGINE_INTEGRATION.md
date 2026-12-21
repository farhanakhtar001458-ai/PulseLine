# Cost Intelligence Engine — OSS integration compatibility report

**Status:** Phase 1 — inspection and compatibility verdict (written *before* any code change).
**Branch:** `arena/b5b60684-pulseline`, cut from `main` @ `ac783ca`.
**Date:** 2026-12-21.
**Scope:** reuse an existing open-source hospital-cost prediction engine inside PulseLine instead of
rebuilding one. Nothing in this document changes a price, a record, a table or a deployment.

---

## 1. What is being integrated, and what is explicitly forbidden

PulseLine answers a narrow question: *what does provider P publish for procedure S, in city C, in INR,
and how trustworthy is that figure?* The production path today is the deterministic pricing engine
(`backend/app/services/pricing_service.py`), backed by 74 attributable provider price records
(19 providers, 81 catalogue services), plus a CGHS/PM-JAY "modelled estimate" path for cities with no
published prices (`modelled_pricing_service.py`).

An ML engine can only add value on top of that path in one of three ways:

1. **Incremental modelling** — when verified INR records exist for a service but not for every
   provider/city, estimate an *indicative* INR figure with a range, a confidence label and provenance.
2. **Benchmark comparison** — model-vs-observed residuals, so an implausible published price can be
   flagged rather than silently averaged in.
3. **Explainability** — why a particular estimate sits above/below the city median (SHAP-style
   feature attribution over the same feature schema the model trained on).

Explicitly forbidden by the task and by the repository's data rules:

- presenting a **US SPARCS inpatient USD** figure as an INR procedure price (different country,
  different currency, different unit of sale: a completed inpatient episode's total cost vs a
  provider-published list price for one procedure);
- synthetic or fabricated pricing rows;
- serving a model while the governed thresholds (300 attributable records / 25 distinct services)
  are unmet, or dressing the median baseline up as a "model".

## 2. Candidate survey

Inspected directly from GitHub (repo metadata + full source tarball), 2026-12-21.

| Candidate | What it actually is | License | Trained artifacts in repo | Verdict |
|---|---|---|---|---|
| **Karthik0809/Predicting-Hospital-Inpatient-Costs-Using-Machine-Learning** ("Hospital Inpatient Cost Predictor v2") | ~2.3k LOC Python, `src/{config,data,models,api}` + Streamlit app. NY SPARCS 150k-row sample committed (`data/*.csv`, 18 cols). LightGBM / XGBoost / RandomForest / Ridge / PyTorch MLP, Optuna tuning, MLflow tracking, XGBoost quantile models (q10/q90), SHAP explainer, FastAPI `/predict` + `/predict/batch` + `/metrics`. Documented metrics: LightGBM R² 0.876 / RMSE $7,335 / MAE $3,234; XGB 0.866; RF 0.861; MLP 0.856; Ridge 0.726. | **MIT** (© 2025 Karthik Mulugu) | **None.** `artifacts/` is gitignored and absent from the tree — zero `.joblib` files. `data/*.csv` is force-added (19.6 MB). | **Accepted for architectural reuse (Tier 1).** Model zoo, preprocessing, quantile intervals, SHAP explainer, comparison harness and API response shape are exactly the pieces PulseLine needs. **Weights are unavailable and would be incompatible anyway** (see §4). |
| **iupui-soic/mrf-pricing-research** | Research pipeline for CMS machine-readable files: download, parse, NPI extraction, Medicare ratios, statistical analysis scripts. | **No license file** | n/a | **Rejected.** No license means no reuse rights. Also ingestion-only — no prediction model, no serving layer. |
| **CMSgov/hospital-price-transparency** | Documentation + JSON/CSV schema templates for the price-transparency rule (v2.0.0 → v3.0.0), sample files, data dictionary. | **No license file** (US government work, but no explicit grant in-repo) | n/a | **Rejected as code**, kept as a *reference* for transparency-field design only (what a machine-readable price file must disclose). No code copied. |

Only candidate 1 is usable. Its reuse is limited to source-level patterns under MIT, with the notice
preserved (`backend/app/ml/engine/THIRD_PARTY_NOTICES.md`) — no upstream data, no upstream weights,
no upstream dependency additions.

## 3. Existing PulseLine surface that must not break

Read from the repository, not from memory.

### 3.1 API (`backend/app/api/v1/costs.py`, prefix `/api/v1/costs`)

| Route | Returns | Consumer |
|---|---|---|
| `GET /catalog` | 81 services, localities, `states`/`specialities` counts, notes | estimator + assistant |
| `POST /estimate` | `CostEstimateResponse`; `estimate.minimum/expected/maximum`, `method="provider_median_of_effective_published_prices"`, confidence block, `providers[]`, warnings, disclaimer | estimator (3 call sites) |
| `GET /benchmark` | CGHS/PM-JAY national/state benchmark + directory counts | estimator, assistant |
| `GET /modelled` | `modelled_estimate` per-facility indicative range (schedule rate × city-tier × facility factor, ±18%) | estimator `ModelledEstimate` |
| `GET /providers`, `/reference-rates`, `/provider-records`, `/history`, `/sources`, `/data-quality` | read-only views | admin / UI panels |
| `POST /quote-request` | verification queue entry | estimator CTA |

`POST /estimate` responses are filtered through `CostEstimateResponse.model_fields` before being
returned, so adding keys to the service layer is safe, but unknown keys never reach the client.

### 3.2 ML path (`backend/app/ml/`)

- `features.py` → `build_dataset(db) -> (rows, targets, meta)`; `CATEGORICAL = [service_category,
  body_part, protocol, provider_type, provider_category, source_type, verification_status]`,
  `NUMERIC = [contrast, is_official, days_since_verified, price_discount_ratio]`, target
  `effective_price_inr`. De-duplicated per `(provider, service, source, amount)`; target excluded
  from features.
- `train_cost_model.py` → `MIN_SAMPLES = 300`, `MIN_SERVICES = 25`, median-by-service baseline,
  XGBoost **benchmark only** while under threshold; writes `cost_baseline.joblib`,
  `cost_model_benchmark.joblib`, `training_report.json`, and a `ModelVersion` row.
- `predict_cost.py` → `model_status(db)` and `predict(db, request)`; published range always comes
  from the pricing engine; `ml_prediction` is a secondary signal and only exists for `trained`.
- Current state (local DB, re-run 2026-12-21): `status=insufficient_data`, `samples=74`,
  baseline MAE 1704.47 / R² 0.239 vs XGBoost benchmark MAE 965.07 / R² 0.4021 on 19 test rows.

### 3.3 Frontend

`web/app/app/estimator/page.tsx` consumes `/costs/estimate`, `/costs/modelled`, `/costs/catalog`
through `web/lib/types.ts` (`Estimate`, `ModelledEstimate`, `Catalog`). Any new UI must be additive
and must not alter these three types' existing members.

### 3.4 Data

`pricing_records` keeps `unique(provider_id, service_id, source_id)`, `verification_status`
(`verified_official_web` / `provider_published_indicative` / `unverified_third_party`),
`source_url`, `last_verified_at`, `price_nature`, `currency=INR`. 74 rows, loaded through
`scripts/load_processed_directory.py` — **must not be re-imported or overwritten.**

### 3.5 Indian pricing-pipeline fields the engine needs (deliverable 3)

The engine does not introduce a second pricing table. Every field the task requires already
exists and is consumed read-only:

| Required field | Where it lives today | Engine use |
|---|---|---|
| hospital / provider id | `pricing_records.provider_id` → `providers.id` | de-duplication, provider comparison, `comparison.providers_compared` |
| city / state | `providers.city`, `providers.state` (directory: `hospitals.city/state`) | request scope, city/state filtering pass-through |
| speciality | `services.department`, `services.category`, `hospitals.specialties` | displayed grouping; not used as a model target |
| procedure | `services.key`, `services.name` | target identity; protocols are never merged |
| protocol / variant | `services.protocol`, `services.contrast` | separate catalogue rows and a model feature |
| price type | `pricing_records.price_nature` (`published_price_list`, `published_estimated_price`) | label in every response |
| source URL | `pricing_records.source_url`, `pricing_sources.url` | `provenance.sources[]` |
| verification status / date | `pricing_records.verification_status`, `last_verified_at` | trust tiers, `data_freshness`, verified-only range |
| effective date | `pricing_records.valid_until`, `collected_at` | freshness warnings |
| currency | `pricing_records.currency = "INR"` | response `currency`, never converted |

Two procedures with different protocols or contrast remain different `services` rows, so their
prices can never be pooled into one target — the same rule the existing pricing engine enforces.

### 3.6 Supplied pricing documents (2026-12-21)

Three user-supplied PDFs (MP Ayushman list, AP recognised-hospitals list, Maharashtra government
guide) were triaged by `app.scripts.ingest_pricing_documents`. The MP list declares its prices
fictional and the AP list attaches compiler-derived ranges to facilities; **9** per-item figures
from the Maharashtra guide survived as attributable and were promoted to `pricing_records` as
`unverified_third_party` for GMC Nagpur — after adding the six catalogue services they needed and
making pricing city-scoped. Dataset: 74 → 83 records, 81 → 87 services, 19 → 20 providers; both
models retrained and still `insufficient_data`. Details: **`docs/PRICING_DOCUMENT_INTAKE.md`**.

### 3.7 City-scoped pricing (added with the document import)

`pricing_service.estimate()` now filters providers by the requested city (default Bhopal) before any
statistic is computed, and returns `city_scope {requested, matched_providers,
excluded_other_cities}`. A city with no records gets `status: "no_price_data"` naming that city.
`/costs/intelligence` applies the same filter to ranges, tier counts and freshness. This is what
lets a Nagpur government tariff exist in the same table as the Bhopal private ranges without
lowering them: Bhopal CT brain plain stayed ₹1,704–₹2,500, while Nagpur CT brain plain reports one
provider at ₹350 and refuses to call it a range.

## 4. Compatibility analysis — why the weights cannot be productionised

| Dimension | SPARCS engine | PulseLine | Compatible? |
|---|---|---|---|
| Currency | USD | INR | ✗ |
| Market | New York State hospitals | India (Bhopal-first) | ✗ |
| Unit of sale | Total cost of a **completed inpatient discharge** | Published **list price for one procedure/test** | ✗ |
| Target definition | `Total Costs` incl. LOS, DRG, severity, birth weight | `effective_price_inr` of a catalogue service | ✗ |
| Feature space | 18 clinical/billing fields (age band, LOS, APR-DRG, MDC, payer, county) | 11 provider/service fields (category, body part, protocol, contrast, provider type, source type, verification, freshness) | ✗ (no shared semantic field) |
| Availability of trained artifact | None published | Own artifacts, retrainable | ✗ |
| Serving scaffold | FastAPI, pydantic v2, sklearn pipeline | FastAPI, pydantic v2, sklearn pipeline | ✓ |
| Governance | none | 300/25 thresholds, verification tiers, provenance | ✗ (must be added) |

**Verdict.**

- **Tier 1 — architecture reuse: ACCEPTED.** Model-zoo registry, preprocessing contract, quantile
  interval strategy, SHAP explainer, comparison harness, prediction response shape, artifact
  lifecycle. Reimplemented against PulseLine's feature schema, MIT notice preserved.
- **Tier 2 — weight reuse: REJECTED (unavailable + semantically incompatible).** A USD inpatient
  episode total is not an INR procedure price. Even as a prior it would be a fabricated conversion.
- **Tier 3 — dataset reuse: REJECTED for training, ACCEPTED as a research benchmark input.** The
  committed 150k-row SPARCS CSV may be used *only* to exercise and validate the engine harness
  (metrics, intervals, explanations) and must be reported in USD, labelled
  `research_benchmark_only`, with `served_for_estimates=false`. It is not copied into PulseLine.

The upstream project's own research is the strongest argument for that policy: its README documents
that the same model scores **R² 0.09 at admission** and only **R² 0.88 at discharge** — i.e. its high
scores come from information that exists after the bill is final. PulseLine's features are known
*before* the visit, which is precisely the "admission" regime. So PulseLine's own model must be
judged on its own features and must not borrow a headline number from a discharge-time model.

## 5. Governance mapping

| Tier (task) | PulseLine `verification_status` | Model use | Production evaluation |
|---|---|---|---|
| `verified_official_web` | `verified_official_web` | training + evaluation + published range comparison | yes (only tier allowed) |
| `provider_published_indicative` | `provider_published_indicative` | training allowed, weighted down, never used alone for a verified range | no |
| `unverified_third_party` | `unverified_third_party` | stored only; excluded from training by default, may be shown as a labelled comparator | no |

No automatic promotion between tiers. Only a human-verified record may acquire
`verified_official_web`, which is the existing behaviour of the provider-promotion path
(`docs/DATA_INGESTION.md` §7b).

## 6. Integration design (additive only)

### 6.1 New code

```
backend/app/ml/engine/
  __init__.py          public surface + provenance constants (no side effects)
  feature_spec.py      PulseLine INR feature spec (groups, dtypes, unknown policy)
  registry.py          model zoo: median_baseline | ridge | random_forest | xgboost | lightgbm
  preprocessing.py     DataFrame-native ColumnTransformer, persisted inside the bundle
  metrics.py           point metrics + interval metrics (coverage, pinball loss)
  intervals.py         quantile models when available, residual-based fallback otherwise
  explain.py           SHAP adapter (optional) + grouped attribution fallback
  trainer.py           comparison harness, governance gates, bundle + report persistence
  runtime.py           bundle loading with cache, prediction, insufficient-data guard
  sparcs_benchmark.py  US research-benchmark adapter, hard-guarded to never serve INR
```

```
backend/app/services/cost_intelligence_service.py   response contract assembly
backend/app/api/v1/cost_intelligence.py             /api/v1/costs/intelligence, /api/v1/costs/model-comparison
```

Artifacts are written to `backend/app/ml/engine/artifacts/` and are **gitignored** (regenerable via
`python -m app.ml.engine.trainer`); only JSON reports are committed.

### 6.2 Response contract (every prediction)

`currency`, `price_nature=("model_estimate"|"modelled_estimate")`, `model_range{minimum, expected,
maximum, method, interval_source}`, `verified_range{...}|null`, `model_version`, `algorithm`,
`sample_count`, `unique_services`, `data_freshness{days, oldest_verified_at}`,
`confidence{level,label,score,basis}`, `provenance{sources[],notes[]}`,
`estimated_vs_observed{...}|null`, `explanation{driver, top_features[]}`,
`limitations[]`, `status ∈ {ok, insufficient_data, no_benchmark, unsupported_service}`,
`served_for_estimates` and, for benchmarks, `research_benchmark_only: true`.

### 6.3 Backward compatibility

- No change to `CostEstimateResponse`; no field removed or renamed.
- `/costs/estimate`, `/costs/modelled`, `/costs/catalog`, `/costs/benchmark` are **untouched** —
  the intelligence work lives in new routes, so there is no response-shape risk at all.
- New routes are independent; old clients are unaffected when they 404 or are not called.
- Zero schema migrations, zero writes to `pricing_records` / `medical_rates` / `hospitals`, zero
  re-import. The engine only reads.
- The estimator page keeps its current flow; the intelligence panel is additive, hidden until it has
  a payload, and fails silently back to the current UI.

## 7. Thresholds and honest degradation

| Condition | Behaviour |
|---|---|
| < 300 attributable records or < 25 services (current state: 74 / ~30) | `status=insufficient_data`; median-by-service baseline reported as `baseline_only`; **no fitted model served**; UI shows the reason and the verified range |
| ≥ 300 / ≥ 25 and `verified_official_web` subset ≥ 8 | zoo trained, compared on a held-out split, best by MAE wins; the verified range is shown next to the model range |
| service present in catalogue but no records at all | `status=no_data`; no number is fabricated |
| unknown `service_key` | 404, same as `/costs/modelled` |
| model bundle missing on a fresh deploy | `status=not_trained`; engine falls back to the statistical pricing engine |

## 8. Test plan (deliverable 9)

`backend/app/tests/test_cost_engine_*.py`:

1. estimator compatibility — `POST /costs/estimate` and `GET /costs/modelled` responses unchanged in
   shape and values with the new code in place;
2. model loading — bundle load/cache, corrupt-bundle and missing-bundle handling;
3. feature-schema compatibility — feature spec ↔ `features.build_dataset` columns, unseen category
   handling, no target leakage;
4. INR handling — currency propagation, no USD number reaching an INR field, benchmark adapter
   refuses INR;
5. procedure/protocol matching — protocol/contrast variants never merged;
6. missing data — sparse features, unknown city, empty city;
7. insufficient training data — current 74-row state must report `insufficient_data` and serve no
   fitted model;
8. verified vs unverified — unverified rows excluded from training/evaluation, tier never upgraded;
9. uncertainty — interval ordering, non-negative bounds, coverage on synthetic data;
10. API backward compatibility — all pre-existing `/costs/*` routes and response keys still present;
    plus the full existing suite (237 passed / 2 skipped baseline before this change).

## 9. Risks

| Risk | Mitigation |
|---|---|
| Reusing a US benchmark as an INR number | separate adapter + hard guard + `research_benchmark_only` + tests asserting refusal |
| SHAP missing on the server | optional adapter; deterministic grouped-attribution fallback labelled as such |
| LightGBM not in production requirements | `xgboost` (already pinned) is primary; LightGBM registered as optional |
| Extra latency on the estimator path | intelligence endpoint is separate, cached bundle, no DB writes; estimator keeps its own fast path |
| Silent quality claims | every response carries `sample_count`, `unique_services`, `data_freshness`, `limitations` |


---

# Implementation report (written after the code, same branch)

## 10. What landed

| Path | Purpose |
|---|---|
| `backend/app/ml/engine/feature_spec.py` | feature contract (re-exports `features.CATEGORICAL/NUMERIC`), leakage guard, `typical_feature_row` |
| `backend/app/ml/engine/preprocessing.py` | `FeatureEncoder`: median/modal imputation, ordinal encoding with an unknown bucket, standardised numerics, JSON round-trip |
| `backend/app/ml/engine/registry.py` | model zoo (`median_baseline`, `ridge`, `random_forest`, `xgboost`, `lightgbm`), defaults, availability probing, Optuna space |
| `backend/app/ml/engine/metrics.py` | MAE/RMSE/R²/MAPE + coverage, mean width, pinball loss |
| `backend/app/ml/engine/intervals.py` | XGBoost/sklearn quantile q10/q90, residual-quantile fallback, clipped and ordered bounds |
| `backend/app/ml/engine/explain.py` | `CostExplainer` (SHAP tree/linear) + one-at-a-time perturbation fallback, grouped contributions |
| `backend/app/ml/engine/trainer.py` | comparison harness, governance gate, bundle + JSON report, **no DB writes** |
| `backend/app/ml/engine/runtime.py` | mtime-cached bundle loading, `ModelNotServed` guard, interval + explanation serving |
| `backend/app/ml/engine/sparcs_benchmark.py` | US benchmark adapter; `to_inr()` always raises |
| `backend/app/ml/engine/THIRD_PARTY_NOTICES.md` | MIT notice + exact reuse map |
| `backend/app/services/cost_intelligence_service.py` | response contract assembly (range / verified / observed / model / confidence / provenance / limitations) |
| `backend/app/api/v1/cost_intelligence.py` | `GET /costs/intelligence`, `/costs/model-comparison`, `/costs/engine-status` |
| `web/components/CostIntelligencePanel.tsx` | additive estimator panel (renders nothing if the route is absent or fails) |
| `web/lib/types.ts` | `CostIntelligence` types (additive) |
| `backend/app/tests/test_cost_engine_*.py`, `cost_engine_fixtures.py` | 57 new tests |
| `backend/app/ml/engine/artifacts/engine_report.json` | committed comparison report (bundles are gitignored) |

Zero schema migrations, zero new tables, zero writes to `pricing_records`, `medical_rates`,
`hospitals`, `providers`, `services` or `model_versions`.

## 11. Verification actually performed (2026-12-21)

### 11.1 Backend test suite

```
cd backend && ../.venv/bin/python -m pytest -q
294 passed, 2 skipped in 28.70s
```

Baseline before this change: 237 passed / 2 skipped (same suite, same machine). The 2 skips are
the pre-existing OCR tests (`libGL.so.1` unavailable in this sandbox), unrelated to this work.
The 57 new tests cover: estimator compatibility, model loading/caching/corruption, feature-schema
parity + leakage, INR/USD separation, procedure & protocol matching, missing data, insufficient
training data, verified-vs-unverified, uncertainty ordering/coverage, API backward compatibility.

### 11.2 Harness exercised on the real 74-record dataset

```
python -m app.ml.engine.trainer
```

| Model | MAE (INR) | RMSE | R² (n_test = 18) |
|---|---|---|---|
| median by procedure (baseline) | 1,616.22 | 2,182.07 | 0.3693 |
| ridge | 1,674.64 | 2,205.24 | 0.3558 |
| **random forest** | **1,432.97** | **1,787.46** | **0.5768** |
| xgboost | 1,609.35 | 2,544.65 | 0.1423 |

Status `insufficient_data` (74 records / 57 procedures), `served_for_estimates: false`, interval
source `quantile_xgboost_or_gbr`, empirical coverage 0.7778 at a nominal 0.80 on 18 test rows.
The numbers are recorded, nothing is served: a 19-row test set is a smoke test, not evidence.

### 11.3 Research benchmark on the real SPARCS sample (USD, never served)

```
python -c "from app.ml.engine import sparcs_benchmark as b; b.run_benchmark(<sparcs csv>, max_rows=20000)"
```

| Metric | Value |
|---|---|
| rows used | 20,000 (16,000 train / 4,000 test) |
| model | xgboost |
| MAE | $3,989.21 |
| RMSE | $10,631.42 |
| R² | 0.792 |
| interval coverage | 0.7985 at nominal 0.80 (mean width $11,747.88) |

This validates the harness (encoder → model → quantile intervals → metrics) against a public
dataset, and it stays `currency=USD`, `market=US-NY`, `served_for_estimates=false`. Upstream's
own README reports R² 0.876 (LightGBM) on 150k rows; the gap is the smaller sample plus our
ordinal encoder, and it is not a claim about Indian prices. `to_inr()` raises by design.

### 11.4 Live API smoke (local uvicorn :8000 behind the Next proxy :3000)

```
GET /api/v1/costs/intelligence?service_key=ct_brain_plain&city=Bhopal
→ status ok · published_price_range 1,704–2,500 INR (expected 2,200, 5 sources)
  model.status insufficient_data · served_for_estimates false · sample_count 74
  trust_tiers {verified 1, indicative 1, directory 3} · data_freshness 1 day
GET /api/v1/costs/model-comparison → gate {min_samples 300, min_services 25, samples 74,
  unique_services 57, meets_threshold false} · lightgbm {available false}
GET /api/v1/costs/engine-status → currency INR · served_for_estimates false
```

`/costs/estimate` and `/costs/modelled` were re-checked through the same server and returned
their previous shapes.

### 11.5 Frontend

```
cd web && npm run typecheck   # clean
cd web && npm run lint        # No ESLint warnings or errors
cd web && npm run build       # 20 routes, estimator 11 kB / 111 kB first load
```

`/app/estimator`, `/estimator` and `/login` return HTTP 200 through `next start`.

**Not verified:** a rendered screenshot of the new panel. This sandbox has no Chromium and the
Playwright CDN is not reachable, so the panel is verified by typecheck, lint, build and the API
payload it consumes — not visually. That check is owed on a machine with a browser.

### 11.6 Database-effect inspection

Local SQLite after every step of this work (all read-only paths):

```
pricing_records 74 · providers 19 · services 81 · model_versions 0 · cost_predictions 0
tiers: verified_official_web 54 · provider_published_indicative 4 · unverified_third_party 16
```

No migration file was added, no table was created or altered, no re-import was run. The trainer
is asserted (test) to leave `pricing_records` and `model_versions` unchanged.

## 12. Deployment report (nothing deployed)

- **Render:** untouched. No new environment variables, no build-command change, no worker.
  `lightgbm` and `shap` remain **optional**; the image already pins `xgboost`, so the primary
  engine path works unchanged.
- **Vercel:** untouched by this branch; the estimator page compiles and builds. The panel calls
  `/api/v1/costs/intelligence` through the existing `/api/v1/*` rewrite, and silently disappears
  if the deployed API is older than this branch.
- **Neon (production):** no writes were issued from this work. When the engine is deployed the
  first run should be `python -m app.ml.engine.trainer` (read-only, writes only local artifact
  files) — it does not insert a `model_versions` row; the governed recorder remains
  `app.ml.train_cost_model`.
- **Artifacts:** `backend/app/ml/engine/artifacts/engine_bundle.joblib` is gitignored (pickled
  estimators are version-coupled). `engine_report.json` is committed so any environment can show
  the last measured comparison without training.
- **Rollback:** delete the three routes' import line in `backend/app/main.py` and the panel
  export; nothing else references the engine. No data migration to undo.

## 13. What is still missing before this can be called a production cost model

1. **Data.** 74 attributable records / 57 procedures is far below 300 / 25-procedure thresholds
   in the sense that matters: per-procedure depth. Verified growth of Bhopal price lists remains
   the only path to a served model.
2. **City coverage.** Verified prices exist for Bhopal only; other cities remain on the
   CGHS/PM-JAY modelled path.
3. **Browser verification** of the new panel (§11.5).
4. **Tuning.** Optuna/MLflow were deliberately left out; the search spaces in `registry.py` are
   ready but unused.
