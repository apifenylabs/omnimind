"""OmniMind — Auth middleware (static API key only for Phase 1 MVP).

Phase 1: Static MEMORY_API_KEY + X-User-ID header.
Phase 2: Supabase JWT + encryption key derivation.
"""

from typing import Optional

from fastapi import Header, HTTPException

from .config import MEMORY_API_KEY


async def get_user_id(
    x_api_key: Optional[str] = Header(None),
    x_user_id: Optional[str] = Header(None),
) -> str:
    """Extract and validate the authenticated user ID.

    Phase 1 MVP: static API key + X-User-ID header.
    """
    if not x_api_key or x_api_key != MEMORY_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")

    if not x_user_id:
        raise HTTPException(status_code=401, detail="X-User-ID header required")

    return x_user_id
