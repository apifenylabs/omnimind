"""OmniMind — Zero-Knowledge AI Memory API (main entry point).

Endpoints:
  POST   /memories           Store an encrypted memory
  POST   /memories/query     Semantic search over memories
  GET    /memories/user/{id} List user memories (metadata only)
  DELETE /memories/{id}      Delete a memory
  GET    /ping               Health check
  GET    /health             Detailed health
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

from .config import CORS_ORIGINS, ALLOWED_SOURCES, EMBEDDING_DIM
from .database import get_db, init_db, MemoryRecord, EncryptionKeyRecord
from .auth import get_user_id
from .crypto_utils import generate_salt, derive_key, encrypt, decrypt
from .embeddings import embed_text
from .vector_store import create_qdrant_client, ensure_collection, upsert_vector, search_vectors, delete_vector
from .rate_limit import rate_limiter

logger = logging.getLogger("omnimind")

# --- FastAPI app ---

app = FastAPI(title="OmniMind API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Global Qdrant client ---
qdrant = create_qdrant_client()

ALLOWED_SOURCES = {"telegram", "api", "web", "cli", "integration", "openclaw-plugin"}


@app.on_event("startup")
async def startup():
    logger.info("OmniMind starting up...")
    init_db()
    ensure_collection(qdrant)
    logger.info("OmniMind ready")


# --- Schemas ---


class StoreMemoryRequest(BaseModel):
    text: str = Field(..., max_length=2000)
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
        "vector_store": "local" if hasattr(qdrant, "_client") and qdrant._client is None else "remote",
    }


@app.post("/memories", response_model=StoreMemoryResponse)
async def store_memory(
    body: StoreMemoryRequest,
    user_id: str = Depends(authenticated_user),
    db: Session = Depends(get_db),
):
    """Store an encrypted memory with vector embedding.

    Data flow:
    1. Client sends plaintext memory + tags
    2. Validate JWT, extract user_id
    3. Generate 384-dim embedding
    4. Derive AES key from user_id + per-user salt
    5. Encrypt plaintext with AES-256-GCM
    6. Store encrypted blob + IV in PostgreSQL
    7. Store vector + metadata in Qdrant
    8. Discard plaintext from memory
    9. Return {id, status: "stored"}
    """
    # Generate embedding (async safe via executor)
    vector = await embed_text(body.text)

    # Get or create encryption salt for this user
    key_record = db.query(EncryptionKeyRecord).filter(
        EncryptionKeyRecord.user_id == user_id
    ).first()

    if key_record is None:
        salt_data = generate_salt()
        key_record = EncryptionKeyRecord(
            user_id=user_id,
            salt=salt_data,
        )
        db.add(key_record)
        db.commit()
        salt = salt_data
    else:
        salt = key_record.salt

    # Derive AES key. For MVP, password material = user_id.
    # In production this should be derived from the user's actual password during signup.
    aes_key = derive_key(user_id, salt)

    # Encrypt
    encrypted_blob, iv_b64 = encrypt(body.text, aes_key)

    # Store in DB
    memory_id = str(uuid.uuid4())
    record = MemoryRecord(
        id=memory_id,
        user_id=user_id,
        encrypted_blob=encrypted_blob,
        iv=iv_b64,
        tags=json.dumps(body.tags),
        source=body.source,
        created_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.commit()

    # Store vector in Qdrant
    upsert_vector(qdrant, memory_id, vector, user_id)

    # Discard plaintext
    del body.text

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
    3. Fetch encrypted blobs from PostgreSQL
    4. Decrypt using user's derived key
    5. Return [{id, text, tags, score, created_at}, ...]
    """
    query_vector = await embed_text(body.q)

    search_result = search_vectors(qdrant, query_vector, user_id, top_k=10)
    if not search_result:
        return QueryMemoryResponse(results=[])

    # Map Qdrant results
    rid_to_score = {}
    for p in search_result:
        rid_to_score[str(p.id)] = p.score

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

    # Get encryption key
    key_record = db.query(EncryptionKeyRecord).filter(
        EncryptionKeyRecord.user_id == user_id
    ).first()
    if not key_record:
        return QueryMemoryResponse(results=[])

    aes_key = derive_key(user_id, key_record.salt)

    results = []
    for rid, score in rid_to_score.items():
        record = id_map.get(rid)
        if not record:
            continue
        try:
            plaintext = decrypt(record.encrypted_blob, record.iv, aes_key)
            results.append(
                MemoryResponse(
                    id=str(record.id),
                    text=plaintext,
                    tags=json.loads(record.tags) if record.tags else [],
                    source=record.source,
                    score=score,
                    created_at=record.created_at.isoformat() if record.created_at else "",
                )
            )
        except Exception as e:
            logger.error("Decryption failed for memory %s: %s", record.id, e)
            continue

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
    """List all memories for a user (paginated, metadata only).

    Content is not returned — only IDs and metadata.
    Decryption requires a semantic query to regenerate embeddings.
    """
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
                "tags": json.loads(r.tags) if r.tags else [],
                "source": r.source,
                "created_at": r.created_at.isoformat() if r.created_at else "",
                "encrypted": True,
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
    """Delete a memory from both PostgreSQL/SQLite and Qdrant."""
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
