"""OmniMind — Auth middleware (Phase 1 + Phase 2).

Phase 1 (default): Static MEMORY_API_KEY + X-User-ID header.
Phase 2 (optional): Supabase JWT verification via Authorization: Bearer <token>.

Phase 2 activates automatically when SUPABASE_JWT_SECRET is set and
Authorization header is present.
"""

from typing import Optional

from fastapi import Header, HTTPException, Request, Depends
from .config import MEMORY_API_KEY, SUPABASE_JWT_SECRET

# ─── JWT Verification (Phase 2) ───

try:
    import jwt as pyjwt
    _JWT_AVAILABLE = True
except ImportError:
    _JWT_AVAILABLE = False


def _decode_supabase_jwt(token: str) -> dict:
    """Decode and verify a Supabase JWT token."""
    if not _JWT_AVAILABLE:
        raise HTTPException(
            status_code=500,
            detail="JWT auth requires PyJWT: pip install pyjwt",
        )
    if not SUPABASE_JWT_SECRET:
        raise HTTPException(
            status_code=500,
            detail="JWT auth requires SUPABASE_JWT_SECRET to be set",
        )

    try:
        payload = pyjwt.decode(
            token,
            SUPABASE_JWT_SECRET,
            algorithms=["HS256"],
            audience="authenticated",
            options={
                "require": ["sub", "exp", "iat"],
                "verify_exp": True,
            },
        )
        return payload
    except pyjwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="JWT token expired")
    except pyjwt.InvalidTokenError as e:
        raise HTTPException(status_code=401, detail=f"Invalid JWT token: {e}")


# ─── Phase 1: Static API Key Auth ───


async def get_user_id(
    x_api_key: Optional[str] = Header(None),
    x_user_id: Optional[str] = Header(None),
) -> str:
    """Phase 1: Static API key + X-User-ID header."""
    if not x_api_key or x_api_key != MEMORY_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")
    if not x_user_id:
        raise HTTPException(status_code=401, detail="X-User-ID header required")
    return x_user_id


# ─── Phase 2: Dual Auth (JWT or API Key) ───


async def get_user_id_dual(
    request: Request,
    x_api_key: Optional[str] = Header(None),
    x_user_id: Optional[str] = Header(None),
) -> str:
    """Phase 2: Try JWT first, fall back to API key.

    JWT activation:
    - Set SUPABASE_JWT_SECRET in env
    - Client sends Authorization: Bearer <supabase-jwt>
    - JWT 'sub' claim becomes user_id

    API key fallback:
    - X-API-Key + X-User-ID headers (same as Phase 1)
    """
    # Attempt JWT auth if Authorization header present
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("Bearer "):
        if not SUPABASE_JWT_SECRET:
            raise HTTPException(
                status_code=500,
                detail="JWT auth requires SUPABASE_JWT_SECRET to be set",
            )
        token = authorization.removeprefix("Bearer ").strip()
        payload = _decode_supabase_jwt(token)
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(
                status_code=401,
                detail="JWT token missing 'sub' claim (user ID)",
            )
        return user_id

    # Fall back to API key auth
    if not x_api_key or x_api_key != MEMORY_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")
    if not x_user_id:
        raise HTTPException(status_code=401, detail="X-User-ID header required")
    return x_user_id


# ─── Selector ───


def get_user_id_middleware():
    """Return the appropriate auth middleware.

    Phase 1 (default): API key header auth.
    Phase 2 (when SUPABASE_JWT_SECRET set): JWT + API key dual auth.
    """
    if SUPABASE_JWT_SECRET:
        return get_user_id_dual
    return get_user_id


# ─── Backward Compatible Alias ───

# By default, export Phase 1 auth. The dual auth is available as get_user_id_dual.
# In main.py, replace:
#   Depends(get_user_id)  →  Depends(get_user_id_middleware())
# to use dual auth when configured.
