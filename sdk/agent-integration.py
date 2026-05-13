"""
OmniMind Plugin for Agent Platforms (OpenClaw, etc.)

This module registers the OmniMind memory service as a tool that
agent runtimes can use to store and query memories.
"""

from __future__ import annotations

import json
import os
from typing import Any, Optional

try:
    from omnimind import OmniMind
except ImportError:
    # Fallback: direct HTTP calls if SDK not installed
    import httpx

    class _OmniMindFallback:
        """Direct HTTP client without SDK dependency."""

        def __init__(self, api_key: str, base_url: str, timeout: float = 30.0):
            self.api_key = api_key
            self.base_url = base_url.rstrip("/")
            self.timeout = timeout

        def store(self, text: str, user_id: str, tags: list[str] | None = None,
                  source: str = "agent") -> dict:
            data = {"text": text, "tags": tags or [], "source": source}
            resp = httpx.post(
                f"{self.base_url}/memories",
                json=data,
                headers={"X-API-Key": self.api_key, "X-User-ID": user_id},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            return resp.json()

        def query(self, q: str, user_id: str, top_k: int = 5,
                  threshold: float = 0.0) -> list[dict]:
            data = {"q": q, "top_k": top_k, "threshold": threshold}
            resp = httpx.post(
                f"{self.base_url}/memories/query",
                json=data,
                headers={"X-API-Key": self.api_key, "X-User-ID": user_id},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            return resp.json().get("results", [])

        def list(self, user_id: str, page: int = 1,
                 page_size: int = 20) -> dict:
            resp = httpx.get(
                f"{self.base_url}/memories/user/{user_id}",
                params={"page": page, "page_size": page_size},
                headers={"X-API-Key": self.api_key, "X-User-ID": user_id},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            return resp.json()

    OmniMind = None  # type: ignore

# ─── Runtime Configuration ───

BASE_URL = os.environ.get(
    "OMNIMIND_BASE_URL",
    os.environ.get("MEMORY_API_URL", "http://localhost:8000"),
)
API_KEY = os.environ.get(
    "OMNIMIND_API_KEY",
    os.environ.get("MEMORY_API_KEY", "dev-key-change-me"),
)

_client: Any = None


def _get_client() -> Any:
    """Get or create the OmniMind client."""
    global _client
    if _client is None:
        if OmniMind is not None:
            _client = OmniMind(api_key=API_KEY, base_url=BASE_URL)
        else:
            _client = _OmniMindFallback(api_key=API_KEY, base_url=BASE_URL)
    return _client


# ─── Tool Definitions ───


def store_memory(text: str, user_id: str, tags: list[str] | None = None,
                 source: str = "agent") -> dict:
    """Store a memory with semantic embedding.

    Args:
        text: Memory content (max 500 chars).
        user_id: Owner of this memory.
        tags: Optional list of tags (max 10).
        source: Source identifier.

    Returns:
        Dict with memory ID and status.
    """
    client = _get_client()
    result = client.store(text, user_id, tags or [], source)
    return {
        "memory_id": result.id if hasattr(result, "id") else result.get("id"),
        "status": "stored",
        "detail": f"Memory stored with ID: {result.id if hasattr(result, 'id') else result.get('id')}",
    }


def search_memories(q: str, user_id: str, top_k: int = 5,
                    threshold: float = 0.0) -> dict:
    """Semantic search over a user's memories.

    Args:
        q: Natural language query.
        user_id: User whose memories to search.
        top_k: Max results (default 5).
        threshold: Minimum similarity score (0.0 = no filter).

    Returns:
        Dict with search results ranked by relevance.
    """
    client = _get_client()
    results = client.query(q, user_id, top_k, threshold)
    formatted = [
        {
            "id": r.id if hasattr(r, "id") else r.get("id"),
            "text": r.text if hasattr(r, "text") else r.get("text"),
            "score": r.score if hasattr(r, "score") else r.get("score", 0.0),
            "tags": r.tags if hasattr(r, "tags") else r.get("tags", []),
            "created_at": (
                r.created_at if hasattr(r, "created_at") else r.get("created_at", "")
            ),
        }
        for r in results
    ]
    return {
        "results": formatted,
        "count": len(formatted),
        "query": q,
    }


def list_memories(user_id: str, page: int = 1, page_size: int = 20) -> dict:
    """List a user's memories with pagination.

    Args:
        user_id: User whose memories to list.
        page: Page number (1-indexed).
        page_size: Items per page (max 100).

    Returns:
        Dict with memories list and total count.
    """
    client = _get_client()
    result = client.list(user_id, page, page_size)
    memories = result.memories if hasattr(result, "memories") else result.get("memories", [])
    total = result.total if hasattr(result, "total") else result.get("total", 0)
    formatted = [
        {
            "id": m.id if hasattr(m, "id") else m.get("id"),
            "text": m.text if hasattr(m, "text") else m.get("text"),
            "tags": m.tags if hasattr(m, "tags") else m.get("tags", []),
            "created_at": (
                m.created_at if hasattr(m, "created_at") else m.get("created_at", "")
            ),
        }
        for m in memories
    ]
    return {
        "memories": formatted,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def delete_memory(memory_id: str, user_id: str = "system") -> dict:
    """Delete a memory by ID.

    Args:
        memory_id: UUID of the memory to delete.
        user_id: Owner of the memory.

    Returns:
        Dict with deletion status.
    """
    client = _get_client()
    client.delete(memory_id, user_id=user_id)
    return {
        "memory_id": memory_id,
        "status": "deleted",
    }


TOOL_MAP = {
    "omnimind_store": store_memory,
    "omnimind_search": search_memories,
    "omnimind_list": list_memories,
    "omnimind_delete": delete_memory,
}
