# OmniMind Python SDK

Python client for [OmniMind](https://github.com/apifenylabs/omnimind) — AI Memory API with vector search and zero-knowledge encryption.

## Install

```bash
pip install omnimind
```

## Quick Start

```python
from omnimind import OmniMind

client = OmniMind(
    api_key="sk-your-api-key",
    base_url="https://api.omnimind.ai",
)

# Store a memory
memory = client.store(
    "Chris is building a $1B portfolio of AI-powered directories from Hong Kong",
    user_id="chris-dev",
    tags=["strategy", "vision"],
)
print(f"Stored: {memory.id}")

# Semantic search
results = client.query("What's the business strategy?", user_id="chris-dev")
for r in results:
    print(f"[{r.score:.3f}] {r.text[:80]}")

# List memories
page = client.list(user_id="chris-dev")
print(f"Total memories: {page.total}")
for m in page.memories:
    print(f"  {m.id[:8]}... {m.text[:50]}...")

# Delete
client.delete(memory.id)
```

## API Reference

### `OmniMind(api_key, base_url, timeout=30, max_retries=3)`

| Method | Returns | Description |
|--------|---------|-------------|
| `store(text, user_id, tags, source)` | `StoreResponse` | Store a memory with embedding |
| `query(q, user_id, top_k, threshold)` | `list[SearchResult]` | Semantic search |
| `list(user_id, page, page_size)` | `PaginatedMemories` | List user memories |
| `delete(memory_id)` | `bool` | Delete a memory |
| `health()` | `dict` | Service health check |

## Environment Variables

- `OMNIMIND_API_KEY` — API key (required)
- `OMNIMIND_BASE_URL` — Server URL (default: `http://localhost:8000`)

## Running Self-Test

```bash
# Start a local server first
docker compose up -d

# Run the SDK self-test
OMNIMIND_API_KEY=dev-key-change-me python -m omnimind
```
