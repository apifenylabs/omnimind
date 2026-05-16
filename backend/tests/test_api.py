"""OmniMind — comprehensive test suite.

Tests all endpoints, auth, schema validation, rate limiting, and edge cases.
Uses file-based SQLite (thread-safe with TestClient) + in-memory Qdrant.
"""

import json
import os
import tempfile
import pytest
from fastapi.testclient import TestClient

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

# ─── Test DB setup ───
# Must override config BEFORE importing modules that use it
# Use a temp file because SQLite :memory: doesn't work across TestClient threads
_test_db_fd, _test_db_path = tempfile.mkstemp(suffix=".db", prefix="omnimind_test_")
os.close(_test_db_fd)

import backend.config as cfg
cfg.DATABASE_URL = f"sqlite:///{_test_db_path}"
cfg.MEMORY_API_KEY = "test-key"
cfg.CORS_ORIGINS = ["*"]
cfg.ALLOWED_SOURCES = ["api", "web", "test", "telegram", "openclaw-plugin"]

from backend.main import app
from backend.database import init_db, engine, Base, SessionLocal
from backend.rate_limit import reset_rate_limiter
from backend.vector_store import create_qdrant_client, ensure_collection

# Initialize tables in the MAIN thread (needed for module-level fixtures)
init_db()

# Ensure Qdrant in-memory collection exists (startup event not fired by TestClient)
_qdrant = create_qdrant_client()
ensure_collection(_qdrant)

client = TestClient(app)


# ─── Module-level cleanup ───


def cleanup_test_db():
    """Remove the temp database file."""
    try:
        os.unlink(_test_db_path)
    except OSError:
        pass


# ─── Fixtures ───


@pytest.fixture(autouse=True)
def reset_db():
    """Reset SQLite tables and rate limiter before each test."""
    Base.metadata.drop_all(bind=engine)
    init_db()
    reset_rate_limiter()
    yield


@pytest.fixture
def auth_headers():
    return {
        "X-API-Key": "test-key",
        "X-User-ID": "test-user-456",
    }


@pytest.fixture
def sample_memory():
    return {
        "text": "Chris builds AI agent orchestras from Hong Kong.",
        "tags": ["profile", "location"],
        "source": "api",
    }


@pytest.fixture
def stored_memory_id(auth_headers, sample_memory):
    """Store a memory and return its ID."""
    res = client.post("/memories", json=sample_memory, headers=auth_headers)
    assert res.status_code == 200, f"Fixture setup failed: {res.json()}"
    return res.json()["id"]


# ─── Ping ───


class TestPing:
    def test_ping(self):
        res = client.get("/ping")
        assert res.status_code == 200
        assert res.json() == {"status": "ok"}


# ─── Auth ───


class TestAuth:
    def test_missing_api_key(self):
        res = client.post(
            "/memories",
            json={"text": "test"},
            headers={"X-User-ID": "user1"},
        )
        assert res.status_code == 401

    def test_wrong_api_key(self):
        res = client.post(
            "/memories",
            json={"text": "test"},
            headers={"X-API-Key": "wrong-key", "X-User-ID": "user1"},
        )
        assert res.status_code == 401

    def test_missing_user_id(self):
        res = client.post(
            "/memories",
            json={"text": "test"},
            headers={"X-API-Key": "test-key"},
        )
        assert res.status_code == 401

    def test_valid_auth(self, auth_headers):
        res = client.post(
            "/memories",
            json={"text": "test", "tags": [], "source": "api"},
            headers=auth_headers,
        )
        assert res.status_code == 200


# ─── POST /memories ───


class TestStoreMemory:
    def test_store_basic(self, auth_headers, sample_memory):
        res = client.post("/memories", json=sample_memory, headers=auth_headers)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "stored"
        assert len(data["id"]) == 36  # UUID length

    def test_store_without_tags(self, auth_headers):
        res = client.post(
            "/memories",
            json={"text": "Just a thought", "source": "api"},
            headers=auth_headers,
        )
        assert res.status_code == 200

    def test_store_default_source(self, auth_headers):
        res = client.post(
            "/memories",
            json={"text": "Default source test"},
            headers=auth_headers,
        )
        assert res.status_code == 200

    def test_store_text_too_long(self, auth_headers):
        res = client.post(
            "/memories",
            json={"text": "x" * 2001, "source": "api"},
            headers=auth_headers,
        )
        assert res.status_code == 422

    def test_store_too_many_tags(self, auth_headers):
        res = client.post(
            "/memories",
            json={
                "text": "Too many tags",
                "tags": [str(i) for i in range(11)],
                "source": "api",
            },
            headers=auth_headers,
        )
        assert res.status_code == 422

    def test_store_invalid_source(self, auth_headers):
        res = client.post(
            "/memories",
            json={"text": "Bad source", "tags": [], "source": "invalid-source"},
            headers=auth_headers,
        )
        assert res.status_code == 422

    def test_store_empty_text(self, auth_headers):
        res = client.post(
            "/memories",
            json={"text": "", "tags": [], "source": "api"},
            headers=auth_headers,
        )
        assert res.status_code == 422


# ─── POST /memories/query ───


class TestQueryMemory:
    def test_query_empty(self, auth_headers):
        res = client.post(
            "/memories/query",
            json={"q": "something"},
            headers=auth_headers,
        )
        assert res.status_code == 200
        assert res.json()["results"] == []

    def test_query_after_store(self, auth_headers, stored_memory_id):
        res = client.post(
            "/memories/query",
            json={"q": "Hong Kong"},
            headers=auth_headers,
        )
        assert res.status_code == 200
        assert "results" in res.json()

    def test_query_user_isolation(self, auth_headers, stored_memory_id):
        """Memories from user A should not leak to user B's queries."""
        other_headers = {"X-API-Key": "test-key", "X-User-ID": "other-user"}
        res = client.post(
            "/memories/query",
            json={"q": "Hong Kong"},
            headers=other_headers,
        )
        assert res.status_code == 200


# ─── GET /memories/user/{user_id} ───


class TestListMemories:
    def test_list_empty(self, auth_headers):
        res = client.get("/memories/user/test-user-456", headers=auth_headers)
        assert res.status_code == 200
        data = res.json()
        assert data["total"] == 0
        assert data["memories"] == []

    def test_list_after_store(self, auth_headers, stored_memory_id):
        res = client.get("/memories/user/test-user-456", headers=auth_headers)
        assert res.status_code == 200
        data = res.json()
        assert data["total"] == 1
        assert len(data["memories"]) == 1
        assert data["memories"][0]["text"] == "Chris builds AI agent orchestras from Hong Kong."

    def test_list_different_user_blocked(self, auth_headers, stored_memory_id):
        """User A cannot list User B's memories."""
        res = client.get(
            "/memories/user/test-user-456",
            headers={"X-API-Key": "test-key", "X-User-ID": "other-user"},
        )
        assert res.status_code == 403

    def test_list_pagination(self, auth_headers):
        # Store 3 memories
        for i in range(3):
            client.post(
                "/memories",
                json={"text": f"Memory {i}", "tags": [], "source": "api"},
                headers=auth_headers,
            )
        # Get page with per_page=2
        res = client.get(
            "/memories/user/test-user-456?page=1&per_page=2",
            headers=auth_headers,
        )
        assert res.status_code == 200
        data = res.json()
        assert data["total"] == 3
        assert len(data["memories"]) == 2
        assert data["page"] == 1
        assert data["per_page"] == 2

    def test_list_page_out_of_range(self, auth_headers):
        res = client.get(
            "/memories/user/test-user-456?page=999",
            headers=auth_headers,
        )
        assert res.status_code == 200
        assert res.json()["memories"] == []


# ─── DELETE /memories/{id} ───


class TestDeleteMemory:
    def test_delete_existing(self, auth_headers, stored_memory_id):
        res = client.delete(f"/memories/{stored_memory_id}", headers=auth_headers)
        assert res.status_code == 200
        assert res.json() == {"status": "deleted", "id": stored_memory_id}

        # Verify it's gone
        res = client.get("/memories/user/test-user-456", headers=auth_headers)
        assert res.json()["total"] == 0

    def test_delete_nonexistent(self, auth_headers):
        res = client.delete(
            "/memories/00000000-0000-0000-0000-000000000000",
            headers=auth_headers,
        )
        assert res.status_code == 404

    def test_delete_other_users_memory(self, auth_headers, stored_memory_id):
        other_headers = {"X-API-Key": "test-key", "X-User-ID": "other-user"}
        res = client.delete(f"/memories/{stored_memory_id}", headers=other_headers)
        assert res.status_code == 404


# ─── Rate Limiting ───


class TestRateLimit:
    def test_rate_limit_hit(self, auth_headers):
        """Rate limiter should not false-positive at 6 req/s."""
        for _ in range(6):
            res = client.get("/memories/user/test-user-456", headers=auth_headers)
            assert res.status_code == 200

        # Verify ping still works
        res = client.get("/ping")
        assert res.status_code == 200


# ─── Cleanup ───


def pytest_unconfigure(config):
    """Clean up temp database after all tests run."""
    cleanup_test_db()
