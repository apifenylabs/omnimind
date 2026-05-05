"""OmniMind — Configuration.

Supports two modes:
  - DEV: QdrantLocal (in-memory) + SQLite. No Docker needed.
  - PROD: Qdrant server + PostgreSQL. Requires Docker Compose.
"""

import os
from dotenv import load_dotenv

load_dotenv()

DEPLOY_MODE = os.getenv("DEPLOY_MODE", "dev").lower()

# Server
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

# CORS
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")

# Auth
MEMORY_API_KEY = os.getenv("MEMORY_API_KEY", "dev-key-change-me")
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "")

# Database
if DEPLOY_MODE == "prod":
    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        "postgresql://omnimind:omnimind@localhost:5432/omnimind",
    )
else:
    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        "sqlite:///./omnimind_dev.db",
    )

# Qdrant
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "memories")
EMBEDDING_DIM = 384

# Embedding model (lightweight fallback available)
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

# Rate limiting
RATE_LIMIT_PER_SEC = int(os.getenv("RATE_LIMIT_PER_SEC", "10"))

# Encryption
AES_KEY_LENGTH = 32  # AES-256
GCM_NONCE_LENGTH = 12
SCRYPT_COST = 2**14
SCRYPT_BLOCK_SIZE = 8
SCRYPT_PARALLEL = 1

# Allowed sources for memories
ALLOWED_SOURCES = {"telegram", "api", "web", "cli", "integration", "openclaw-plugin"}
