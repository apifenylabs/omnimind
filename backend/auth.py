"""OmniMind — Auth middleware (Supabase JWT + static API key fallback).

Supports two auth modes:
1. Static API key via X-API-Key header (for local dev)
2. Supabase JWT via Authorization: Bearer <token>

Returns user_id as a string on success, raises 401 on failure.
"""

import os
import time
from typing import Optional

import jwt
import httpx
from fastapi import Header, HTTPException, Request

from .config import SUPABASE_JWT_SECRET, MEMORY_API_KEY, SUPABASE_URL, SUPABASE_ANON_KEY

# Cache supabase JWKS to avoid fetching on every request
_jwks_cache: dict = {"keys": None, "fetched_at": 0}
JWKS_CACHE_TTL = 3600  # 1 hour


async def _fetch_supabase_jwks() -> list[dict]:
    """Fetch Supabase JWKS keys from the auth endpoint."""
    now = time.time()
    if _jwks_cache["keys"] and (now - _jwks_cache["fetched_at"]) < JWKS_CACHE_TTL:
        return _jwks_cache["keys"]

    if not SUPABASE_URL:
        return []

    url = f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"
    async with httpx.AsyncClient() as client:
        resp = await client.get(url, timeout=5)
        resp.raise_for_status()
        data = resp.json()
        keys = data.get("keys", [])
        _jwks_cache["keys"] = keys
        _jwks_cache["fetched_at"] = now
        return keys


def _decode_jwt(token: str) -> Optional[dict]:
    """Decode and validate a Supabase JWT."""
    # Try with known secret first (faster, no network)
    if SUPABASE_JWT_SECRET:
        try:
            payload = jwt.decode(
                token,
                SUPABASE_JWT_SECRET,
                algorithms=["HS256"],
                options={"require": ["sub", "exp"]},
            )
            return payload
        except jwt.PyJWTError:
            pass

    # Fall back to JWKS (RS256)
    jwks_client = jwt.PyJWKClient(
        f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json",
        cache_keys=True,
    )
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256", "HS256"],
            options={"require": ["sub", "exp"]},
        )
        return payload
    except jwt.PyJWTError:
        return None


async def get_user_id(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None),
    x_user_id: Optional[str] = Header(None),
) -> str:
    """Extract and validate the authenticated user ID.

    Priority:
    1. Static X-API-Key + X-User-ID (dev mode)
    2. Supabase JWT in Authorization header
    """
    # Dev mode: static API key
    if x_api_key and x_api_key == MEMORY_API_KEY:
        if x_user_id:
            return x_user_id
        raise HTTPException(status_code=401, detail="X-User-ID header required with API key")

    # Supabase JWT mode
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ")
        payload = _decode_jwt(token)
        if payload:
            # Supabase puts user_id in 'sub' claim
            return payload.get("sub", "")

    raise HTTPException(status_code=401, detail="Invalid or missing authentication")
