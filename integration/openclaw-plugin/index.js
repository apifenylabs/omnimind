// ─── OmniMind Plugin for OpenClaw ───
//
// Provides `remember`, `recall`, and Felix v0.4 agent tools.
// Uses OpenClaw Plugin SDK (definePluginEntry).
//
// Install: openclaw plugins install ./integration/openclaw-plugin

import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";
import { Type } from "@sinclair/typebox";

const DEFAULT_CONFIG = {
  apiUrl: "http://localhost:8000",
  apiKey: "dev-key-change-me",
  defaultUserId: "openclaw-agent",
};

export default definePluginEntry({
  id: "omnimind",
  name: "OmniMind",
  description: "Persistent AI memory layer with vector search — store and recall memories.",
  register(api) {
    const cfg = { ...DEFAULT_CONFIG, ...api.config };

    api.registerTool({
      name: "remember",
      description:
        "Store a text memory for an AI agent. " +
        "The memory is embedded and stored with vector search for later recall. " +
        "Text max 2000 characters, max 10 tags.",
      parameters: Type.Object({
        text: Type.String({
          description: "The memory text to store (max 2000 chars)",
          maxLength: 2000,
        }),
        tags: Type.Optional(
          Type.Array(Type.String({ maxLength: 50 }), {
            maxItems: 10,
            description: "Optional tags for categorization",
          })
        ),
        source: Type.Optional(
          Type.String({
            enum: ["telegram", "api", "web", "cli", "integration", "openclaw-plugin"],
            description: "Source of the memory",
            default: "openclaw-plugin",
          })
        ),
        userId: Type.Optional(
          Type.String({
            description: "Override the default user ID",
          })
        ),
      }),
      async execute(_id, params) {
        const userId = params.userId || cfg.defaultUserId;
        const url = `${cfg.apiUrl}/memories`;
        try {
          const res = await fetch(url, {
            method: "POST",
            headers: {
              "X-API-Key": cfg.apiKey,
              "X-User-ID": userId,
              "Content-Type": "application/json",
            },
            body: JSON.stringify({
              text: params.text,
              tags: params.tags || [],
              source: params.source || "openclaw-plugin",
            }),
          });
          const data = await res.json();
          if (!res.ok) {
            const detail = data?.detail?.[0]?.msg || data?.detail || res.statusText;
            throw new Error(`OmniMind remember failed: ${detail}`);
          }
          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  success: true,
                  memoryId: data.id,
                  status: data.status,
                }),
              },
            ],
          };
        } catch (err) {
          throw new Error(`OmniMind remember failed: ${err.message}`);
        }
      },
    });

    api.registerTool({
      name: "recall",
      description:
        "Semantic search over stored memories. " +
        "Returns up to 10 results ranked by relevance score. " +
        "Use this when an agent needs to remember something context-relevant.",
      parameters: Type.Object({
        query: Type.String({
          description: "The search query (natural language, max 2000 chars)",
          maxLength: 2000,
        }),
        userId: Type.Optional(
          Type.String({
            description: "Override the default user ID",
          })
        ),
      }),
      async execute(_id, params) {
        const userId = params.userId || cfg.defaultUserId;
        const url = `${cfg.apiUrl}/memories/query`;
        try {
          const res = await fetch(url, {
            method: "POST",
            headers: {
              "X-API-Key": cfg.apiKey,
              "X-User-ID": userId,
              "Content-Type": "application/json",
            },
            body: JSON.stringify({ q: params.query }),
          });
          const data = await res.json();
          if (!res.ok) {
            const detail = data?.detail?.[0]?.msg || data?.detail || res.statusText;
            throw new Error(`OmniMind recall failed: ${detail}`);
          }
          const results = data.results || [];
          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  success: true,
                  results,
                  count: results.length,
                }),
              },
            ],
          };
        } catch (err) {
          throw new Error(`OmniMind recall failed: ${err.message}`);
        }
      },
    });

    // ────────────── Felix Tools (v0.4) ──────────────

    api.registerTool({
      name: "felix_ensure_life",
      description:
        "Felix Layer 1: Ensure the PARA life structure (~/life/ folders, " +
        "README.md, consolidation-log.md) exists. Call on first setup.",
      parameters: Type.Object({}),
      async execute() {
        try {
          const res = await fetch(`${cfg.apiUrl}/felix/life`, {
            method: "POST",
            headers: { "X-API-Key": cfg.apiKey, "X-User-ID": cfg.defaultUserId },
          });
          const data = await res.json();
          return { content: [{ type: "text", text: JSON.stringify(data, null, 2) }] };
        } catch (err) {
          throw new Error(`felix_ensure_life failed: ${err.message}`);
        }
      },
    });

    api.registerTool({
      name: "felix_daily_note",
      description:
        "Felix Layer 2: Read or append to today's daily note. " +
        "Use {action:'read'} for today's note, or pass {action:'append', section, content}.",
      parameters: Type.Object({
        action: Type.Optional(Type.String({ enum: ["read", "append"] })),
        section: Type.Optional(Type.String()),
        content: Type.Optional(Type.String()),
      }),
      async execute(_id, params) {
        try {
          if (params.action === "append" && params.section && params.content) {
            const res = await fetch(`${cfg.apiUrl}/felix/life/daily/append`, {
              method: "POST",
              headers: {
                "X-API-Key": cfg.apiKey,
                "X-User-ID": cfg.defaultUserId,
                "Content-Type": "application/json",
              },
              body: JSON.stringify({ section: params.section, content: params.content }),
            });
            const data = await res.json();
            return { content: [{ type: "text", text: JSON.stringify(data, null, 2) }] };
          }
          const res = await fetch(`${cfg.apiUrl}/felix/life/daily`, {
            headers: { "X-API-Key": cfg.apiKey, "X-User-ID": cfg.defaultUserId },
          });
          const data = await res.json();
          return { content: [{ type: "text", text: JSON.stringify(data, null, 2) }] };
        } catch (err) {
          throw new Error(`felix_daily_note failed: ${err.message}`);
        }
      },
    });

    api.registerTool({
      name: "felix_consolidate",
      description:
        "Felix Layer 3-4: Run Memify nightly consolidation. " +
        "Extracts tacit knowledge from daily notes, writes consolidation log, compresses old notes. " +
        "Use as a cron job at 23:00.",
      parameters: Type.Object({}),
      async execute() {
        try {
          const res = await fetch(`${cfg.apiUrl}/felix/consolidate`, {
            method: "POST",
            headers: { "X-API-Key": cfg.apiKey, "X-User-ID": cfg.defaultUserId },
          });
          const data = await res.json();
          return { content: [{ type: "text", text: JSON.stringify(data, null, 2) }] };
        } catch (err) {
          throw new Error(`felix_consolidate failed: ${err.message}`);
        }
      },
    });

    api.registerTool({
      name: "felix_ceo_beat",
      description:
        "Felix Layer 5: Run CEO heartbeat. " +
        "Generates reverse-prompt tasks, checks RAM, manages concurrency. " +
        "Returns tasks_generated array and system status.",
      parameters: Type.Object({}),
      async execute() {
        try {
          const res = await fetch(`${cfg.apiUrl}/felix/ceo/beat`, {
            headers: { "X-API-Key": cfg.apiKey, "X-User-ID": cfg.defaultUserId },
          });
          const data = await res.json();
          return { content: [{ type: "text", text: JSON.stringify(data, null, 2) }] };
        } catch (err) {
          throw new Error(`felix_ceo_beat failed: ${err.message}`);
        }
      },
    });
  },
});
