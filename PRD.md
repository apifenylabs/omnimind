# OmniMind — Product Requirements Document (PRD)

> **Status:** v0.2.0 | **Phase:** Active Development  
> **Target:** Production-ready memory platform → Agent Orchestra data backbone  
> **Valuation Thesis:** Scalable AI infrastructure with clear exit multiple (10-50x ARR)

---

## 1. Executive Summary

OmniMind is a **zero-knowledge AI memory API** that provides persistent, searchable memory for AI agents and applications. It stores text memories with vector embeddings, enabling semantic recall across sessions — turning LLMs from stateless chatbots into agents that learn over time.

**Current state:** Phase 1 MVP complete — FastAPI backend, Qdrant vector search, React dashboard, OpenClaw plugin. 24/24 tests passing. Git repo ready.

**Next phase:** Production deployment with Zero-Knowledge encryption (AES-256-GCM), Supabase JWT auth, multi-tenant isolation, and 99.9% uptime SLA.

---

## 2. The Problem

- **AI agents have no memory between sessions.** Every conversation starts from zero.
- **Existing solutions are heavyweight.** LangChain memory is over-engineered. Pinecone costs scale linearly. Redis is too low-level.
- **No Asia-focused option exists.** All memory backends are US/EU-hosted with latency penalties for Asian users.
- **No open standard for agent memory.** Every framework reinvents the wheel.

---

## 3. The Solution

OmniMind is a **drop-in memory layer** for any AI application:

- **One API call to remember.** `POST /memories` → embedding generated, vector stored, text persisted.
- **One API call to recall.** `POST /memories/query` → semantic search returns top-10 ranked results.
- **Zero-knowledge by design.** Phase 2 encrypts all data at rest; the server never sees plaintext.
- **Multi-tenant.** Every user_id is a fully isolated namespace.
- **Framework-agnostic.** Works with any LLM, any framework, any language (HTTP API).

### Use Cases

| Use Case | Description | Revenue Potential |
|----------|-------------|-------------------|
| Agent persistent memory | Recall prior context across agent sessions | Core SaaS ($0.001/req) |
| User preference layer | Learn and adapt to user over time | Premium add-on ($5/user/mo) |
| AI chatbot history | Structured, searchable conversation memory | Enterprise ($99/mo) |
| Directory curation data | Store ranking signals, user saves, reviews | Internal (cross-pillar) |
| OpenClaw plugin ecosystem | Agent squad shared memory | Platform fee |

---

## 4. Business Model

### Tiers

| Tier | Price | Limits | Target |
|------|-------|--------|--------|
| **Free** | $0 | 1K memories, 1 user, 10 req/s | Hobbyists, testing |
| **Pro** | $19/mo | 100K memories, 5 users, 100 req/s | Indie devs, small teams |
| **Team** | $99/mo | 1M memories, 25 users, 500 req/s | Startups, agencies |
| **Enterprise** | Custom | Unlimited, SSO, SLA, dedicated infra | Companies, platforms |

### Revenue Projection (Conservative)

| Milestone | Users | Pro | Team | MRR |
|-----------|-------|-----|------|-----|
| Launch + 1mo | 50 | 10 | 2 | $388 |
| Month 3 | 200 | 40 | 8 | $1,552 |
| Month 6 | 500 | 100 | 20 | $3,880 |
| Month 12 | 2,000 | 350 | 80 | $14,650 |

### Unit Economics

- **Cost per memory:** ~$0.00002 (embedding + storage + query)
- **Margin at Pro tier:** >95%
- **CAC (organic):** $0 (developer docs, viral agent loops)
- **CAC (paid):** $5 (target: 30-day payback)

---

## 5. User Flows

### A. Agent Memory Flow (Primary)

```
Agent Session Start
  → Agent calls recall("What do I know about this user?")
  → OmniMind returns top-10 semantic matches
  → Agent injects context into prompt
  → Agent interacts with user
  → After response, agent calls remember("New fact learned")
  → OmniMind stores + embeds
```

### B. Developer Onboarding

```
1. Developer discovers OmniMind (GitHub / docs / word of mouth)
2. `pip install omnimind-client` or `POST /ping`
3. Gets API key from dashboard
4. Reads quickstart (5 lines of code)
5. First memory stored in < 2 minutes
```

### C. Dashboard Management

```
Developer logs into dashboard
  → Overview: total memories, queries, active users
  → Search: semantic search across all memories
  → Manage: delete, tag, export memories
  → Settings: API keys, rate limits, billing
```

---

## 6. Technical Architecture

### Stack

| Layer | Technology | Justification |
|-------|-----------|---------------|
| API Framework | FastAPI + Python 3.12 | Async-first, auto-OpenAPI, Pydantic validation |
| Vector DB | Qdrant | Fastest ANN search, Docker-native, 384-dim Cosine |
| Relational DB | PostgreSQL 15 (prod) / SQLite (dev) | Mature, Supabase-managed, JSON support |
| Embeddings | sentence-transformers (all-MiniLM-L6-v2) | Lightweight (384-dim), local, no API call |
| Auth (Phase 1) | Static API key | Simple, fast, no external dependency |
| Auth (Phase 2) | Supabase JWT | User management + RLS integration |
| Encryption (Phase 2) | AES-256-GCM | ZK standard, performant in Python |
| Frontend | React + Vite + Tailwind v4 | Modern, fast dev loop, auto-type generation |
| Deployment | Docker Compose / Fly.io | Reproducible, minimal ops |
| Plugin | OpenClaw SDK | Native agent integration |

### Data Flow

```
                     ┌──────────────┐
                     │   Client /   │
                     │   Agent      │
                     └──────┬───────┘
                            │
                     POST /memories
                            │
                     ┌──────▼───────┐
                     │  FastAPI     │
                     │  Auth Check  │
                     └──────┬───────┘
                            │
              ┌─────────────┼─────────────┐
              │             │             │
        ┌─────▼─────┐ ┌────▼────┐ ┌──────▼─────┐
        │  Validate  │ │ Embed   │ │ Store in   │
        │  & Sanitize│ │ Text    │ │ PostgreSQL │
        └─────┬─────┘ └────┬────┘ └──────┬─────┘
              │             │             │
              └──────┬──────┘             │
                     │                    │
              ┌──────▼──────┐             │
              │ Upsert to   │◄────────────┘
              │ Qdrant      │
              │ (vector+id) │
              └─────────────┘
```

### Security Architecture (Phase 2)

```
Client Request
  │
  ├─ Bearer JWT (Supabase Auth)
  │   └─ Decoded → user_id (validated server-side)
  │
  ├─ Rate Limit (10 req/s per user_id, token bucket)
  │
  ├─ Input Validation (Pydantic schemas, max lengths, allowed sources)
  │
  ├─ Encryption Layer
  │   ├─ Derive key from user_secret + server_salt (HKDF)
  │   ├─ AES-256-GCM encrypt `text`
  │   ├─ Store {encrypted_blob, iv, auth_tag}
  │   └─ Plaintext never written to DB
  │
  └─ PostgreSQL + Qdrant (encrypted at rest)
```

---

## 7. Milestones & Timeline

| Phase | Goal | Features | Timeline | Revenue |
|-------|------|----------|----------|---------|
| **P0** | 🟢 Done | API, Qdrant, dashboard, plugin, 24 tests | ✅ Complete | $0 |
| **P1** | Deploy to prod | Supabase schema, Fly.io, docs, billing | **Week 1** | $0 |
| **P2** | Privacy foundation | AES-256-GCM encryption ✅, Supabase JWT | Week 2-3 | $0 |
| **P3** | First users | Dev docs, examples, Product Hunt launch | Week 4 | $0 |
| **P4** | Revenue | Stripe billing, Pro/Team tiers, billing portal | Week 5-6 | $388/mo target |
| **P5** | Scale | Multi-region, 99.9% SLA, audit logging | Month 3 | $1,552/mo |
| **P6** | Platform | Agent squad integration, cross-pillar data mesh | Month 4-6 | $3,880/mo |

---

## 8. Success Metrics (KPIs)

### Product Metrics
- **Memories stored:** 100K by month 3
- **Queries executed:** 1M/mo by month 6
- **P99 latency:** <100ms for query, <50ms for store
- **Uptime:** 99.9% (Phase 2+)

### Business Metrics
- **MRR:** $388 by end of month 1, $3,880 by month 6
- **CAC:** $0 (organic), <$5 (paid)
- **LTV/CAC:** >20:1 target
- **Churn:** <5% monthly (target <3%)

### Quality Metrics
- **Test coverage:** >90%
- **Security audit score:** 10/10 (no secrets in code, no injection paths, strict input validation)
- **API response errors:** <0.1% 5xx

---

## 9. Competitive Landscape

| Competitor | Type | Price | Weakness | OmniMind Advantage |
|------------|------|-------|----------|--------------------|
| **Pinecone** | Vector DB only | $70/mo (serverless) | No app memory layer, expensive | Full API, cheaper, simpler |
| **LangChain Memory** | Framework | Free (OSS) | Over-engineered, slow | One HTTP API call |
| **Redis** | Cache | $15/mo | No vectors, no semantic search | Semantic search built-in |
| **Supabase pgvector** | Extension | Free | No embedding generation, no client | Embeddings auto-generated |
| **Mem0** | Memory API | $5/mo | Early stage, limited docs | Battle-tested, 24 tests, plugin |
| **CrewAI Memory** | Framework | Free (OSS) | Crew-only, not standalone | Framework-agnostic |

**OmniMind's moat:**
1. Agent-first API design (not a general-purpose vector DB)
2. Zero-knowledge encryption (Phase 2) — unique in market
3. Native OpenClaw plugin — ready for agent orchestra ecosystem
4. Asia-first deployment option (Hong Kong / Singapore)

---

## 10. Risk Matrix

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| Low adoption / no users | Medium | High | Build-in-public, Product Hunt launch, free tier |
| Encryption slows performance | Low | Medium | Benchmark Phase 2, cache frequently accessed keys |
| Supabase vendor lock-in | Low | Medium | Abstraction layer (interchangeable SQL backend) |
| Competition copies features | Medium | Medium | Move fast, build moat (plugin ecosystem + platform) |
| Cost overruns (Qdrant server) | Low | Low | Dev mode uses in-memory Qdrant (free) |

---

## 11. Developer Experience (Investment Requirement)

For venture-level credibility, the developer experience must be **exceptional**:

- [x] README with architecture diagram
- [x] Quick start in 5 lines of code
- [x] 24 passing tests with CI-ready output
- [x] OpenAPI auto-generated docs (at `/docs`)
- [ ] Interactive API playground (Swagger UI at `/docs`) — auto-enabled by FastAPI ✅
- [ ] Client SDK (Python + JS) — Phase 2
- [ ] Production Docker Compose file — ✅ DONE
- [ ] Deployment guide (Fly.io / Railway / Render) — needs testing
- [ ] Migration script for Supabase — ✅ DONE (`scripts/migrate.py`)
- [ ] Structured logging with JSON output — ✅ DONE
- [ ] Security audit checklist — Phase 2
- [ ] Performance benchmarks — Phase 2
- [ ] Example apps (chatbot, agent, directory) — Phase 2

---

## 12. The $1B Thesis

OmniMind is not just a memory API. It is:

1. **The data backbone** for all Alpha Orchestras directories (Family Travel, EV, Luxury — shared user preferences, cross-sell signals)
2. **The memory layer** for every agent squad (shared context across 3+ agents per directory)
3. **The platform** to sell agent memory-as-a-service to external developers at $19-$999/mo
4. **The moat** that makes switching costs high — once agents store memories in OmniMind, they don't leave
5. **The exit vehicle** — AI infrastructure companies trade at 10-50x ARR. At $2M ARR = $20M-$100M exit.

**Path to $10M ARR:**
- 1,000 Pro users ($19/mo) = $228K/yr
- 500 Team customers ($99/mo) = $594K/yr
- 50 Enterprise customers ($2,000/mo) = $1.2M/yr
- Agent Orchestra licensing ($997/license × 500) = $498K/yr
- **Total: $2.5M ARR in Year 1** → $25M-$125M valuation

---

## Appendices

### A. Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `DEPLOY_MODE` | No | `dev` | `dev` or `prod` |
| `MEMORY_API_KEY` | Yes | `dev-key-change-me` | API key for auth |
| `DATABASE_URL` | No | `sqlite:///omnimind_dev.db` | Connection string |
| `QDRANT_HOST` | No | `localhost` | Qdrant server |
| `QDRANT_PORT` | No | `6333` | Qdrant port |
| `SUPABASE_URL` | Phase 2 | `""` | Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | Phase 2 | `""` | Service role JWT |
| `CORS_ORIGINS` | No | `http://localhost:5173` | Comma-separated |
| `RATE_LIMIT_PER_SEC` | No | `10` | Per user |
| `EMBEDDING_MODEL` | No | `all-MiniLM-L6-v2` | Sentence transformer |

### B. API Endpoints Summary

| Method | Path | Auth | Phase | Description |
|--------|------|------|-------|-------------|
| GET | `/ping` | No | P0 | Health check |
| GET | `/health` | No | P0 | Detailed health |
| POST | `/memories` | Yes | P0 | Store memory |
| POST | `/memories/query` | Yes | P0 | Semantic search |
| GET | `/memories/user/{id}` | Yes | P0 | List user memories |
| DELETE | `/memories/{id}` | Yes | P0 | Delete memory |
| GET | `/api/deploy-schema` | No | P1 | Get SQL schema |
| POST | `/api/encrypt` | Yes | P2 | Encrypt memories |
| POST | `/api/decrypt` | Yes | P2 | Decrypt memories |
| GET | `/api/keys` | Yes | P2 | API key management |

### C. Testing Policy

- Every endpoint must have at minimum: happy path, auth failure, validation failure
- All tests must pass before any push to master
- Rate limit tests must verify correct behavior without false positives
- No test may depend on another test's state (isolated fixtures)

---

*Last updated: May 13, 2026 (Asia/Hong_Kong)*
