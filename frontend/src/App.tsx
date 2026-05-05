import { useState, useEffect, useCallback } from "react";
import axios from "axios";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

// ─── Types ───

interface Memory {
  id: string;
  text: string;
  tags: string[];
  source: string;
  score?: number;
  created_at: string;
}

interface ListMemory {
  id: string;
  text: string;
  tags: string[];
  source: string;
  score?: number;
  created_at: string;
}

const ALLOWED_SOURCES = ["telegram", "api", "web", "cli", "integration", "openclaw-plugin"];

// ─── API helper ───

function api(key: string, uid: string) {
  return axios.create({
    baseURL: API_URL,
    headers: { "X-API-Key": key, "X-User-ID": uid },
  });
}

// ─── Components ───

function AuthSection({
  apiKey,
  userId,
  setApiKey,
  setUserId,
}: {
  apiKey: string;
  userId: string;
  setApiKey: (v: string) => void;
  setUserId: (v: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-3 items-end">
      <label className="flex flex-col gap-1 text-sm">
        API Key
        <input
          className="border rounded-lg px-3 py-2 w-64 font-mono text-sm"
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          placeholder="dev-key-change-me"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        User ID
        <input
          className="border rounded-lg px-3 py-2 w-48 font-mono text-sm"
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          placeholder="test-user-123"
        />
      </label>
    </div>
  );
}

function StoreForm({
  apiKey,
  userId,
  onStored,
}: {
  apiKey: string;
  userId: string;
  onStored: () => void;
}) {
  const [text, setText] = useState("");
  const [tags, setTags] = useState("");
  const [source, setSource] = useState("api");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async () => {
    if (!text.trim()) return;
    setLoading(true);
    setError("");
    try {
      await api(apiKey, userId).post("/memories", {
        text: text.trim(),
        tags: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        source,
      });
      setText("");
      setTags("");
      setSource("api");
      onStored();
    } catch (err: any) {
      setError(err.response?.data?.detail?.[0]?.msg || err.response?.data?.detail || err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-white rounded-xl border p-5 space-y-3">
      <h2 className="font-semibold text-lg">Store Memory</h2>
      <textarea
        className="border rounded-lg px-3 py-2 w-full min-h-[80px] text-sm resize-y"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="What do you want the AI to remember?"
        maxLength={2000}
      />
      <div className="flex flex-wrap gap-3">
        <input
          className="border rounded-lg px-3 py-2 flex-1 min-w-[200px] text-sm"
          value={tags}
          onChange={(e) => setTags(e.target.value)}
          placeholder="Tags (comma-separated)"
        />
        <select
          className="border rounded-lg px-3 py-2 text-sm"
          value={source}
          onChange={(e) => setSource(e.target.value)}
        >
          {ALLOWED_SOURCES.map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
        <button
          className="bg-blue-600 text-white px-5 py-2 rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50"
          onClick={handleSubmit}
          disabled={loading || !text.trim()}
        >
          {loading ? "Storing..." : "Store"}
        </button>
      </div>
      {error && <p className="text-red-600 text-sm">{error}</p>}
    </div>
  );
}

function SearchBar({
  apiKey,
  userId,
  onResults,
}: {
  apiKey: string;
  userId: string;
  onResults: (r: Memory[]) => void;
}) {
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSearch = async () => {
    if (!query.trim()) return;
    setLoading(true);
    try {
      const res = await api(apiKey, userId).post("/memories/query", { q: query.trim() });
      onResults(res.data.results || []);
    } catch {
      onResults([]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-white rounded-xl border p-5 space-y-3">
      <h2 className="font-semibold text-lg">Search Memories</h2>
      <div className="flex gap-3">
        <input
          className="border rounded-lg px-3 py-2 flex-1 text-sm"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search query..."
          onKeyDown={(e) => e.key === "Enter" && handleSearch()}
        />
        <button
          className="bg-emerald-600 text-white px-5 py-2 rounded-lg text-sm font-medium hover:bg-emerald-700 disabled:opacity-50"
          onClick={handleSearch}
          disabled={loading || !query.trim()}
        >
          {loading ? "Searching..." : "Search"}
        </button>
      </div>
    </div>
  );
}

function MemoryList({
  apiKey,
  userId,
  refreshKey,
}: {
  apiKey: string;
  userId: string;
  refreshKey: number;
}) {
  const [memories, setMemories] = useState<ListMemory[]>([]);
  const [searchResults, setSearchResults] = useState<Memory[] | null>(null);

  const fetchMemories = useCallback(async () => {
    if (!userId) return;
    try {
      const res = await api(apiKey, userId).get(`/memories/user/${userId}`);
      setMemories(res.data.memories || []);
    } catch {
      setMemories([]);
    }
  }, [apiKey, userId]);

  useEffect(() => {
    fetchMemories();
  }, [fetchMemories, refreshKey]);

  const handleDelete = async (id: string) => {
    try {
      await api(apiKey, userId).delete(`/memories/${id}`);
      fetchMemories();
      setSearchResults((prev) => (prev ? prev.filter((m) => m.id !== id) : null));
    } catch {
      // ignore
    }
  };

  const displayMemories = searchResults ?? memories;

  return (
    <div className="space-y-3">
      {searchResults !== null && (
        <div className="flex items-center justify-between text-sm text-gray-500">
          <span>Search results ({searchResults.length})</span>
          <button
            className="text-blue-600 hover:underline"
            onClick={() => setSearchResults(null)}
          >
            Clear search
          </button>
        </div>
      )}
      {displayMemories.length === 0 ? (
        <p className="text-gray-400 text-sm text-center py-8">No memories yet.</p>
      ) : (
        displayMemories.map((m) => (
          <div key={m.id} className="bg-white rounded-xl border p-4 space-y-2 relative group">
            {m.score !== undefined && (
              <span className="text-xs text-gray-400 absolute top-3 right-3">
                {(m.score * 100).toFixed(1)}% match
              </span>
            )}
            <p className="text-sm leading-relaxed pr-16">{m.text}</p>
            <div className="flex flex-wrap items-center gap-2 text-xs text-gray-500">
              {m.tags?.map((t) => (
                <span key={t} className="bg-gray-100 rounded-full px-2.5 py-0.5">{t}</span>
              ))}
              <span>{m.source}</span>
              {m.created_at && (
                <span>{new Date(m.created_at).toLocaleDateString()}</span>
              )}
            </div>
            <button
              className="absolute bottom-3 right-3 text-red-500 hover:text-red-700 text-xs opacity-0 group-hover:opacity-100 transition-opacity"
              onClick={() => handleDelete(m.id)}
            >
              Delete
            </button>
          </div>
        ))
      )}
    </div>
  );
}

// ─── App ───

export default function App() {
  const [apiKey, setApiKey] = useState(() => localStorage.getItem("omnimind_api_key") || "dev-key-change-me");
  const [userId, setUserId] = useState(() => localStorage.getItem("omnimind_user_id") || "");
  const [refreshKey, setRefreshKey] = useState(0);
  const [searchResults, setSearchResults] = useState<Memory[] | null>(null);

  useEffect(() => {
    localStorage.setItem("omnimind_api_key", apiKey);
  }, [apiKey]);

  useEffect(() => {
    localStorage.setItem("omnimind_user_id", userId);
  }, [userId]);

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b sticky top-0 z-10">
        <div className="max-w-4xl mx-auto px-4 py-4 space-y-4">
          <div className="flex items-center justify-between">
            <h1 className="text-xl font-bold tracking-tight">OmniMind</h1>
            <span className="text-xs text-gray-400">AI Memory Layer</span>
          </div>
          <AuthSection
            apiKey={apiKey}
            userId={userId}
            setApiKey={setApiKey}
            setUserId={setUserId}
          />
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-4 py-6 space-y-6">
        <StoreForm
          apiKey={apiKey}
          userId={userId}
          onStored={() => {
            setRefreshKey((k) => k + 1);
            setSearchResults(null);
          }}
        />

        <SearchBar apiKey={apiKey} userId={userId} onResults={setSearchResults} />

        <div className="space-y-2">
          <h2 className="font-semibold text-lg">
            {searchResults ? "Results" : "Recent Memories"}
          </h2>
          <MemoryList
            apiKey={apiKey}
            userId={userId}
            refreshKey={refreshKey}
            key={`${refreshKey}-${userId}`}
          />
        </div>

        <footer className="text-center text-xs text-gray-400 pt-8 pb-4">
          OmniMind v0.2.0 — Phase 1 MVP
        </footer>
      </main>
    </div>
  );
}
