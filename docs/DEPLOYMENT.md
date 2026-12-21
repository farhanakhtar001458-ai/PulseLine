# Deployment

Targets: **Vercel** (web), **Render** (API), **Neon** (Postgres + PostGIS + pgvector),
**S3-compatible** (report files), **Expo EAS** (Android), **Firebase** (FCM, optional).

## 1. Database (Neon)

1. Create a Neon project in `ap-south-1` (Mumbai) for latency.
2. Enable extensions and apply the schema:

```bash
psql "$DATABASE_URL" -f infra/db/postgres_init.sql
```

The init SQL enables `vector` (pgvector) and, when the extension is available, `postgis`, plus
the RLS helper policies. `vector` is required for the assistant; PostGIS is optional and only
used for future geometry columns — distances currently use haversine in Python.

3. Seed and build the vector index:

```bash
cd backend
export DATABASE_URL='postgresql+psycopg://…'
SECRET_KEY=... python -m app.scripts.seed
python -m app.scripts.index_vectors
```

`index_vectors` creates the `knowledge_vectors` table with a `vector(768)` column and an HNSW
cosine index, then upserts one row per knowledge document. Re-run it after changing the
embedding provider (Gemini ↔ offline fallback). Both are idempotent and never delete existing
rows or production data.

Verify:

```bash
curl -s $API/api/v1/health | jq '.checks.vector_store'
# {"status":"ok","backend":"pgvector","detail":"12/12 documents embedded · 768 dims"}
```

### 1a. Unified healthcare RAG (additive, approval-gated)

```bash
cd backend
export DATABASE_URL='postgresql+psycopg://…'

# Inspect scope/cost only. No writes and no embedding requests.
python -m app.scripts.index_rag dry-run

# Additive schema only (safe twice; source tables untouched).
python -m app.scripts.index_rag migrate

# Small sample first (offline embeddings, no API cost).
python -m app.scripts.index_rag index --execute --record-types knowledge_document --provider local --limit 12

# After the dry-run/write plan is explicitly approved:
python -m app.scripts.index_rag index --execute --provider gemini --batch-size 100
python -m app.scripts.index_rag status
```

The assistant keeps working through the legacy knowledge path until the index exists. Do not
run the full Gemini bulk index without approval; see [`UNIFIED_RAG.md`](./UNIFIED_RAG.md) for
counts, cost estimate, resume and verification. Re-running is safe: unchanged rows are skipped
by content hash and the unique source constraint prevents duplicates.

### 1b. All-India hospital directory (production)

Do not run the healthcare ETL directly against production. The reviewed wrapper
`scripts/production_ingest.py` requires a Neon TLS URL, a verified branch/PITR snapshot reference,
the exact three source-file hashes, and proves that curated tables did not change:

```bash
python scripts/production_ingest.py --preflight --raw-dir data/raw
python scripts/production_ingest.py --execute \
  --expected-fingerprint sha256:<from preflight> \
  --backup-kind neon_branch --backup-ref br-<id> \
  --backup-verified-at <ISO-8601-with-timezone> \
  --raw-dir data/raw --processed-dir data/processed-prod-<date>
```

It is read-only until `--execute`, has no skip-backup flag, and treats a failed live-API unverified
label check as a failed deployment. The current production status and blocker are recorded in
`docs/PRODUCTION_DEPLOYMENT_REPORT.md`.

## 2. API (Render)

`infra/render.yaml` defines a Python web service:

```yaml
buildCommand: pip install -r backend/requirements.txt
startCommand: cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT
healthCheckPath: /health
```

Set these environment variables in the Render dashboard (never in the repo):

```
SECRET_KEY=<64-char random>
ENVIRONMENT=production
DATABASE_URL=postgresql+psycopg://…
WEB_ORIGIN=https://<your-vercel-domain>
GEMINI_API_KEY=…
GEMINI_MODEL=gemini-2.0-flash
SARVAM_API_KEY=…
SARVAM_STT_MODEL=saaras:v4
SARVAM_TTS_MODEL=bulbul:v4-flash
# Optional; must be valid for the TTS model (v4-flash uses persona IDs).
SARVAM_TTS_SPEAKER=
GOOGLE_MAPS_API_KEY=…
STORAGE_BUCKET=…
STORAGE_ENDPOINT=…
STORAGE_ACCESS_KEY=…
STORAGE_SECRET_KEY=…
FCM_PROJECT_ID=…
FCM_CLIENT_EMAIL=…
FCM_PRIVATE_KEY="-----BEGIN PRIVATE KEY-----\n…"
```

Notes:

- `GEMINI_API_KEY`, `SARVAM_API_KEY`, `GOOGLE_MAPS_API_KEY` are optional; each feature degrades
  with an explicit status instead of crashing. Do not fake them.
- Voice: the backend logs `Sarvam voice disabled: missing environment variable(s) SARVAM_API_KEY`
  at startup and `/api/v1/voice/status` returns `configured: false`, `missing_env:
  ["SARVAM_API_KEY"]`. Set the key on the Render service (not Vercel) and redeploy. Keep
  `SARVAM_STT_MODEL=saaras:v4` and `SARVAM_TTS_MODEL=bulbul:v4-flash`; leave
  `SARVAM_TTS_SPEAKER` empty unless you have checked the persona ID against the model.
- Secrets are server-side only. The web app receives none of them; the mobile app receives none
  of them.
- Rate limiting is in-process. With more than one Render instance, front the API with Redis or
  move the limiter to the edge.

## 3. Web (Vercel)

```
Root directory: web
Build: npm run build
Output: .next
Node.js: 26.x  (pinned in web/package.json engines + web/.nvmrc)
```

Vercel has discontinued Node 20.x. If a deployment stops before install with
`Found invalid or discontinued Node.js Version: "20.x"`, set
**Project → Settings → General → Node.js Version** to **26.x** and redeploy. The repo pins
`engines.node = "26.x"` and `.nvmrc = 26` so the setting is reproducible for fresh clones.

Environment: `BACKEND_URL=https://<render-service>.onrender.com` (server-side rewrite target).
Do not expose it as `NEXT_PUBLIC_*`.

`web/next.config.js` already sets security headers and the `/api/v1/:path*` rewrite, so the
browser only ever talks to the Vercel origin.

## 4. Mobile (Expo EAS)

```bash
cd mobile
npm install
npx eas init            # creates the project id, paste it into app.json extra.eas.projectId
npx eas build -p android --profile preview
```

`app.json` → `extra.apiBaseUrl` must point at the deployed API over HTTPS. For local Android
emulator testing keep `http://10.0.2.2:8000`.

Android permissions declared: `RECORD_AUDIO`, `INTERNET`, `POST_NOTIFICATIONS`.

## 5. Run everything locally

```bash
# 1. API
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
cd backend && ../.venv/bin/python -m app.scripts.seed
../.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 1b. Optional but recommended: real PostgreSQL 16 + pgvector
../.venv/bin/python -m app.scripts.dev_postgres --data-dir /tmp/pulseline_pgdata &
export DATABASE_URL='postgresql+psycopg://postgres:@/postgres?host=/tmp/pulseline_pgdata'
../.venv/bin/python -m app.scripts.seed
../.venv/bin/python -m app.scripts.index_vectors
../.venv/bin/python -m app.scripts.index_rag migrate
../.venv/bin/python -m app.scripts.index_rag index --execute --provider local --limit 20

# 2. Web
cd web && npm install && npm run dev     # http://localhost:3000

# 3. Mobile
cd mobile && npm install && npx expo start
```

Demo accounts (created by the seed): `patient@pulseline.in / Patient@12345`,
`admin@pulseline.in / Admin@12345`. Change or remove them before any public deployment.

## 6. Post-deploy checklist

- [ ] `GET /health` shows `vector_store.backend = pgvector`, `ocr.engine = rapidocr_onnx_ppocr_v4`,
      and configured AI services as `ok`
- [ ] Signup → consent → estimator shows the `insufficient_verified_data` branch for CBC
- [ ] Report upload with a scanned image returns `needs_manual_text` and the manual path works
- [ ] Admin verify action writes an audit row
- [ ] `curl -I` shows HSTS and the security headers on the Vercel domain
- [ ] Remove demo credentials, rotate `SECRET_KEY`, enable Neon backups
- [ ] Complete the DPIA and legal review before real patient data
