-- PulseLine production database bootstrap (Neon / managed Postgres).
-- The application creates its own tables through SQLAlchemy metadata; this file
-- adds the extensions, vector index and row-level security that SQLite cannot model.
--
-- NOTE: reviewed but not executed against a live Postgres cluster in the build
-- environment. Verify on staging before relying on RLS.

-- PostGIS is optional: locality-centroid haversine works without it.
DO $$
BEGIN
  CREATE EXTENSION IF NOT EXISTS postgis;
EXCEPTION WHEN OTHERS THEN
  RAISE NOTICE 'PostGIS unavailable (%, %). Continuing without geometry.', SQLSTATE, SQLERRM;
END $$;

CREATE EXTENSION IF NOT EXISTS vector;

-- Optional geometry column for providers (kept alongside lat/lon for migration safety).
-- ALTER TABLE providers ADD COLUMN IF NOT EXISTS geom geography(Point, 4326);
-- UPDATE providers SET geom = ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography
--   WHERE lat IS NOT NULL AND lon IS NOT NULL;

-- Unified RAG (hospitals, medical rates, providers, published prices, knowledge):
-- run `infra/db/migrations/2026-12-20_unified_rag.sql` after the application creates its
-- portable tables. It adds vector(768), a generated tsvector + GIN index and an HNSW index
-- without touching any source table.
--
-- Knowledge embeddings (768-dim for Gemini text-embedding-004).
-- ALTER TABLE knowledge_documents ADD COLUMN IF NOT EXISTS embedding vector(768);
-- CREATE INDEX IF NOT EXISTS knowledge_documents_embedding_idx
--   ON knowledge_documents USING hnsw (embedding vector_cosine_ops);

-- ---------------------------------------------------------------------------
-- Defence in depth: tenant isolation by user id.
-- The API sets `app.user_id` for the transaction, e.g.
--   SET LOCAL app.user_id = 'the-user-uuid';
-- FastAPI still enforces ownership in code; RLS is the second gate.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION current_app_user() RETURNS text AS $$
  SELECT current_setting('app.user_id', true);
$$ LANGUAGE sql STABLE;

ALTER TABLE plans ENABLE ROW LEVEL SECURITY;
CREATE POLICY plans_owner ON plans
  FOR ALL USING (user_id = current_app_user())
  WITH CHECK (user_id = current_app_user());

ALTER TABLE plan_items ENABLE ROW LEVEL SECURITY;
CREATE POLICY plan_items_owner ON plan_items
  FOR ALL USING (
    EXISTS (SELECT 1 FROM plans p WHERE p.id = plan_items.plan_id AND p.user_id = current_app_user())
  );

ALTER TABLE expenses ENABLE ROW LEVEL SECURITY;
CREATE POLICY expenses_owner ON expenses
  FOR ALL USING (user_id = current_app_user())
  WITH CHECK (user_id = current_app_user());

ALTER TABLE appointments ENABLE ROW LEVEL SECURITY;
CREATE POLICY appointments_owner ON appointments
  FOR ALL USING (user_id = current_app_user())
  WITH CHECK (user_id = current_app_user());

ALTER TABLE medical_reports ENABLE ROW LEVEL SECURITY;
CREATE POLICY reports_owner ON medical_reports
  FOR ALL USING (user_id = current_app_user())
  WITH CHECK (user_id = current_app_user());

ALTER TABLE chat_conversations ENABLE ROW LEVEL SECURITY;
CREATE POLICY conversations_owner ON chat_conversations
  FOR ALL USING (user_id = current_app_user())
  WITH CHECK (user_id = current_app_user());

-- Pricing and knowledge tables are readable by everyone but writable only by
-- the service role (the API's own connection). No RLS for SELECT is added so the
-- public estimator keeps working through a restricted role.

-- Backup reminder:
--   Neon: enable point-in-time restore before the first real patient record.
