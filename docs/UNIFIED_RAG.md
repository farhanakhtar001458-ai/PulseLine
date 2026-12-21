# Unified healthcare RAG

_Status: implemented and locally verified; not deployed and not bulk-indexed in production._

PulseLine previously had two retrieval surfaces: a 12-document knowledge RAG and separate
SQL endpoints for hospitals, rates, providers and provider prices. This change adds **one
additive index and one hybrid retrieval layer** over all five datasets, and wires it into the
existing `/api/v1/assistant/chat` pipeline. The deterministic pricing engine remains
authoritative; the assistant never invents a price.

## 1. Phase 1 inspection (what exists in production)

Read-only checks against `https://pulseline-api.onrender.com` on 2026-12-20/21:

| Dataset | Source table | Production rows |
| --- | --- | ---: |
| Hospital directory | `hospitals` | **30,292** |
| Medical rates (CGHS / PM-JAY / provider) | `medical_rates` | **3,478** |
| Curated providers | `providers` | **19** |
| Provider-published prices | `pricing_records` | **74** |
| Knowledge documents | `knowledge_documents` | **12** |

- Existing embeddings: `gemini:text-embedding-004`, **768 dimensions**; `knowledge_vectors`
  has 12/12 documents embedded with an HNSW cosine index.
- Existing RAG path: `rag_service.retrieve` → `vector_store.search` →
  `pgvector_cosine` (PostgreSQL) or `in_process_cosine` (SQLite).
- Existing assistant order: emergency triage → diagnosis/prescription refusal → scope guard →
  deterministic pricing engine → RAG/Gemini. This order is preserved.
- There is **no Alembic** in the repository; schema additions are SQLAlchemy `create_all` plus
  the additive SQL migration below.
- No production `DATABASE_URL` is available in the development sandbox, so production row
  counts came from the live API and production schema was inspected through the models and
  API contract. **No production migration or indexing was run.**

Expected full-index size when every source row is indexed:
`30,292 + 3,478 + 19 + 74 + 12 =` **33,875 records**.

## 2. Additive schema

Tables added by `infra/db/migrations/2026-12-20_unified_rag.sql` and
`backend/app/models/entities.py`:

### `rag_records`

| Column | Purpose |
| --- | --- |
| `id` | Stable `<record_type>:<source_pk>` id |
| `record_type` | `hospital`, `medical_rate`, `provider`, `provider_price`, `knowledge_document` |
| `source_table`, `source_pk` | Source-of-truth table and primary key |
| `searchable_text` | Denormalised searchable text with safety labels |
| `embedding` | Portable JSON vector (SQLite / pre-migration fallback) |
| `embedding_vec` | PostgreSQL `vector(768)` added by the SQL migration |
| `embedding_provider`, `embedding_dimensions`, `has_embedding` | Never mix vector spaces; failed embeddings are explicit |
| `metadata` | Structured fields used for attribution and filters |
| `source_url`, `source_description` | Attribution shown to users |
| `city`, `state`, `category`, `service` | Structured filters |
| `verification_status` | Government reference / provider verification / directory status |
| `content_hash` | Idempotent skip of unchanged rows |
| `created_at`, `updated_at`, `indexed_at`, `source_updated_at` | Lifecycle timestamps |

Unique constraint: `(record_type, source_table, source_pk)`. This is what prevents duplicate
index entries. The source tables and their IDs are never altered.

### `rag_index_runs`

Checkpoint table for the bulk indexer: status, per-type cursors, processed/indexed/embedded/
skipped/failed counters, recent failure reasons, timestamps. A crashed run can be resumed
from the last committed batch.

PostgreSQL migration also adds:

- `search_vector tsvector` generated from `searchable_text`, with a GIN index;
- HNSW index on `embedding_vec vector_cosine_ops`;
- B-tree indexes for record type, city, state, category, service, verification, content hash
  and embedding provider.

Every statement is `IF NOT EXISTS` or wrapped in an exception-safe `DO` block. There are no
`DROP`, `TRUNCATE`, `DELETE`, column rewrites or changes to existing tables. On SQLite the
portable JSON/text path is used.

## 3. What is searchable

| Record type | Fields indexed |
| --- | --- |
| `hospital` | name, category/care type/ownership, address, city/district/state/pincode, phone/emergency/email, website, specialties, facilities, accreditation, beds, source, directory verification |
| `medical_rate` | procedure, code, category, specialty, amount/base amount, currency, unit, tier/ward/accreditation, policy, effective date parsed from source notes, source |
| `provider` | name, type, category, branch/locality, address, city/state, phone, website, services summary, listing/emergency status, notes, source |
| `provider_price` | provider, service + raw service name, category, standard/discounted price, currency, price nature, source type, verification, confidence, collected/last-verified/valid-until, source URL, inclusions, notes |
| `knowledge_document` | title, category, language, content, source URL/note |

Government rates are stored with `verification_status = government_reference_rate` and text
that says they are **not a confirmed hospital quotation**. Provider prices say
**provider-published price** only for official/provider sources; third-party directory rows
say **third-party listed price**, and all say **not a confirmed quotation**. Unverified
directory hospitals say **Unverified directory listing**.

## 4. Retrieval

`unified_rag_service.retrieve()` combines four signals:

1. **pgvector cosine** on `embedding_vec` (HNSW), only when a real vector column exists.
2. **PostgreSQL full-text search** (`plainto_tsquery` over the generated `search_vector`).
3. **Exact/partial lexical match** against searchable text and source ids.
4. **Structured SQL filters** for record type, city, state, category, service and verification.

The assistant calls it with an intent-bounded record-type list. English, Hindi and Hinglish
queries are expanded with an explicit alias map (e.g. `अस्पताल → hospital`, `कीमत → price`,
`भोपाल → Bhopal`, `सरकारी दर → government rate`). Scores are weighted vector + lexical +
exact-match, and **at most 10 records** (default 8) are returned. There is no "dump the
database into Gemini" path: only the selected records enter the prompt.

If the index has not been built, the assistant transparently falls back to the existing
`rag_service` knowledge retrieval, so deployment is backward-compatible. If an embedding
provider is unavailable, text/FTS retrieval still works; vector comparison is skipped rather
than mixing 768-d spaces.

### Assistant integration

- Government-rate questions (`CGHS`, `PM-JAY`, `sarkari rate`, `reference rate`) take a
  deterministic path: the answer is built only from retrieved `medical_rate` records,
  labelled **government benchmark/package rate**, with source, effective date and a
  "not a hospital final bill" footer. Engine: `government_reference_rates`.
- Other questions use unified records as context. Sources include `record_id`,
  `record_type`, `source_url`, `verification_status`, `effective_date`, `last_verified_at`
  and `retriever`.
- Safety flags include `unified_retrieval`, `government_reference_rate`,
  `published_provider_price`, `not_a_hospital_quote` and
  `unverified_directory_listing` where applicable.
- Emergency triage and diagnosis/prescription refusal still run **before** retrieval.

## 5. Indexing operations (approval-gated)

```bash
# 1. Inspect the exact scope, changed/new counts and cost. No writes, no embedding calls.
python -m app.scripts.index_rag dry-run

# 2. Apply the additive migration (safe to run twice).
python -m app.scripts.index_rag migrate

# 3. Small sample first, local/offline embeddings (no API cost).
python -m app.scripts.index_rag index --execute --record-types knowledge_document,provider,provider_price --provider local --limit 20

# 4. Production-shaped run, after explicit approval of the dry-run/write plan.
python -m app.scripts.index_rag index --execute --provider gemini --batch-size 100

# 5. Resume a crashed/partial run from its checkpoint.
python -m app.scripts.index_rag index --execute --resume <run-id>

# 6. Monitor coverage / missing embeddings / last run.
python -m app.scripts.index_rag status
```

`index` without `--execute` is always a dry run. The indexer is a separate process and never
runs inside an API request. Batches commit with a checkpoint; content-hash-unchanged rows are
skipped; failed embeddings are written with `has_embedding = false`, counted with their
reason and left for a later incremental run — they are never silently treated as embedded.

**Do not run step 4 until the dry-run output has been reviewed and the write plan explicitly
approved.**

## 6. Cost estimate

Production health currently reports `gemini:text-embedding-004` (768 dims). Google's published
online price for legacy text embeddings is **$0.000025 per 1,000 characters** (batch request
price around $0.00002); `gemini-embedding-001` is token-priced (about $0.15 / 1M input tokens)
and supports 768 output dimensions via `outputDimensionality`.

A rough sizing using ~700–900 characters per hospital record and ~600–800 per rate record:

| Dataset | Rows | Approx. chars | Approx. online cost |
| --- | ---: | ---: | ---: |
| Hospitals | 30,292 | 21–27M | $0.53–$0.68 |
| Medical rates | 3,478 | 2.1–2.8M | $0.05–$0.07 |
| Providers / prices / knowledge | 105 | ~0.1M | <$0.01 |
| **Total** | **33,875** | **~23–30M** | **~$0.60–$0.75** |

At ~4 characters/token this is ~6–7.5M tokens; at $0.15/M tokens that is ~$0.90–$1.13.
The dry run reports the **actual** per-type character/token totals and cost using
`--usd-per-1k-chars`; use that number, not this rough range, in the approval request.
At 100 texts per batch, roughly 339 embedding requests are needed. The write is bounded by
the API provider's rate limit, not by PulseLine request latency.

**Deprecation note:** `text-embedding-004` is a legacy model (Google lists a 2026 sunset).
Changing `GEMINI_EMBEDDING_MODEL` to `gemini-embedding-001` keeps 768 dimensions, but the old
vectors are not comparable across models, so re-index `knowledge_document` (and all other
types) and rebuild the HNSW index in one planned run. Do not switch the model halfway through
an index.

## 7. Verification performed

- Full backend suite after the state-benchmark work: **209 passed, 2 skipped** (RapidOCR-dependent tests skip on this host).
- New `test_unified_rag.py`: 19 tests covering all five types, English/Hindi/Hinglish,
  hospital name + location, procedure + government rate, provider + published price,
  semantic/exact lookup, source attribution, structured filters, unverified labelling,
  duplicate prevention, incremental reindex, failed embeddings, dry-run safety, assistant
  integration, emergency safety and API compatibility.
- Real PostgreSQL 16 + pgvector smoke test in-process: migration applied twice successfully;
  `embedding_vec`, `search_vector`, HNSW and GIN indexes present; 105 vectors written;
  retrieval served by `pgvector` with `vector_used=true` and ~20 ms local latency.
- Production row counts verified through the live API (table above).
- **Not performed:** production migration, production bulk indexing, production chat smoke
  tests, and a production cost measurement (no production DATABASE_URL/GEMINI_API_KEY in the
  sandbox).

## 8. Deployment order

1. Review and merge the branch/PR.
2. Deploy the API **without** running bulk indexing. Startup `create_all` creates the portable
   `rag_records`/`rag_index_runs` tables; the assistant falls back to legacy retrieval.
3. Run `python -m app.scripts.index_rag migrate` against production (adds pgvector/FTS columns
   and indexes; no source-table changes).
4. Run `python -m app.scripts.index_rag dry-run` and record exact counts/cost.
5. Obtain explicit approval of the dry-run/write plan.
6. Run the small local/sample index first, then the approved Gemini run with checkpointing.
7. Run `status`, inspect missing embeddings, resume/repair failures.
8. Smoke-test six queries: hospital name + city, Hindi hospital query, CGHS procedure rate,
   Hinglish rate query, provider published price, MRI preparation; confirm record IDs,
   sources, labels and response compatibility.
