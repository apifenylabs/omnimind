# OmniMind Phase 2 — Encryption + Supabase JWT

## Overview

Phase 2 upgrades OmniMind from plaintext storage (Phase 1 MVP) to a zero-knowledge architecture where **no one but the user can read their memories**.

| Aspect | Phase 1 | Phase 2 |
|--------|---------|---------|
| Storage | Plaintext | AES-256-GCM encrypted |
| Auth | Static API key | Supabase JWT |
| Key management | N/A | Scrypt KDF from user password |
| Encryption scope | None | Text + Tags encrypted |

## Architecture

```
User Password ──▶ Scrypt KDF ──▶ AES-256-GCM Key
                                     │
Memory Text ─────▶ Encrypt ─────▶ encrypted_blob + IV
Memory Tags ─────▶ Encrypt ─────▶ encrypted_tags_blob + IV
                                     │
                              Stored in memories table
                              (encrypted column replaces text)
```

## Changes Required

### 1. Auth: API Key → Supabase JWT

**File: `backend/auth.py`**

- Replace `check_api_key()` with JWT verification via `PyJWT`
- Extract `user_id` from JWT `sub` claim instead of `X-User-ID` header
- Validate JWT against Supabase's JWKS endpoint
- Verify `aud`, `iss`, `exp` claims
- Cache JWKS keys with TTL (300s default)
- Support both static API key (backward compat) and JWT

```python
# Pseudocode for auth flow
def verify_supabase_jwt(token: str) -> dict:
    jwks = fetch_jwks(url=SUPABASE_URL + "/.well-known/jwks.json")
    payload = jwt.decode(
        token, jwks, audience="authenticated", 
        algorithms=["RS256"], options={"verify_exp": True}
    )
    return payload  # user_id = payload["sub"]
```

### 2. Encryption: AES-256-GCM

**File: `backend/crypto_utils.py`** (restore from Phase 1 deletions)

- `derive_key(password: str, salt: bytes) -> bytes` — Scrypt (N=2^20, r=8, p=1)
- `encrypt(plaintext: str, key: bytes) -> tuple[bytes, bytes]` — returns (ciphertext, iv)
- `decrypt(ciphertext: bytes, iv: bytes, key: bytes) -> str`
- Each encryption call generates a **random 12-byte IV** (via `os.urandom`)
- No authenticated data (AAD) needed for MVP; can add user_id as AAD later

```python
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def encrypt(plaintext: str, key: bytes) -> tuple[bytes, bytes]:
    aesgcm = AESGCM(key)
    iv = os.urandom(12)
    ct = aesgcm.encrypt(iv, plaintext.encode(), None)
    return ct, iv

def decrypt(ciphertext: bytes, iv: bytes, key: bytes) -> str:
    aesgcm = AESGCM(key)
    plaintext = aesgcm.decrypt(iv, ciphertext, None)
    return plaintext.decode()
```

### 3. Database: New Columns

**File: `backend/database.py`**

Replace `text` and `tags` columns:

| Column | Type | Description |
|--------|------|-------------|
| `id` | String(36) | UUID (unchanged) |
| `user_id` | String(36) | Owner (unchanged) |
| `encrypted_blob` | LargeBinary | AES-256-GCM ciphertext |
| `iv` | LargeBinary(16) | Initialization vector |
| `encrypted_tags_blob` | LargeBinary | Optional, NULL if no tags |
| `tags_iv` | LargeBinary(16) | IV for tags |
| `source` | String(100) | Unencrypted (metadata) |
| `created_at` | DateTime | Unencrypted (metadata) |

**Migration strategy:** Add new columns with `ALTER TABLE`, migrate Phase 1 data lazily (rewrite on read).

### 4. Endpoint Changes

- `POST /memories`: Accept JWT in `Authorization: Bearer <token>`, encrypt `text` + `tags`, store
- `POST /memories/query`: Encrypt query? **No** — Qdrant needs plaintext vectors. The search happens on vectors only (plaintext), then results are decrypted.
- `GET /memories/user/{user_id}`: Decrypt each memory on read, strip `{user_id}` param validation from path (use JWT sub instead)
- `DELETE /memories/{id}`: Unchanged (auth check still applies)

### 5. Key Derivation Endpoint

**New endpoint: `POST /auth/derive-key`**

Allows the frontend to derive the encryption key client-side (recommended) or server-side.

```json
// Request
{
  "password": "user-password",
  "salt": "base64-salt"
}

// Response
{
  "key": "base64-encoded-32-byte-key"
}
```

**Security note:** For maximum zero-knowledge, key derivation should happen client-side in the browser. The server never sees the password. The endpoint above is for the OpenClaw plugin (which can't do browser crypto).

### 6. Vector Store Changes

Qdrant stores vectors in **plaintext** (cannot be encrypted). This means:
- Vector similarity is computed on unencrypted vectors
- An attacker with Qdrant access can see cosine similarity patterns
- But cannot read the original memory text (it's encrypted in SQLite)

**Acceptable risk:** Vectors reveal "this memory is similar to that memory" but not the content. For full zero-knowledge, we'd need FHE (too slow) or local embedding (possible in browser).

### 7. OpenClaw Plugin Changes

The plugin stores the user's encryption key (derived from Supabase password) in its config:

```json
{
  "omnimind_api_url": "...",
  "user_encryption_key": "base64-32-byte-key"
}
```

The plugin encrypts before sending and decrypts after receiving:

```javascript
// Pseudocode
async function remember(text, tags, userId) {
  const encrypted = encrypt(text, this.config.userEncryptionKey);
  await api.post("/memories", { 
    encrypted_blob: encrypted.ciphertext,
    iv: encrypted.iv,
    tags: tags 
  });
}
```

## Implementation Order

1. **Auth (JWT first)**: Replace API key auth with Supabase JWT. Keep backward compat.
2. **Encryption module**: Write `crypto_utils.py` with AES-256-GCM + Scrypt KDF
3. **Database migration**: Add encrypted columns, write migration script
4. **Endpoint updates**: Encrypt on write, decrypt on read
5. **Frontend updates**: Login with Supabase, derive key, encrypt/decrypt in browser
6. **Plugin updates**: Support encrypted payloads
7. **Security audit**: Pen test, key rotation plan, rate limit review

## Security Notes

- **Key rotation**: Not supported in Phase 2. Would require re-encrypting all memories with new key.
- **Password recovery**: Impossible. Lost password = lost memories. Warn users clearly.
- **Scrypt parameters**: N=2^20, r=8, p=1 (~100ms on modern hardware). Can be stored in a config.
- **Salt storage**: Salt is stored alongside the encrypted blob (not secret — prevents rainbow tables).
- **Side channels**: Memory text length is visible via ciphertext length. Consider padding for production.

## Testing Strategy

- Unit tests for encrypt/decrypt round-trip
- Integration tests: store encrypted, query, verify decrypted text matches
- Fixtures: known plaintext → known ciphertext for reproducibility
- Negative tests: wrong key, corrupted IV, truncated ciphertext
- JWT tests: expired token, wrong audience, wrong issuer, malformed signature

## What NOT to Do

- ❌ Don't try to encrypt vectors in Qdrant (not feasible with current tech)
- ❌ Don't roll your own crypto (use `cryptography.hazmat.primitives.ciphers.aead.AESGCM`)
- ❌ Don't store the encryption key in the database (derive from user password)
- ❌ Don't log plaintext memories (log encrypted blobs only)
- ❌ Don't implement password reset (would lose all memories)

## Estimated Effort

- Auth rewrite: 2-3 hours
- Crypto module: 1 hour
- DB migration: 1 hour
- Endpoint updates: 2-3 hours
- Frontend: 3-4 hours
- Plugin: 1-2 hours
- Testing: 2-3 hours
- **Total: ~15 hours** (stretch over 3-4 days)

## Future (Phase 3+)

- Key rotation with re-encryption
- Multi-device key sync (secure enclave / WebAuthn)
- Per-memory sharing (grant read access to specific users)
- Homomorphic encryption for vector search (research topic)
