#!/usr/bin/env python3
"""
OmniMind — Supabase Schema Bootstrap

Run this ONCE after creating your Supabase project to initialize the
omnimind schema, tables, indexes, RLS policies, and service_role grants.

Usage:
  1. Open https://supabase.com/dashboard/project/{ref}/sql/new
  2. Copy and paste the output SQL
  3. Hit "Run"

Or, if you have a Supabase Personal Access Token (sbp_*):
    python scripts/migrate.py --token sbp_xxx

The --auto flag attempts deployment via Management API.
"""

import os
import sys
import json

SCHEMA_SQL = """
-- =============================================================
-- OmniMind Schema Bootstrap (v0.2.0)
-- Run this in: Supabase Dashboard > SQL Editor
-- =============================================================

-- 1. Schema
CREATE SCHEMA IF NOT EXISTS omnimind;

-- 2. Core memories table
--    Phase 1: text is plaintext (encryption in Phase 2)
--    Phase 2: text will be encrypted_blob BYTEA + iv BYTEA
CREATE TABLE IF NOT EXISTS omnimind.memories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    text TEXT NOT NULL,
    tags TEXT[] DEFAULT '{}',
    source TEXT DEFAULT 'api',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Phase 2 columns (reserved, nullable):
    -- encrypted_blob BYTEA,
    -- iv BYTEA
);

-- 3. Indexes
CREATE INDEX IF NOT EXISTS idx_memories_user_id
    ON omnimind.memories (user_id);
CREATE INDEX IF NOT EXISTS idx_memories_created_at
    ON omnimind.memories (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_memories_source
    ON omnimind.memories (source);
CREATE INDEX IF NOT EXISTS idx_memories_tags
    ON omnimind.memories USING GIN (tags);

-- 4. Row-Level Security
ALTER TABLE omnimind.memories ENABLE ROW LEVEL SECURITY;

-- 5. Policies
--    Service role: full access (used by backend API key)
DROP POLICY IF EXISTS service_role_all ON omnimind.memories;
CREATE POLICY service_role_all ON omnimind.memories
    FOR ALL
    USING (true)
    WITH CHECK (true);

--    Anon role: no access (frontend uses backend, not direct access)
DROP POLICY IF EXISTS anon_block ON omnimind.memories;
CREATE POLICY anon_block ON omnimind.memories
    FOR ALL
    USING (false);

-- 6. Grants
GRANT USAGE ON SCHEMA omnimind TO service_role;
GRANT ALL ON ALL TABLES IN SCHEMA omnimind TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA omnimind TO service_role;

-- 7. Verify
SELECT 'OmniMind schema ready' AS status;
SELECT count(*)::TEXT AS table_count
FROM information_schema.tables
WHERE table_schema = 'omnimind';
"""


def print_sql():
    """Print the SQL for manual execution in Supabase Dashboard."""
    supabase_url = os.getenv("SUPABASE_URL", "https://gacynshwirvgeyrfwcly.supabase.co")
    project_ref = supabase_url.replace("https://", "").split(".")[0]
    dashboard_url = f"https://supabase.com/dashboard/project/{project_ref}/sql/new"

    print("=" * 60)
    print("  OmniMind Schema Bootstrap — Manual Mode")
    print("=" * 60)
    print()
    print(f"  1. Open: {dashboard_url}")
    print("  2. Paste the SQL below")
    print("  3. Hit 'Run'")
    print()
    print("—" * 60)
    print(SCHEMA_SQL)


def auto_deploy(token: str):
    """Attempt auto-deploy via Supabase Management API."""
    import httpx as _httpx

    supabase_url = os.getenv("SUPABASE_URL", "")
    if not supabase_url:
        print("❌ SUPABASE_URL not set. Use --manual or set env var.")
        sys.exit(1)

    project_ref = supabase_url.replace("https://", "").split(".")[0]
    print(f"🔄 Deploying to project: {project_ref}")

    # Clean SQL for API
    clean_sql = " ".join(line.strip() for line in SCHEMA_SQL.split("\n") if line.strip() and not line.startswith("--"))

    try:
        client = _httpx.Client(timeout=30)
        resp = client.post(
            f"https://api.supabase.com/v1/projects/{project_ref}/database/query",
            json={"query": clean_sql},
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )
        if resp.status_code == 201 or resp.status_code == 200:
            print("✅ Schema deployed successfully!")
            return True
        else:
            print(f"❌ Failed: HTTP {resp.status_code}")
            print(f"   {resp.text[:500]}")
            return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="OmniMind Schema Bootstrap")
    parser.add_argument("--token", type=str, help="Supabase PAT (sbp_xxx) for auto-deploy")
    parser.add_argument("--auto", action="store_true", help="Auto-deploy with SUPABASE_PAT env var")
    args = parser.parse_args()

    token = args.token or os.getenv("SUPABASE_PAT", "")

    if token:
        auto_deploy(token)
    else:
        print_sql()
