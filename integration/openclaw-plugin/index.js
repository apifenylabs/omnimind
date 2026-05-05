// ─── OmniMind Plugin for OpenClaw ───
//
// Provides `remember` and `recall` tools to any OpenClaw agent.
// Phase 1: plaintext storage. Phase 2: AES-256-GCM encrypted.
//
// Install: openclaw plugins install ./integration/openclaw-plugin

const axios = require("axios");

let config = {
  apiUrl: "http://localhost:8000",
  apiKey: "dev-key-change-me",
  defaultUserId: "openclaw-agent",
};

module.exports = {
  async init(cfg) {
    config = { ...config, ...cfg };
  },

  tools: [
    {
      name: "remember",
      description:
        "Store a text memory for an AI agent. The memory is embedded and stored with vector search for later recall. Text max 2000 characters, max 10 tags.",
      inputSchema: {
        type: "object",
        properties: {
          text: {
            type: "string",
            description: "The memory text to store (max 2000 chars)",
            maxLength: 2000,
          },
          tags: {
            type: "array",
            items: { type: "string", maxLength: 50 },
            maxItems: 10,
            description: "Optional tags for categorization",
          },
          source: {
            type: "string",
            enum: ["telegram", "api", "web", "cli", "integration", "openclaw-plugin"],
            description: "Source of the memory",
            default: "openclaw-plugin",
          },
          userId: {
            type: "string",
            description: "Override the default user ID",
          },
        },
        required: ["text"],
      },
      handler: async (input, context) => {
        const userId = input.userId || config.defaultUserId;
        try {
          const res = await axios.post(
            `${config.apiUrl}/memories`,
            {
              text: input.text,
              tags: input.tags || [],
              source: input.source || "openclaw-plugin",
            },
            {
              headers: {
                "X-API-Key": config.apiKey,
                "X-User-ID": userId,
                "Content-Type": "application/json",
              },
            }
          );
          return {
            success: true,
            memoryId: res.data.id,
            status: res.data.status,
          };
        } catch (err) {
          const detail =
            err.response?.data?.detail?.[0]?.msg || err.response?.data?.detail || err.message;
          throw new Error(`OmniMind remember failed: ${detail}`);
        }
      },
    },

    {
      name: "recall",
      description:
        "Semantic search over stored memories. Returns up to 10 results ranked by relevance score. Use this when an agent needs to remember something context-relevant.",
      inputSchema: {
        type: "object",
        properties: {
          query: {
            type: "string",
            description: "The search query (natural language, max 2000 chars)",
            maxLength: 2000,
          },
          userId: {
            type: "string",
            description: "Override the default user ID",
          },
        },
        required: ["query"],
      },
      handler: async (input, context) => {
        const userId = input.userId || config.defaultUserId;
        try {
          const res = await axios.post(
            `${config.apiUrl}/memories/query`,
            { q: input.query },
            {
              headers: {
                "X-API-Key": config.apiKey,
                "X-User-ID": userId,
                "Content-Type": "application/json",
              },
            }
          );
          return {
            success: true,
            results: res.data.results || [],
            count: (res.data.results || []).length,
          };
        } catch (err) {
          const detail =
            err.response?.data?.detail?.[0]?.msg || err.response?.data?.detail || err.message;
          throw new Error(`OmniMind recall failed: ${detail}`);
        }
      },
    },
  ],
};
