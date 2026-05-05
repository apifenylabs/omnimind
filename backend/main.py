"""OmniMind — AI Memory API (Phase 1 MVP).

Plaintext storage, static API key auth, Qdrant vector search.

Endpoints:
  POST   /memories              Store a memory with vector embedding
  POST   /memories/query        Semantic search over memories
  GET    /memories/user/{id}    List user memories (paginated)
  DELETE /memories/{id}         Delete a memory
  GET    /ping                  Health check
  GET    /health                Detailed health

Phase 2 additions:
  - AES-256-GCM encryption of stored text
  - Supabase JWT auth
  - Encryption key derivation table
"""

import json
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from sqlalchemy import desc

from .config import CORS_ORIGINS, ALLOWED_SOURCES
from .database import get_db, init_db, MemoryRecord
from .auth import get_user_id
from .embeddings import embed_text
from .vector_store import create_qdrant_client, ensure_collection, upsert_vector, search_vectors, delete_vector
from .rate_limit import rate_limiter

logger = logging.getLogger("omnimind")

# --- FastAPI app ---

app = FastAPI(title="OmniMind API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Global Qdrant client ---
qdrant = create_qdrant_client()

# Ensure collection exists (also handles case where startup event hasn't fired)
ensure_collection(qdrant)


@app.on_event("startup")
async def startup():
    logger.info("OmniMind starting up...")
    init_db()
    ensure_collection(qdrant)
    logger.info("OmniMind ready")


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
    upsert_vector(qdrant, memory_id, vector, user_id)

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

    search_result = search_vectors(qdrant, query_vector, user_id, top_k=10)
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

    delete_vector(qdrant, memory_id)

    return {"status": "deleted", "id": memory_id}
