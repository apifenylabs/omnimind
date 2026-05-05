"""OmniMind — Embedding service.

In dev mode, uses a simple deterministic hash-based embedding for testing.
In prod mode with sentence-transformers installed, uses all-MiniLM-L6-v2.

This allows the backend to start cleanly in constrained environments
while supporting the full model stack on deployment (Fly.io).
"""

import hashlib
import struct
import asyncio
import logging
from typing import Optional
from concurrent.futures import ThreadPoolExecutor

from .config import EMBEDDING_DIM

logger = logging.getLogger("omnimind.embeddings")

_executor = ThreadPoolExecutor(max_workers=1)
_model = None
_use_full_model = False


def _has_sentence_transformers() -> bool:
    """Check if sentence-transformers is importable."""
    try:
        import sentence_transformers  # noqa: F401
        return True
    except ImportError:
        return False


def _load_full_model():
    """Load all-MiniLM-L6-v2 sentence transformer."""
    global _model, _use_full_model
    if not _has_sentence_transformers():
        logger.warning(
            "sentence-transformers not installed. Using hash-based fallback embeddings. "
            "Install with: pip install sentence-transformers"
        )
        _use_full_model = False
        return

    from sentence_transformers import SentenceTransformer  # noqa: PLC0415
    _use_full_model = True
    _model = SentenceTransformer(EMBEDDING_MODEL)
    logger.info("Loaded embedding model: %s (384 dims)", EMBEDDING_MODEL)


def _hash_embed(text: str, dims: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic hash-based embedding for dev/testing.

    Produces a pseudo-random normalized vector of the specified dimension.
    NOT suitable for semantic search — use only when sentence-transformers
    is unavailable.
    """
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    vals = []
    for i in range(dims):
        h = hashlib.sha256(seed + struct.pack("<I", i)).digest()
        val = struct.unpack("<I", h[:4])[0] / 2**32
        vals.append(val)
    # Normalize
    mag = sum(v * v for v in vals) ** 0.5
    if mag > 0:
        vals = [v / mag for v in vals]
    return vals


def _sync_encode(texts: list[str]) -> list[list[float]]:
    """Synchronous embedding call (runs in executor)."""
    global _model
    if _model is None:
        _load_full_model()

    if _use_full_model and _model is not None:
        embeddings = _model.encode(texts, normalize_embeddings=True)
        return embeddings.tolist()
    else:
        return [_hash_embed(t) for t in texts]


async def embed_text(text: str) -> list[float]:
    """Generate 384-dim embedding for a single text string."""
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(_executor, _sync_encode, [text])
    return result[0]


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Generate 384-dim embeddings for multiple texts in batch."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_executor, _sync_encode, texts)
