# OmniMind — OpenClaw Plugin

A native [OpenClaw](https://openclaw.ai) plugin that provides persistent memory to any OpenClaw agent.

## Features

- **`remember`** — Store text memories with tags and source metadata
- **`recall`** — Semantic search over stored memories via vector embeddings
- **User isolation** — Each agent/user has their own isolated memory space
- **Phase 1** — Plaintext storage (encryption coming in Phase 2)

## Installation

```bash
# From the plugin directory
openclaw plugins install ./integration/openclaw-plugin

# Or from Git
openclaw plugins install https://github.com/your-org/omnimind-plugin
```

## Configuration

Configure the plugin in your OpenClaw config or via environment:

| Key | Default | Description |
|-----|---------|-------------|
| `apiUrl` | `http://localhost:8000` | OmniMind server URL |
| `apiKey` | `dev-key-change-me` | API key for auth |
| `defaultUserId` | `openclaw-agent` | Default user ID for memory |

Example `openclaw.yml`:

```yaml
plugins:
  entries:
    omnimind:
      config:
        apiUrl: http://localhost:8000
        apiKey: your-production-key
        defaultUserId: my-agent
```

## Usage

Once installed, any agent in the session can use `remember` and `recall` as native tools:

```
I need to store that Chris works from Hong Kong.

→ Tool call: remember(text="Chris works from Hong Kong", tags=["profile", "location"])
```

```
What do I know about Chris?

→ Tool call: recall(query="Chris Hong Kong")
→ Results: [{ text: "Chris works from Hong Kong", score: 0.92, ... }]
```

## Tool Reference

### `remember`

Store a memory with vector embedding.

**Parameters:**
- `text` (required, max 2000 chars) — The memory content
- `tags` (optional, max 10) — Categorization tags
- `source` (optional, default "openclaw-plugin") — Source identifier
- `userId` (optional) — Override user isolation context

**Returns:** `{ success: true, memoryId: "uuid", status: "stored" }`

### `recall`

Semantic search over stored memories.

**Parameters:**
- `query` (required, max 2000 chars) — Natural language search
- `userId` (optional) — Override user isolation context

**Returns:** `{ success: true, results: [...], count: N }`

## Development

```bash
cd integration/openclaw-plugin

# Test locally
openclaw plugins install .

# Check plugin tools are registered
openclaw tools
```

## Dependencies

- Node.js 18+ (for OpenClaw plugin runtime)
- OmniMind server running (see root README)
- No npm dependencies — uses built-in `axios` from OpenClaw runtime

## License

MIT — part of the OmniMind project.
