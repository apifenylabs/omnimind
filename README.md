# OmniMind — Felix-Enhanced AI Memory API (v0.4)

A hybrid memory service with semantic search + auto-maintained PARA life structure.

> **v0.4 (Felix Hybrid)** — Adds auto-setup `~/life/` PARA folders, daily notes,
> ECL pipeline for event detection, Memify nightly consolidation (tacit knowledge
> extraction), and CEO proactive heartbeat (reverse-prompt task generation).

## Features

### Core Memory
- 🔍 **Semantic memory search** — Qdrant vector DB with `all-MiniLM-L6-v2` embeddings
- 🔐 **API key authentication** — Static key-based auth (Phase 1), Supabase JWT (Phase 2)
- ⚡ **Async-first** — FastAPI async endpoints with thread-safe embedding
- 🐳 **Docker Compose** — One-command production stack (PostgreSQL + Qdrant)
- 📊 **React dashboard** — Full UI for storing, searching, and managing memories
- 🔌 **OpenClaw plugin** — Native plugin for agent memory (remember/recall + Felix tools)
- 📦 **Dual mode** — SQLite (dev) / PostgreSQL (prod), in-memory Qdrant (dev) / server (prod)

### Felix Hybrid Layer (v0.4)
- 📁 **Layer 1 — PARA Auto-Structure** — Creates `~/life/` with Archives, Areas, Resources, Projects on startup
- 📝 **Layer 2 — Daily Notes** — Automatic daily note creation with Highlights, Decisions, Blockers, Interesting sections
- 🔄 **Layer 3 — ECL Pipeline** — Event Consolidation Learning: watches daily notes, detects events, triggers consolidation
- 🧠 **Layer 4 — Memify Nightly Consolidation** — Extracts tacit knowledge, generates PARA update recommendations, compresses old notes
- 💓 **Layer 5 — CEO Heartbeat** — Reverse-prompt task generation, max-3-session concurrency, RAM monitoring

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

**71 tests** covering:
- **Core API** (24 tests): ping, auth, CRUD, schema validation, user isolation, pagination, rate limiting
- **Felix Layer** (47 tests):
  - Life Layer: PARA structure, daily notes, append/read, consolidation log parsing
  - ECL Pipeline: scanning, event detection, consolidation scheduling
  - Memify Worker: tacit extraction, PARA updates, full consolidation
  - CEO Heartbeat: task generation, RAM check, session concurrency, end-to-end beat
  - API endpoints: all 10 /felix/* endpoints

## Felix Hybrid Architecture

```
~/life/
├── daily/           # Daily markdown notes (YYYY-MM-DD.md)
│   ├── 2026-05-16.md
│   └── 2026-05-17.md
├── Archives/        # Completed projects (PARA)
├── Areas/           # Ongoing responsibilities (PARA)
├── Resources/       # Reference material (PARA)
├── Projects/        # Active projects (PARA)
├── consolidation-log.md  # Memify nightly output
└── README.md        # Life structure guide
```

### Felix API Endpoints

| Endpoint | Description |
|----------|-------------|
| `POST /felix/life` | Ensure PARA structure exists |
| `GET /felix/life/info` | PARA health and stats |
| `GET /felix/life/daily` | Read today's daily note |
| `POST /felix/life/daily/append` | Append to daily note section |
| `GET /felix/life/daily/recent` | List recent daily dates |
| `POST /felix/ecl/run` | Run ECL pipeline |
| `GET /felix/ecl/status` | ECL pipeline status |
| `POST /felix/consolidate` | Run Memify nightly consolidation |
| `GET /felix/consolidation/log` | Latest consolidation entry |
| `GET /felix/ceo/beat` | CEO heartbeat cycle |
| `GET /felix/ceo/status` | CEO session status |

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
| `OMNIMIND_LIFE_DIR` | `~/life` | Felix PARA root directory |
| `ECL_AUTO_RUN` | `true` | Run ECL pipeline on startup |

## Project Structure

```
omnimind/
├── backend/
│   ├── main.py              # FastAPI app + endpoints
│   ├── config.py            # Environment config
│   ├── database.py          # SQLAlchemy models
│   ├── auth.py              # API key / JWT auth
│   ├── embeddings.py        # sentence-transformers wrapper
│   ├── vector_store.py      # Qdrant client wrapper
│   ├── rate_limit.py        # Token bucket limiter
│   ├── life_layer.py        # Felix Layer 1-2: PARA + daily notes
│   ├── ecl_pipeline.py      # Felix Layer 3: ECL pipeline
│   ├── memify_worker.py     # Felix Layer 4: Memify consolidation
│   ├── ceo_heartbeat.py     # Felix Layer 5: CEO heartbeat
│   └── tests/
│       ├── test_api.py      # 24 core integration tests
│       └── test_felix.py    # 47 Felix layer tests
├── frontend/                # React + Vite + Tailwind dashboard
├── infra/
│   └── docker-compose.yml
├── integration/
│   └── openclaw-plugin/     # Native OpenClaw plugin (6 tools)
├── Dockerfile
├── docker-compose.yml
└── README.md
```

## License

MIT
