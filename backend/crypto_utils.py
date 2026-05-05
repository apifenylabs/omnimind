"""OmniMind — AES-256-GCM encryption layer.

Key derivation uses Scrypt (hardened against GPU/ASIC) with a per-user salt,
stored in the encryption_keys table. The salt is generated on user signup.

For MVP, the key material is derived from the user's password hash on the server
side. This is "practical zero-knowledge" — the server handles encryption but never
stores plaintext after processing. True client-side encryption is Phase 2.
"""

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .config import (
    AES_KEY_LENGTH,
    GCM_NONCE_LENGTH,
    SCRYPT_COST,
    SCRYPT_BLOCK_SIZE,
    SCRYPT_PARALLEL,
)


def generate_salt() -> bytes:
    """Generate a random salt for key derivation."""
    return os.urandom(32)


def derive_key(password_hash: str, salt: bytes) -> bytes:
    """Derive an AES-256 key using Scrypt.

    Args:
        password_hash: The user's Supabase auth password hash (or derived material).
        salt: Per-user random salt from encryption_keys table.

    Returns:
        32-byte AES-256 key.
    """
    kdf = Scrypt(
        salt=salt,
        length=AES_KEY_LENGTH,
        n=SCRYPT_COST,
        r=SCRYPT_BLOCK_SIZE,
        p=SCRYPT_PARALLEL,
    )
    return kdf.derive(password_hash.encode("utf-8"))


def encrypt(plaintext: str, key: bytes) -> tuple[str, str]:
    """Encrypt plaintext with AES-256-GCM.

    Returns:
        (base64_ciphertext, base64_nonce)
    """
    nonce = os.urandom(GCM_NONCE_LENGTH)
    aesgcm = AESGCM(key)
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    return base64.b64encode(ciphertext).decode(), base64.b64encode(nonce).decode()


def decrypt(ciphertext_b64: str, nonce_b64: str, key: bytes) -> str:
    """Decrypt AES-256-GCM ciphertext.

    Returns:
        Decrypted plaintext string.
    """
    ciphertext = base64.b64decode(ciphertext_b64)
    nonce = base64.b64decode(nonce_b64)
    aesgcm = AESGCM(key)
    plaintext = aesgcm.decrypt(nonce, ciphertext, None)
    return plaintext.decode("utf-8")
