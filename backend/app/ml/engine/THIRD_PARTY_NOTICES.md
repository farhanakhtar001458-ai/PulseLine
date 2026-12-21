# Third-party notices — cost-intelligence engine

The architecture of `backend/app/ml/engine/` is adapted from an open-source project. The
licence below applies to the upstream material; PulseLine's adaptation is distributed under
the same terms for the reused portions.

---

## Hospital Inpatient Cost Predictor v2

- **Repository:** https://github.com/Karthik0809/Predicting-Hospital-Inpatient-Costs-Using-Machine-Learning
- **Author:** Karthik Mulugu
- **Licence:** MIT
- **What PulseLine reused (source-level patterns, rewritten against its own feature schema):**
  - `src/models/traditional.py` → model-zoo factory, per-algorithm defaults, evaluation helper
    (`backend/app/ml/engine/registry.py`, `metrics.py`);
  - `src/data/preprocessor.py` → impute-then-ordinal-encode pipeline persisted beside the model
    (`backend/app/ml/engine/preprocessing.py`, implemented without pandas);
  - `src/models/trainer.py` → train/compare/select orchestration, quantile interval step,
    metrics persistence (`backend/app/ml/engine/trainer.py`, `intervals.py`);
  - `src/models/explainer.py` → `CostExplainer` with TreeExplainer/LinearExplainer and top-k
    output (`backend/app/ml/engine/explain.py`, plus a model-agnostic perturbation fallback);
  - `src/api/{main,schemas}.py` → artifact lifecycle at startup and a prediction response that
    carries a currency, an interval and the feature list (`runtime.py`, the `/costs/intelligence`
    contract).

- **What PulseLine did NOT reuse:** no trained weights (the upstream project publishes none —
  `artifacts/` is gitignored), no dataset (the NY SPARCS CSV stays upstream; PulseLine reads a
  local copy only for the research benchmark and never commits it), no dependencies (Optuna,
  MLflow, torch, streamlit and pandas were deliberately not added), no feature schema and no
  target definition.

- **Why the upstream model is not served:** its target is the total USD cost of a completed
  inpatient discharge in New York State. PulseLine prices a single procedure in INR from Indian
  provider price lists. See `docs/COST_ENGINE_INTEGRATION.md` §4.

---

## MIT License

Copyright (c) 2025 Karthik Mulugu

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

---

## Considered and not used

- `iupui-soic/mrf-pricing-research` — no licence file; ingestion/analysis pipeline, no model to
  reuse.
- `CMSgov/hospital-price-transparency` — no licence file in the repository; used only as a
  documentation reference for transparency fields. No code or schema files were copied.
