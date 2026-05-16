"""OmniMind — AI Memory API (v0.4 — Felix Hybrid).

Combines:
  - Vector/semantic memory (Qdrant/LanceDB)
  - Relational memory (SQLite/PostgreSQL)
  - Graph memory (Kuzu)
  - Felix PARA Layer 1-3 (~/life/ daily notes, ECL, consolidation)
  - CEO heartbeat (reverse-prompt task gen, RAM check)
  - Memify nightly worker (tacit knowledge extraction)

Endpoints:
  POST   /memories              Store a memory with vector embedding
  POST   /memories/query        Semantic search over memories
  GET    /memories/user/{id}    List user memories (paginated)
  DELETE /memories/{id}         Delete a memory
  GET    /ping                  Health check
  GET    /health                Detailed health
  POST   /felix/life            Ensure PARA structure
  GET    /felix/life/daily      Read today's daily note
  POST   /felix/ecl/run         Run ECL pipeline
  POST   /felix/consolidate     Run Memify consolidation
  GET    /felix/ceo/beat        Run CEO heartbeat
  GET    /felix/ceo/status      CEO status
"""

import json
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from sqlalchemy import desc

from .config import (
    CORS_ORIGINS, ALLOWED_SOURCES, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY,
    LIFE_DIR, ECL_AUTO_RUN,
)
from .database import get_db, init_db, MemoryRecord
from .auth import get_user_id_middleware
get_user_id = get_user_id_middleware()
from .embeddings import embed_text
from .vector_store import create_qdrant_client, ensure_collection, upsert_vector, search_vectors, delete_vector
from .rate_limit import rate_limiter

# ─── Global Qdrant client (lazy init) ───
_qdrant_instance = None


def get_qdrant():
    global _qdrant_instance
    if _qdrant_instance is None:
        _qdrant_instance = create_qdrant_client()
        ensure_collection(_qdrant_instance)
    return _qdrant_instance


# Felix Layer (v0.4)
from .life_layer import (
    ensure_life_structure, ensure_today_note, read_daily_note,
    list_recent_dates, scan_project_folders, latest_consolidation_entry,
    append_to_daily_note, get_life_dir,
)
from .ecl_pipeline import ECLPipeline
from .memify_worker import MemifyWorker
from .ceo_heartbeat import CEOHeartbeat

# Conditional Stripe billing (no-op if STRIPE_SECRET_KEY not set)
try:
    from .billing import register_routes as register_billing_routes
    HAS_BILLING = True
except Exception:
    HAS_BILLING = False
    register_billing_routes = None

# Felix workers (lazy init)
_ecl = None
_memify = None
_ceo = None


def get_ecl() -> ECLPipeline:
    global _ecl
    if _ecl is None:
        _ecl = ECLPipeline(life_dir=LIFE_DIR)
    return _ecl


def get_memify() -> MemifyWorker:
    global _memify
    if _memify is None:
        _memify = MemifyWorker(life_dir=LIFE_DIR)
    return _memify


def get_ceo() -> CEOHeartbeat:
    global _ceo
    if _ceo is None:
        _ceo = CEOHeartbeat(life_dir=LIFE_DIR)
    return _ceo


logger = logging.getLogger("omnimind")

# --- FastAPI app ---

app = FastAPI(title="OmniMind API (Felix Hybrid)", version="0.4.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Billing routes (if Stripe configured) ---
if HAS_BILLING and register_billing_routes is not None:
    register_billing_routes(app)
    logger.info("Stripe billing routes registered")

# --- Felix Layer — Auto-init on startup ---

@app.on_event("startup")
async def startup():
    logger.info("OmniMind v0.4 (Felix Hybrid) starting up...")
    
    # Core DB
    init_db()
    
    # Qdrant (lazy init via get_qdrant)
    
    # Felix Layer 1 — Auto-create PARA structure
    try:
        life_result = ensure_life_structure()
        if life_result.get("created"):
            logger.info("Felix PARA structure: created %d items", len(life_result["created"]))
        logger.info("Felix Layer 1 (PARA) initialized")
    except Exception as e:
        logger.warning("Felix Layer 1 init failed (non-fatal): %s", e)
    
    # Felix Layer 2 — Ensure today's daily note
    try:
        ensure_today_note()
        logger.info("Felix Layer 2 (daily note) initialized")
    except Exception as e:
        logger.warning("Felix Layer 2 init failed (non-fatal): %s", e)
    
    # Felix Layer 3 — ECL pipeline
    if ECL_AUTO_RUN:
        try:
            ecl = get_ecl()
            ecl_result = ecl.run_once()
            logger.info("ECL pipeline: %d new notes, %d events, needs_consolidation=%s",
                        len(ecl_result.get("new_notes", [])),
                        ecl_result.get("events_detected", 0),
                        ecl_result.get("consolidation_needed", False))
        except Exception as e:
            logger.warning("ECL init failed (non-fatal): %s", e)
    
    logger.info("OmniMind v0.4 ready")


# --- Schemas ---


class StoreMemoryRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    source: str = Field(default="api")

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, v):
        if len(v) > 10:
            raise ValueError("Maximum 10 tags allowed")
        for tag in v:
            if len(tag) > 50:
                raise ValueError("Each tag must be 50 characters or fewer")
        return v

    @field_validator("source")
    @classmethod
    def validate_source(cls, v):
        if v not in ALLOWED_SOURCES:
            raise ValueError(f"Source must be one of: {', '.join(sorted(ALLOWED_SOURCES))}")
        return v


class MemoryResponse(BaseModel):
    id: str
    text: str
    tags: list[str]
    source: Optional[str] = None
    score: Optional[float] = None
    created_at: str


class QueryMemoryRequest(BaseModel):
    q: str = Field(..., max_length=2000)


class QueryMemoryResponse(BaseModel):
    results: list[MemoryResponse]


class StoreMemoryResponse(BaseModel):
    id: str
    status: str


class PingResponse(BaseModel):
    status: str


# --- Auth dependency with rate limit ---


async def authenticated_user(
    user_id: str = Depends(get_user_id),
) -> str:
    if not rate_limiter.check(user_id):
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again later.")
    return user_id


# --- Endpoints ---


@app.get("/ping", response_model=PingResponse)
async def ping():
    return {"status": "ok"}


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/deploy-schema")
async def deploy_schema():
    """Return the SQL schema for Supabase deployment.
    
    Paste this SQL into Supabase Dashboard > SQL Editor to initialize the DB.
    """
    sql = """-- OmniMind Schema - Run in Supabase SQL Editor
CREATE SCHEMA IF NOT EXISTS omnimind;

CREATE TABLE IF NOT EXISTS omnimind.memories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL,
    text TEXT NOT NULL,
    tags TEXT[] DEFAULT '{}',
    source TEXT DEFAULT 'api',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_memories_user_id ON omnimind.memories (user_id);
CREATE INDEX IF NOT EXISTS idx_memories_created_at ON omnimind.memories (created_at DESC);

ALTER TABLE omnimind.memories ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS service_role_all ON omnimind.memories;
CREATE POLICY service_role_all ON omnimind.memories FOR ALL USING (true) WITH CHECK (true);

GRANT USAGE ON SCHEMA omnimind TO service_role;
GRANT ALL ON ALL TABLES IN SCHEMA omnimind TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA omnimind TO service_role;
"""

    # Try auto-deploy via Supabase Management API if SUPABASE_SERVICE_ROLE_KEY is set
    mgmt_result = None
    if SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY:
        project_ref = SUPABASE_URL.replace("https://", "").split(".")[0]
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                # Use the Data API's stored procedure approach: create a function on the fly
                payload = {"query": sql.replace("\n", " ").replace("  ", " ").replace("    ", " ")}
                resp = await client.post(
                    f"https://api.supabase.com/platform/sql",
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                        "Content-Type": "application/json",
                        "X-Supabase-Project-Ref": project_ref,
                    },
                )
                if resp.status_code == 200:
                    mgmt_result = {"status": "applied"}
                else:
                    mgmt_result = {
                        "status": "failed",
                        "error": resp.text[:300],
                        "note": "Management API may need a Supabase PAT instead of service_role key",
                    }
        except Exception as e:
            mgmt_result = {"status": "error", "error": str(e)[:200]}

    return {
        "message": "Paste this SQL in Supabase Dashboard > SQL Editor",
        "dashboard_url": f"https://supabase.com/dashboard/project/{SUPABASE_URL.replace('https://', '').split('.')[0]}/sql/new" if SUPABASE_URL else None,
        "auto_deploy": mgmt_result,
        "sql": sql,
    }


@app.post("/memories", response_model=StoreMemoryResponse)
async def store_memory(
    body: StoreMemoryRequest,
    user_id: str = Depends(authenticated_user),
    db: Session = Depends(get_db),
):
    """Store a memory with vector embedding.

    Phase 1: plaintext stored directly in text column.
    Phase 2: text will be AES-256-GCM encrypted before storage.
    """
    # Generate embedding (async-safe via executor)
    vector = await embed_text(body.text)

    # Store in DB
    memory_id = str(uuid.uuid4())
    record = MemoryRecord(
        id=memory_id,
        user_id=user_id,
        text=body.text,
        tags=json.dumps(body.tags),
        source=body.source,
        created_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.commit()

    # Store vector in Qdrant
    upsert_vector(get_qdrant(), memory_id, vector, user_id)

    return StoreMemoryResponse(id=memory_id, status="stored")


@app.post("/memories/query", response_model=QueryMemoryResponse)
async def query_memories(
    body: QueryMemoryRequest,
    user_id: str = Depends(authenticated_user),
    db: Session = Depends(get_db),
):
    """Search memories by semantic similarity.

    1. Embed query text
    2. Search Qdrant (top_k=10, filtered by user_id)
    3. Fetch matching records from SQLite/PostgreSQL
    4. Return [{id, text, tags, score, created_at}, ...]
    """
    query_vector = await embed_text(body.q)

    search_result = search_vectors(get_qdrant(), query_vector, user_id, top_k=10)
    if not search_result:
        return QueryMemoryResponse(results=[])

    rid_to_score = {str(p.id): p.score for p in search_result}

    # Fetch from DB
    records = (
        db.query(MemoryRecord)
        .filter(
            MemoryRecord.id.in_(list(rid_to_score.keys())),
            MemoryRecord.user_id == user_id,
        )
        .all()
    )
    id_map = {r.id: r for r in records}

    results = []
    for rid, score in rid_to_score.items():
        record = id_map.get(rid)
        if not record:
            continue
        results.append(
            MemoryResponse(
                id=str(record.id),
                text=record.text,
                tags=json.loads(record.tags) if record.tags else [],
                source=record.source,
                score=score,
                created_at=record.created_at.isoformat() if record.created_at else "",
            )
        )

    results.sort(key=lambda r: r.score or 0.0, reverse=True)
    return QueryMemoryResponse(results=results)


@app.get("/memories/user/{target_user_id}")
async def list_user_memories(
    target_user_id: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    user_id: str = Depends(authenticated_user),
    db: Session = Depends(get_db),
):
    """List all memories for a user (paginated, includes content in Phase 1)."""
    if target_user_id != user_id:
        raise HTTPException(status_code=403, detail="Cannot list another user's memories")

    total = (
        db.query(MemoryRecord)
        .filter(MemoryRecord.user_id == user_id)
        .count()
    )
    records = (
        db.query(MemoryRecord)
        .filter(MemoryRecord.user_id == user_id)
        .order_by(desc(MemoryRecord.created_at))
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "memories": [
            {
                "id": r.id,
                "text": r.text,
                "tags": json.loads(r.tags) if r.tags else [],
                "source": r.source,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in records
        ],
    }


@app.delete("/memories/{memory_id}")
async def delete_memory(
    memory_id: str,
    user_id: str = Depends(authenticated_user),
    db: Session = Depends(get_db),
):
    """Delete a memory from both DB and Qdrant."""
    record = (
        db.query(MemoryRecord)
        .filter(MemoryRecord.id == memory_id, MemoryRecord.user_id == user_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Memory not found")

    db.delete(record)
    db.commit()

    delete_vector(get_qdrant(), memory_id)

    return {"status": "deleted", "id": memory_id}


# ═══════════════════════════════════════════════════════════════
# Felix Layer API Endpoints (v0.4)
# ═══════════════════════════════════════════════════════════════


# ── Layer 1: PARA Life Structure ─────────────────────────────


@app.post("/felix/life")
def felix_ensure_life():
    """Ensure PARA structure exists (Felix Layer 1)."""
    result = ensure_life_structure()
    return {
        "status": "ok",
        "created": result.get("created", []),
        "existing": result.get("existing", []),
    }


@app.get("/felix/life/info")
def felix_life_info():
    """Get Felix PARA info and health."""
    life_dir = str(get_life_dir())
    # Check structure
    from pathlib import Path
    life = get_life_dir()
    structure = {
        "root": str(life),
        "daily/": len(list((life / "daily").glob("*.md"))) if (life / "daily").exists() else 0,
        "Archives/": (life / "Archives").exists(),
        "Areas/": (life / "Areas").exists(),
        "Resources/": (life / "Resources").exists(),
        "Projects/": (life / "Projects").exists(),
        "consolidation-log.md": (life / "consolidation-log.md").exists(),
        "README.md": (life / "README.md").exists(),
    }
    recent = list_recent_dates()
    projects = scan_project_folders()
    latest_cons = latest_consolidation_entry()
    return {
        "status": "ok",
        "life_dir": life_dir,
        "structure": structure,
        "recent_daily_notes": recent,
        "active_projects": len(projects),
        "latest_consolidation": latest_cons,
    }


# ── Layer 2: Daily Notes ─────────────────────────────────----


@app.get("/felix/life/daily")
def felix_get_daily_note(date: Optional[str] = Query(None)):
    """Read a daily note. Defaults to today."""
    try:
        # Ensure today's note exists
        ensure_today_note()
        content = read_daily_note(date)
        return {"status": "ok", "date": date or "today", "content": content}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/felix/life/daily/append")
async def felix_append_daily(body: dict):
    """Append content to a section in today's daily note.

    Body: { "section": "Highlights", "content": "- Did X\n- Completed Y" }
    """
    section = body.get("section", "Highlights")
    content = body.get("content", "")
    if not content:
        raise HTTPException(status_code=400, detail="content is required")
    try:
        ensure_today_note()
        success = append_to_daily_note(section, content)
        return {"status": "appended" if success else "failed"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/felix/life/daily/recent")
def felix_recent_dates():
    """List recent daily notes."""
    return {"dates": list_recent_dates()}


# ── Layer 3: ECL Pipeline ────────────────────────────────────


@app.post("/felix/ecl/run")
def felix_ecl_run(force: bool = Query(False)):
    """Run ECL pipeline (event detection + consolidation check)."""
    try:
        ecl = get_ecl()
        result = ecl.run_once(force_consolidation=force)
        return {
            "status": "ok",
            "new_notes": result.get("new_notes", []),
            "events_detected": result.get("events_detected", 0),
            "consolidation_needed": result.get("consolidation_needed", False),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/felix/ecl/status")
def felix_ecl_status():
    """ECL pipeline status."""
    ecl = get_ecl()
    cursor = ecl.cursor if hasattr(ecl, 'cursor') else {}
    return {
        "last_check": cursor.get("last_check"),
        "processed_dates": len(cursor.get("processed_dates", [])),
        "last_consolidation": cursor.get("last_consolidation"),
        "needs_consolidation": ecl.needs_consolidation(),
    }


# ── Layer 4: Consolidation (Memify Worker) ───────────────────


@app.post("/felix/consolidate")
def felix_consolidate():
    """Run full nightly consolidation (Memify worker)."""
    try:
        memify = get_memify()
        result = memify.run_full_consolidation()
        return {
            "status": "ok",
            "consolidation": result,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/felix/consolidation/log")
def felix_consolidation_log():
    """Get the latest consolidation log entry."""
    entry = latest_consolidation_entry()
    return {"latest": entry}


# ── Layer 5: CEO Heartbeat ───────────────────────────────────


@app.get("/felix/ceo/beat")
def felix_ceo_beat():
    """Run one CEO heartbeat cycle."""
    try:
        ceo = get_ceo()
        result = ceo.beat()
        return {
            "status": "ok",
            "heartbeat_at": result.get("heartbeat_at"),
            "tasks_generated": result.get("tasks_generated", []),
            "can_launch": result.get("can_launch", False),
            "launched": result.get("launched"),
            "ram": result.get("ram", {}),
            "session_count": result.get("session_count", 0),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/felix/ceo/status")
def felix_ceo_status():
    """CEO heartbeat status."""
    try:
        ceo = get_ceo()
        active = ceo.load_existing_sessions()
        return {
            "active_sessions": active,
            "max_sessions": 3,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
