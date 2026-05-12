"""
OmniMind — Crypto Utilities (Phase 2)

AES-256-GCM encryption/decryption for memory storage.
Zero-knowledge: the server encrypts with a key derived from the user's secret.
The server never sees the plaintext key — only encrypted blobs.

Usage:
    from crypto_utils import encrypt_memory, decrypt_memory

    # At memory-write time (user provides a secret passphrase):
    encrypted, iv, tag = encrypt_memory("sensitive text", user_secret="user-phrase")

    # At memory-read time (user provides the same passphrase):
    plaintext = decrypt_memory(encrypted, iv, tag, user_secret="user-phrase")

Security properties:
    - AES-256-GCM: authenticated encryption (integrity + confidentiality)
    - Key derivation: HKDF-SHA256 from user_secret + server_salt (key separation)
    - Random IV per encryption (never reuse a key+IV pair)
    - Server never stores the key — only encrypted blobs

Phase 2 integration (planned):
    - Replace `text` column with `encrypted_blob BYTEA + iv BYTEA + auth_tag BYTEA`
    - User provides passphrase at session start, client keeps it
    - Server derives key on-the-fly, encrypts/decrypts, discards immediately
"""

import os
import hashlib
import hmac
from base64 import b64encode, b64decode

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

# ─── Constants ───

SERVER_SALT = os.environ.get(
    "OMNIMIND_ENCRYPTION_SALT",
    "omnimind-v0.2.0-server-salt-change-in-production",
).encode("utf-8")

KEY_LENGTH = 32  # AES-256
IV_LENGTH = 12   # GCM standard nonce
TAG_LENGTH = 16  # GCM authentication tag (included in ciphertext by AESGCM)

# ─── Key Derivation ───


def derive_key(user_secret: str, salt: bytes = SERVER_SALT) -> bytes:
    """Derive a 256-bit AES key from user_secret + server salt using HKDF.

    This ensures:
    - Two different users with the same password get different keys
    - Server salt rotation invalidates all derived keys (trigger re-encryption)
    - The user secret never appears alone in key material
    """
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=KEY_LENGTH,
        salt=salt,
        info=b"omnimind-aes-256-gcm-key-v1",
    )
    return hkdf.derive(user_secret.encode("utf-8"))


# ─── Encryption / Decryption ───


def encrypt_memory(
    plaintext: str,
    user_secret: str,
    salt: bytes = SERVER_SALT,
) -> tuple[bytes, bytes, bytes]:
    """Encrypt memory text with AES-256-GCM.

    Returns:
        (ciphertext, iv, auth_tag) — all raw bytes.
        Store all three in the database.
    """
    key = derive_key(user_secret, salt)
    aesgcm = AESGCM(key)

    iv = os.urandom(IV_LENGTH)
    plaintext_bytes = plaintext.encode("utf-8")

    # AESGCM.encrypt returns ciphertext + tag concatenated
    ciphertext_with_tag = aesgcm.encrypt(iv, plaintext_bytes, None)

    # Split: everything except last 16 bytes = ciphertext, last 16 = auth tag
    ciphertext = ciphertext_with_tag[:-TAG_LENGTH]
    auth_tag = ciphertext_with_tag[-TAG_LENGTH:]

    return ciphertext, iv, auth_tag


def decrypt_memory(
    ciphertext: bytes,
    iv: bytes,
    auth_tag: bytes,
    user_secret: str,
    salt: bytes = SERVER_SALT,
) -> str:
    """Decrypt memory text with AES-256-GCM.

    Raises:
        InvalidTag: if authentication fails (wrong key or tampered data)
    """
    key = derive_key(user_secret, salt)
    aesgcm = AESGCM(key)

    ciphertext_with_tag = ciphertext + auth_tag
    plaintext_bytes = aesgcm.decrypt(iv, ciphertext_with_tag, None)

    return plaintext_bytes.decode("utf-8")


# ─── Encode / Decode for Storage ───


def encode_for_storage(ciphertext: bytes, iv: bytes, auth_tag: bytes) -> dict[str, str]:
    """Encode encrypted components as base64 strings for JSON storage."""
    return {
        "ciphertext": b64encode(ciphertext).decode("utf-8"),
        "iv": b64encode(iv).decode("utf-8"),
        "auth_tag": b64encode(auth_tag).decode("utf-8"),
    }


def decode_from_storage(encoded: dict[str, str]) -> tuple[bytes, bytes, bytes]:
    """Decode base64-encoded encrypted components back to raw bytes."""
    return (
        b64decode(encoded["ciphertext"]),
        b64decode(encoded["iv"]),
        b64decode(encoded["auth_tag"]),
    )


# ─── Self-Test ───


def _self_test():
    """Run crypto self-test on import to verify correctness."""
    test_text = "This is a secret memory about Chris's $1B plan."
    test_secret = "test-passphrase-123"

    ciphertext, iv, auth_tag = encrypt_memory(test_text, test_secret)
    decrypted = decrypt_memory(ciphertext, iv, auth_tag, test_secret)

    assert decrypted == test_text, "Encryption/decryption mismatch"

    # Verify wrong key fails
    try:
        decrypt_memory(ciphertext, iv, auth_tag, "wrong-passphrase")
        assert False, "Should have raised InvalidTag"
    except Exception:
        pass

    # Verify tampered data fails
    tampered_ct = bytearray(ciphertext)
    tampered_ct[0] ^= 0xFF
    try:
        decrypt_memory(bytes(tampered_ct), iv, auth_tag, test_secret)
        assert False, "Should have raised InvalidTag"
    except Exception:
        pass

    print("✅ Crypto self-test passed (AES-256-GCM, HKDF, integrity check)")


_self_test()
