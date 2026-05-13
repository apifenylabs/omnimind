"""
omnimind — Python Client SDK
=============================
AI Memory API client for the OmniMind memory service.

Install: pip install omnimind
Docs:    https://github.com/apifenylabs/omnimind

Quick Start:
    from omnimind import OmniMind

    client = OmniMind(api_key="sk-...", base_url="https://api.omnimind.ai")
    mid = client.store("Chris loves building agent orchestras", user_id="chris-dev")
    results = client.query("what does Chris build?", user_id="chris-dev")
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urljoin

import httpx

logger = logging.getLogger("omnimind")

# ─── Exceptions ───


class OmniMindError(Exception):
    """Base exception for all OmniMind SDK errors."""


class AuthenticationError(OmniMindError):
    """Invalid or missing API key."""


class RateLimitError(OmniMindError):
    """Rate limit exceeded. Wait and retry."""


class ValidationError(OmniMindError):
    """Request validation failed (e.g., text too long, too many tags)."""


class NotFoundError(OmniMindError):
    """Memory not found."""


# ─── Response Models ───


@dataclass
class MemoryResult:
    """A single memory with its metadata."""

    id: str
    text: str
    user_id: str
    tags: list[str]
    source: str
    created_at: str

    @classmethod
    def from_dict(cls, data: dict) -> "MemoryResult":
        return cls(
            id=data["id"],
            text=data["text"],
            user_id=data.get("user_id", ""),
            tags=data.get("tags", []),
            source=data.get("source", "api"),
            created_at=data.get("created_at", ""),
        )


@dataclass
class SearchResult:
    """A search result with relevance score."""

    id: str
    text: str
    score: float
    tags: list[str]
    source: str
    created_at: str

    @classmethod
    def from_dict(cls, data: dict) -> "SearchResult":
        return cls(
            id=data["id"],
            text=data["text"],
            score=data.get("score", 0.0),
            tags=data.get("tags", []),
            source=data.get("source", "api"),
            created_at=data.get("created_at", ""),
        )


@dataclass
class PaginatedMemories:
    """Paginated list of memories."""

    memories: list[MemoryResult]
    total: int
    page: int
    page_size: int


@dataclass
class StoreResponse:
    """Response from storing a memory."""

    id: str
    status: str = "stored"


# ─── Client ───


class OmniMind:
    """OmniMind memory client.

    Usage:
        client = OmniMind(api_key="sk-...", base_url="https://api.omnimind.ai")

        # Store a memory
        memory = client.store("My name is Chris", user_id="chris")
        print(memory.id)

        # Semantic search
        results = client.query("Who are you?", user_id="chris")
        for r in results:
            print(f"  [{r.score:.3f}] {r.text[:60]}")

        # List memories
        page = client.list(user_id="chris", page=1, page_size=20)

        # Delete a memory
        client.delete(memory.id)
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 30.0,
        max_retries: int = 3,
    ):
        self.api_key = api_key or os.environ.get("OMNIMIND_API_KEY", "")
        if not self.api_key:
            raise ValueError(
                "API key required. Pass api_key= or set OMNIMIND_API_KEY env var."
            )

        self.base_url = (
            base_url
            or os.environ.get("OMNIMIND_BASE_URL")
            or "http://localhost:8000"
        ).rstrip("/")

        self.timeout = timeout
        self.max_retries = max_retries

        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout),
            headers={
                "Content-Type": "application/json",
            },
            event_hooks={
                "response": [self._check_response],
            },
        )

    # ─── Public API ───

    def store(
        self,
        text: str,
        user_id: str,
        tags: Optional[list[str]] = None,
        source: str = "sdk",
    ) -> StoreResponse:
        """Store a memory with semantic embedding.

        Args:
            text: Memory content (max 500 chars).
            user_id: Owner of this memory.
            tags: Optional tags for filtering (max 10).
            source: Source identifier (e.g., 'telegram', 'openclaw').

        Returns:
            StoreResponse with the new memory ID.
        """
        data = self._request(
            "POST",
            "/memories",
            json={
                "text": text,
                "tags": tags or [],
                "source": source,
            },
            user_id=user_id,
        )
        return StoreResponse(id=data["id"], status=data.get("status", "stored"))

    def query(
        self,
        q: str,
        user_id: str,
        top_k: int = 5,
        threshold: float = 0.0,
    ) -> list[SearchResult]:
        """Semantic search over user's memories.

        Args:
            q: Natural language query.
            user_id: User whose memories to search.
            top_k: Max results (default 5).
            threshold: Minimum similarity score (0.0 = no filter).

        Returns:
            List of SearchResult ordered by relevance (highest first).
        """
        data = self._request(
            "POST",
            "/memories/query",
            json={
                "q": q,
                "top_k": top_k,
                "threshold": threshold,
            },
            user_id=user_id,
        )
        return [SearchResult.from_dict(r) for r in data.get("results", [])]

    def list(
        self,
        user_id: str,
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedMemories:
        """List user's memories with pagination.

        Args:
            user_id: User whose memories to list.
            page: Page number (1-indexed).
            page_size: Items per page (max 100).

        Returns:
            PaginatedMemories with MemoryResult items.
        """
        data = self._request(
            "GET",
            f"/memories/user/{user_id}",
            params={"page": page, "page_size": page_size},
            user_id=user_id,
        )
        return PaginatedMemories(
            memories=[MemoryResult.from_dict(m) for m in data.get("memories", [])],
            total=data.get("total", 0),
            page=data.get("page", page),
            page_size=data.get("page_size", page_size),
        )

    def delete(self, memory_id: str, user_id: str = "system") -> bool:
        """Delete a memory by ID.

        Args:
            memory_id: UUID of the memory to delete.
            user_id: Owner of the memory (for authorization).

        Returns:
            True if deleted successfully.
        """
        self._request("DELETE", f"/memories/{memory_id}", user_id=user_id)
        return True

    def health(self) -> dict:
        """Check service health.

        Returns:
            Health status dict with component states.
        """
        return self._request("GET", "/health", user_id="system")

    def close(self):
        """Close the underlying HTTP client."""
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    # ─── Internal ───

    def _request(
        self,
        method: str,
        path: str,
        user_id: str = "system",
        json: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> dict:
        """Send an HTTP request with retry logic."""
        headers = {
            "X-API-Key": self.api_key,
            "X-User-ID": user_id,
        }

        last_error = None
        for attempt in range(self.max_retries):
            try:
                response = self._client.request(
                    method=method,
                    url=path,
                    headers=headers,
                    json=json,
                    params=params,
                )
                return response.json()

            except (httpx.TimeoutException, httpx.NetworkError) as e:
                last_error = e
                if attempt < self.max_retries - 1:
                    wait = 2 ** attempt
                    logger.warning(
                        "Request failed (attempt %d/%d): %s. Retrying in %ds...",
                        attempt + 1,
                        self.max_retries,
                        e,
                        wait,
                    )
                    time.sleep(wait)
                else:
                    raise OmniMindError(
                        f"Request failed after {self.max_retries} attempts: {e}"
                    ) from e

    @staticmethod
    def _check_response(response: httpx.Response):
        """Raise typed exceptions for error responses."""
        response.read()  # Ensure streaming body is consumed
        if response.status_code == 200:
            return

        body = response.text
        try:
            detail = response.json().get("detail", body)
        except (json.JSONDecodeError, AttributeError):
            detail = body

        if response.status_code == 401:
            raise AuthenticationError(detail)
        elif response.status_code == 403:
            raise AuthenticationError(f"Access denied: {detail}")
        elif response.status_code == 429:
            raise RateLimitError(detail)
        elif response.status_code == 404:
            raise NotFoundError(detail)
        elif response.status_code == 422:
            raise ValidationError(detail)
        else:
            raise OmniMindError(f"HTTP {response.status_code}: {detail}")


# ─── Quick Test ───


def _self_test():
    """Smoke test against a running local instance."""
    import os

    api_key = os.environ.get("OMNIMIND_API_KEY", "dev-key-change-me")
    base_url = os.environ.get("OMNIMIND_BASE_URL", "http://localhost:8000")

    client = OmniMind(api_key=api_key, base_url=base_url)

    # Health check
    h = client.health()
    assert "status" in h, f"Health check failed: {h}"
    print(f"✅ Health: {h.get('status')}")

    # Store
    resp = client.store(
        "This is a test memory from the Python SDK self-test",
        user_id="sdk-test",
        tags=["test", "sdk"],
        source="integration",
    )
    assert resp.id, f"Store returned no ID: {resp}"
    print(f"✅ Stored: {resp.id}")

    # Search
    results = client.query("test memory sdk", user_id="sdk-test")
    assert len(results) > 0, "No search results"
    print(f"✅ Search: {len(results)} results, top score {results[0].score:.3f}")

    # List
    page = client.list(user_id="sdk-test")
    assert page.total > 0, f"No memories in list: {page}"
    print(f"✅ List: {page.total} memories")

    # Delete
    client.delete(resp.id, user_id="sdk-test")
    print(f"✅ Deleted: {resp.id}")

    client.close()
    print("\n✅ All self-tests passed!")


if __name__ == "__main__":
    _self_test()
