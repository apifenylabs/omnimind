-- OmniMind - Supabase Schema
-- Run this in your Supabase SQL Editor (Dashboard > SQL Editor)

-- Create schema for OmniMind
CREATE SCHEMA IF NOT EXISTS omnimind;

-- Memories table
CREATE TABLE IF NOT EXISTS omnimind.memories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    text TEXT NOT NULL,
    tags TEXT[] DEFAULT '{}',
    source TEXT DEFAULT 'api',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Index for fast user_id lookups
CREATE INDEX IF NOT EXISTS idx_memories_user_id ON omnimind.memories (user_id);
CREATE INDEX IF NOT EXISTS idx_memories_created_at ON omnimind.memories (created_at DESC);

-- Enable Row Level Security
ALTER TABLE omnimind.memories ENABLE ROW LEVEL SECURITY;

-- Service role can do everything (used by backend)
CREATE POLICY "service_role_all"
    ON omnimind.memories
    FOR ALL
    USING (true)
    WITH CHECK (true);

-- Note: Phase 1 uses static API key auth via the backend (no JWT).
-- Phase 2 will integrate Supabase Auth properly with user_id derived from JWT.
-- For now, RLS is open to authenticated service_role calls only.

-- Grant usage to service role
GRANT USAGE ON SCHEMA omnimind TO service_role;
GRANT ALL ON ALL TABLES IN SCHEMA omnimind TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA omnimind TO service_role;
