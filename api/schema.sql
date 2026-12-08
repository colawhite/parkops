-- ParkOps Copilot schema.
-- Loaded automatically by docker compose on a fresh volume, or run:
--   psql postgresql://postgres:devonly@localhost:5432/parkops -f api/schema.sql

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS chunks (
  id bigserial PRIMARY KEY,
  doc_id text NOT NULL,
  heading text,
  body text NOT NULL,
  effective_date date NOT NULL,
  superseded boolean DEFAULT false,
  allowed_roles text[] NOT NULL,
  embedding vector(768),
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED
);
-- Ingestion is idempotent by delete-then-insert per doc_id (see ingest.upsert_chunks).
CREATE INDEX IF NOT EXISTS chunks_tsv_idx ON chunks USING gin (tsv);
-- Approximate nearest-neighbour index. With ~25 chunks a sequential scan is as fast; this
-- matters from a few thousand chunks. Measure recall before and after if you change it.
CREATE INDEX IF NOT EXISTS chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS bookings (
  id text PRIMARY KEY,
  guest_name text,
  visit_date date,
  amount_cents int,
  status text
);

CREATE TABLE IF NOT EXISTS proposals (
  id bigserial PRIMARY KEY,
  booking_id text REFERENCES bookings,
  amount_cents int,
  reason text,
  citations text[],
  status text DEFAULT 'pending',
  created_by text,
  decided_by text,
  created_at timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS traces (
  id bigserial PRIMARY KEY,
  request_id uuid,
  step text,
  payload jsonb,
  input_tokens int,
  output_tokens int,
  latency_ms int,
  created_at timestamptz DEFAULT now()
);

-- Audit log (append-only) and staff feedback.
CREATE TABLE IF NOT EXISTS audit_log (
  id bigserial PRIMARY KEY,
  actor text NOT NULL,
  action text NOT NULL,
  target text,
  detail jsonb,
  created_at timestamptz DEFAULT now()
);
-- Append-only: any UPDATE or DELETE raises. (TRUNCATE is still possible for the table owner,
-- so in production also REVOKE the app role from owning it.)
CREATE OR REPLACE FUNCTION audit_log_immutable() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS audit_log_no_change ON audit_log;
CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();

CREATE TABLE IF NOT EXISTS feedback (
  id bigserial PRIMARY KEY,
  request_id uuid,
  rating smallint CHECK (rating IN (-1, 1)),
  comment text,
  created_by text,
  created_at timestamptz DEFAULT now()
);
