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
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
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

# Felix Layer v0.4 embedding dimensions
TACIT_EMBEDDING_DIM = EMBEDDING_DIM
CEO_CONTEXT_WINDOW_DAYS = int(os.getenv("CEO_CONTEXT_WINDOW_DAYS", "14"))

# Embedding model (lightweight fallback available)
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

# Rate limiting
RATE_LIMIT_PER_SEC = int(os.getenv("RATE_LIMIT_PER_SEC", "10"))

# Allowed sources for memories
ALLOWED_SOURCES = {"telegram", "api", "web", "cli", "integration", "openclaw-plugin"}

# Felix Layer (v0.4)
LIFE_DIR = os.getenv("OMNIMIND_LIFE_DIR", os.path.expanduser("~/life"))
ECL_AUTO_RUN = os.getenv("ECL_AUTO_RUN", "true").lower() == "true"
CEO_HEARTBEAT_INTERVAL_SEC = int(os.getenv("CEO_HEARTBEAT_INTERVAL_SEC", "1800"))  # 30 min
