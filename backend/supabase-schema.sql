-- =============================================================
-- OmniMind Schema Bootstrap (v0.2.0)
-- Run this in: Supabase Dashboard > SQL Editor
-- =============================================================
-- Direct link:
-- https://supabase.com/dashboard/project/gacynshwirvgeyrfwcly/sql/new
-- =============================================================

BEGIN;

CREATE SCHEMA IF NOT EXISTS omnimind;

CREATE TABLE IF NOT EXISTS omnimind.memories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    text TEXT NOT NULL,
    tags TEXT[] DEFAULT '{}',
    source TEXT DEFAULT 'api',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_memories_user_id ON omnimind.memories (user_id);
CREATE INDEX IF NOT EXISTS idx_memories_created_at ON omnimind.memories (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_memories_source ON omnimind.memories (source);
CREATE INDEX IF NOT EXISTS idx_memories_tags ON omnimind.memories USING GIN (tags);

-- RLS
ALTER TABLE omnimind.memories ENABLE ROW LEVEL SECURITY;

-- Service role: full access
CREATE POLICY service_role_all ON omnimind.memories
    FOR ALL USING (true) WITH CHECK (true);

-- Anon: no access
CREATE POLICY anon_block ON omnimind.memories
    FOR ALL USING (false);

-- Grants
GRANT USAGE ON SCHEMA omnimind TO service_role;
GRANT ALL ON ALL TABLES IN SCHEMA omnimind TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA omnimind TO service_role;

COMMIT;

-- Verify
SELECT table_schema, table_name
FROM information_schema.tables
WHERE table_schema = 'omnimind';
