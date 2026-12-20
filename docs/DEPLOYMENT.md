# Deployment

Targets: **Vercel** (web), **Render** (API), **Neon** (Postgres + PostGIS + pgvector),
**S3-compatible** (report files), **Expo EAS** (Android), **Firebase** (FCM, optional).

## 1. Database (Neon)

1. Create a Neon project in `ap-south-1` (Mumbai) for latency.
2. Enable extensions and apply the schema:

```bash
psql "$DATABASE_URL" -f infra/db/postgres_init.sql
```

The init SQL creates `postgis` + `vector`, the RLS helper, and the vector index used by the
assistant when Gemini embeddings are enabled.

3. Seed the research dataset once:

```bash
cd backend
DATABASE_URL=... SECRET_KEY=... python -m app.scripts.seed
```

The seed is idempotent and never deletes existing rows or production data. It upserts by
natural keys (service key, provider slug, source URL).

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
- Secrets are server-side only. The web app receives none of them; the mobile app receives none
  of them.
- Rate limiting is in-process. With more than one Render instance, front the API with Redis or
  move the limiter to the edge.

## 3. Web (Vercel)

```
Root directory: web
Build: npm run build
Output: .next
```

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

# 2. Web
cd web && npm install && npm run dev     # http://localhost:3000

# 3. Mobile
cd mobile && npm install && npx expo start
```

Demo accounts (created by the seed): `patient@pulseline.in / Patient@12345`,
`admin@pulseline.in / Admin@12345`. Change or remove them before any public deployment.

## 6. Post-deploy checklist

- [ ] `GET /health` shows `postgis`/`vector` enabled and the configured AI services as `ok`
- [ ] Signup → consent → estimator shows the `insufficient_verified_data` branch for CBC
- [ ] Report upload with a scanned image returns `needs_manual_text` and the manual path works
- [ ] Admin verify action writes an audit row
- [ ] `curl -I` shows HSTS and the security headers on the Vercel domain
- [ ] Remove demo credentials, rotate `SECRET_KEY`, enable Neon backups
- [ ] Complete the DPIA and legal review before real patient data
