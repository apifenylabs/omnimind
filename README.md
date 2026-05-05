# OmniMind — Zero-Knowledge AI Memory API

A production-ready AI memory service that stores, searches, and retrieves memories with vector embeddings.

> **Phase 1 (MVP)** — Plaintext storage with FastAPI + Qdrant + React dashboard.
> **Phase 2** _(planned)_ — AES-256-GCM encryption with Supabase JWT auth.

## Features

- 🔍 **Semantic memory search** — Qdrant vector DB with `all-MiniLM-L6-v2` embeddings
- 🔐 **API key authentication** — Static key-based auth (Phase 1), Supabase JWT (Phase 2)
- ⚡ **Async-first** — FastAPI async endpoints with thread-safe embedding
- 🐳 **Docker Compose** — One-command production stack (PostgreSQL + Qdrant)
- 📊 **React dashboard** — Full UI for storing, searching, and managing memories
- 🔌 **OpenClaw plugin** — Native plugin for agent memory (remember/recall)
- 📦 **Dual mode** — SQLite (dev) / PostgreSQL (prod), in-memory Qdrant (dev) / server (prod)

## Quick Start (Development)

```bash
# Clone and enter
git clone <your-repo>
cd omnimind

# Set up Python venv
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Configure (optional — defaults work for dev)
cp .env.example .env

# Start the server
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

The server starts with SQLite + in-memory Qdrant. No Docker needed for dev.

## Running Tests

```bash
source venv/bin/activate
pytest -v
```

24 tests covering: ping, auth (missing/wrong/valid key), CRUD operations, schema validation (text length, tags, source), user isolation, pagination, rate limiting.

## Production Deployment

```bash
docker compose -f infra/docker-compose.yml up -d
```

This starts:
- PostgreSQL 15 (port 5432)
- Qdrant vector DB (port 6333)
- Adminer (port 8080, profile: `tools`)

Then run the app with `DEPLOY_MODE=prod`:

```bash
DEPLOY_MODE=prod uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Or use the Dockerfile for containerized backend deployment.

## API Reference

### `GET /ping`
Health check.

```json
{ "status": "ok" }
```

### `GET /health`
Detailed health (DB, Qdrant).

### `POST /memories`
Store a memory. Auth required.

**Headers:**
- `X-API-Key: <your-api-key>` (required)
- `X-User-ID: <user-id>` (required)

**Body:**
```json
{
  "text": "Chris builds AI agent orchestras from Hong Kong.",
  "tags": ["profile", "location"],
  "source": "api"
}
```

**Response:**
```json
{
  "id": "uuid-here",
  "status": "stored"
}
```

### `POST /memories/query`
Semantic search. Auth required.

**Body:**
```json
{
  "q": "Hong Kong"
}
```

**Response:**
```json
{
  "results": [
    {
      "id": "uuid-here",
      "text": "Chris builds AI agent orchestras from Hong Kong.",
      "tags": ["profile", "location"],
      "score": 0.92,
      "created_at": "2025-05-05T12:00:00Z"
    }
  ]
}
```

### `GET /memories/user/{user_id}`
List memories. Auth required. Paginated.

**Query params:** `page=1`, `per_page=20`

**Response:**
```json
{
  "total": 1,
  "memories": [...],
  "page": 1,
  "per_page": 20
}
```

### `DELETE /memories/{id}`
Delete a memory. Auth required. Returns 404 if not found or belongs to different user.

## OpenClaw Plugin

Install the plugin from the `integration/openclaw-plugin/` directory:

```bash
openclaw plugins install ./integration/openclaw-plugin
```

This adds two tools:
- `remember` — Store a memory
- `recall` — Semantic search for memories

## Architecture

```
┌─────────────┐     ┌──────────┐     ┌────────┐
│  React PWA  │────▶│ FastAPI  │────▶│ Qdrant │
│  (port 5173)│     │ (8000)   │     │(6333)  │
└─────────────┘     ├──────────┤     └────────┘
┌─────────────┐     │ SQLite   │
│OpenClaw     │────▶│ /Postgres│
│ Plugin      │     └──────────┘
└─────────────┘
```

## Configuration

| Env Variable | Default | Description |
|-------------|---------|-------------|
| `DEPLOY_MODE` | `dev` | `dev` or `prod` |
| `MEMORY_API_KEY` | `dev-key-change-me` | API key for auth |
| `DATABASE_URL` | `sqlite:///omnimind_dev.db` | `postgresql://...` in prod |
| `QDRANT_HOST` | `localhost` | Qdrant server host |
| `QDRANT_PORT` | `6333` | Qdrant server port |
| `RATE_LIMIT_PER_SEC` | `10` | Requests per second per user |

## Project Structure

```
omnimind/
├── backend/
│   ├── main.py          # FastAPI app + endpoints
│   ├── config.py        # Environment config
│   ├── database.py      # SQLAlchemy models
│   ├── auth.py          # API key / JWT auth
│   ├── embeddings.py    # sentence-transformers wrapper
│   ├── vector_store.py  # Qdrant client wrapper
│   ├── rate_limit.py    # Token bucket limiter
│   └── tests/
│       └── test_api.py  # 24 integration tests
├── frontend/            # React + Vite + Tailwind dashboard
├── infra/
│   └── docker-compose.yml
├── integration/
│   └── openclaw-plugin/ # Native OpenClaw plugin
├── Dockerfile
├── docker-compose.yml
└── README.md
```

## License

MIT
