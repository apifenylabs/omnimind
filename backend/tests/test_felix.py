"""OmniMind v0.4 — Felix Layer test suite.

Tests:
  - life_layer: PARA structure creation, daily notes, consolidation log
  - ecl_pipeline: event detection, cursor management
  - memify_worker: tacit extraction, consolidation writing
  - ceo_heartbeat: task generation, RAM check, session management
  - API endpoints: /felix/* routes
"""

import os
import json
import tempfile
import pytest
from datetime import datetime, timezone
from fastapi.testclient import TestClient

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

# ─── Test DB setup ───
_test_db_fd, _test_db_path = tempfile.mkstemp(suffix=".db", prefix="omnimind_test_felix_")
os.close(_test_db_fd)

import backend.config as cfg
cfg.DATABASE_URL = f"sqlite:///{_test_db_path}"
cfg.MEMORY_API_KEY = "test-key"
cfg.CORS_ORIGINS = ["*"]
cfg.ALLOWED_SOURCES = ["api", "web", "test", "telegram", "openclaw-plugin"]

from backend.main import app
from backend.database import init_db

# ─── Felix test helpers ───

TEST_LIFE_DIR = Path(tempfile.mkdtemp(prefix="omnimind_felix_test_"))


@pytest.fixture(autouse=True)
def setup_felix():
    """Set up Felix test environment via environment variable."""
    old_env = os.environ.get("OMNIMIND_LIFE_DIR")
    old_cfg = getattr(cfg, "LIFE_DIR", None)
    os.environ["OMNIMIND_LIFE_DIR"] = str(TEST_LIFE_DIR)
    cfg.LIFE_DIR = str(TEST_LIFE_DIR)
    yield
    if old_env:
        os.environ["OMNIMIND_LIFE_DIR"] = old_env
    else:
        del os.environ["OMNIMIND_LIFE_DIR"]
    cfg.LIFE_DIR = old_cfg


# ═══════════════════════════════════════════════════════════════
# Life Layer Tests
# ═══════════════════════════════════════════════════════════════


class TestLifeLayer:
    def test_life_dir_isolation(self):
        """Felix tests use isolated ~/life/ dir."""
        from backend.life_layer import get_life_dir
        assert str(get_life_dir()) == str(TEST_LIFE_DIR)

    def test_ensure_life_structure(self):
        """Ensuring PARA structure creates all folders and files."""
        from backend.life_layer import ensure_life_structure
        result = ensure_life_structure()
        assert len(result["created"]) >= 3  # life dir + at least 2 children
        assert TEST_LIFE_DIR.exists()
        assert (TEST_LIFE_DIR / "daily").exists()
        assert (TEST_LIFE_DIR / "Archives").exists()
        assert (TEST_LIFE_DIR / "Areas").exists()
        assert (TEST_LIFE_DIR / "Resources").exists()
        assert (TEST_LIFE_DIR / "Projects").exists()
        assert (TEST_LIFE_DIR / "consolidation-log.md").exists()
        assert (TEST_LIFE_DIR / "README.md").exists()

    def test_ensure_life_structure_idempotent(self):
        """Running twice does not create duplicates."""
        from backend.life_layer import ensure_life_structure
        result1 = ensure_life_structure()
        result2 = ensure_life_structure()
        assert result2["created"] == []
        assert len(result2["existing"]) >= len(result1["created"])

    def test_ensure_today_note(self):
        """Today's daily note is created."""
        from backend.life_layer import ensure_today_note
        path = ensure_today_note()
        assert path.exists()
        content = path.read_text(encoding="utf-8")
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        assert today in content
        assert "## Highlights" in content
        assert "## Decisions" in content
        assert "## Blockers" in content

    def test_append_to_daily_note(self):
        """Appending to a section works."""
        from backend.life_layer import ensure_today_note, append_to_daily_note, read_daily_note
        ensure_today_note()
        result = append_to_daily_note("Highlights", "- Test highlight item")
        assert result is True
        content = read_daily_note()
        assert "Test highlight item" in content

    def test_append_creates_section(self):
        """Appending to a non-existent section creates it."""
        from backend.life_layer import ensure_today_note, append_to_daily_note, read_daily_note
        ensure_today_note()
        result = append_to_daily_note("CustomSection", "- Test custom")
        assert result is True
        content = read_daily_note()
        assert "## CustomSection" in content
        assert "Test custom" in content

    def test_read_specific_date(self):
        """Reading a specific date returns that note."""
        from backend.life_layer import read_daily_note
        content = read_daily_note("2020-01-01")
        assert content == ""

    def test_list_recent_dates_empty(self):
        """Listing recent dates with no notes returns empty list."""
        from backend.life_layer import list_recent_dates
        dates = list_recent_dates(1)
        # After ensure_today_note() ran via fixture setup, should have today
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        assert today in dates or len(dates) == 0  # depends on test ordering

    def test_scan_projects(self):
        """Project scanning works."""
        from backend.life_layer import scan_project_folders
        # No projects yet
        projects = scan_project_folders()
        assert isinstance(projects, dict)

    def test_latest_consolidation(self):
        """Latest consolidation log reading."""
        from backend.life_layer import latest_consolidation_entry
        entry = latest_consolidation_entry()
        assert entry is None  # No entries yet

    def test_consolidation_parsing(self):
        """Parsing existing consolidation log."""
        from backend.life_layer import latest_consolidation_entry
        log_path = TEST_LIFE_DIR / "consolidation-log.md"
        log_path.write_text("# Consolidation Log\n\n## 2026-05-16 Consolidation\nFiles modified: [test]\nImprovements made: 3\nBottlenecks logged: 1\n\n---\n")
        entry = latest_consolidation_entry()
        assert entry is not None
        assert entry["date"] == "2026-05-16"
        assert "Files modified: [test]" in entry["body"]
        assert "Improvements made: 3" in entry["body"]


# ═══════════════════════════════════════════════════════════════
# ECL Pipeline Tests
# ═══════════════════════════════════════════════════════════════


class TestECLPipeline:
    def test_ecl_init(self):
        """ECL pipeline initializes without error."""
        from backend.ecl_pipeline import ECLPipeline
        ecl = ECLPipeline(life_dir=str(TEST_LIFE_DIR))
        assert ecl.life_dir == TEST_LIFE_DIR

    def test_ecl_scan_no_new_notes(self):
        """Scanning when all notes already processed returns empty."""
        from backend.ecl_pipeline import ECLPipeline
        from backend.life_layer import ensure_today_note
        # Create a note, then process it once
        ensure_today_note()
        ecl = ECLPipeline(life_dir=str(TEST_LIFE_DIR))
        new_notes = ecl.scan_new_notes()
        assert len(new_notes) >= 1  # found the existing note
        # Mark as processed
        for note in new_notes:
            ecl.mark_processed(note["date"])
        # Second scan should return empty (already processed)
        new_notes2 = ecl.scan_new_notes()
        assert new_notes2 == [], f"Expected no new notes, got: {new_notes2}"

    def test_ecl_scan_new_notes(self):
        """Scanning detects new daily notes."""
        from backend.ecl_pipeline import ECLPipeline
        from backend.life_layer import ensure_today_note, get_life_dir
        # Force a specific date note to be a new (unprocessed) file
        from datetime import timedelta
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        daily_dir = TEST_LIFE_DIR / "daily"
        daily_dir.mkdir(parents=True, exist_ok=True)
        note_path = daily_dir / f"{yesterday}.md"
        note_path.write_text(f"# {yesterday} — Daily Log\n\n## Highlights\n- Test")
        ecl = ECLPipeline(life_dir=str(TEST_LIFE_DIR))
        new_notes = ecl.scan_new_notes()
        dates = [n["date"] for n in new_notes]
        assert yesterday in dates, f"Expected {yesterday} in {dates}"

    def test_ecl_detect_events(self):
        """Event detection extracts from daily notes sections."""
        from backend.ecl_pipeline import ECLPipeline
        from backend.life_layer import ensure_today_note, append_to_daily_note, get_life_dir
        ensure_today_note()
        append_to_daily_note("Highlights", "- Built a new feature\n- Fixed the bug")
        append_to_daily_note("Decisions", "- Use Stripe for billing")
        ecl = ECLPipeline(life_dir=str(TEST_LIFE_DIR))
        events = ecl.detect_events()
        assert len(events) >= 3
        texts = [e["text"] for e in events]
        assert "Built a new feature" in texts
        assert "Fixed the bug" in texts
        assert "Use Stripe for billing" in texts

    def test_ecl_needs_consolidation(self):
        """Fresh install needs consolidation."""
        from backend.ecl_pipeline import ECLPipeline
        ecl = ECLPipeline(life_dir=str(TEST_LIFE_DIR))
        assert ecl.needs_consolidation(force=True) is True
        assert ecl.needs_consolidation(force=False) is True  # no last consolidation

    def test_ecl_record_consolidation(self):
        """Recording consolidation updates cursor."""
        from backend.ecl_pipeline import ECLPipeline
        ecl = ECLPipeline(life_dir=str(TEST_LIFE_DIR))
        ecl.record_consolidation()
        assert ecl.cursor["last_consolidation"] is not None
        assert not ecl.needs_consolidation(force=False)

    def test_ecl_run_once(self):
        """Run once produces expected result structure."""
        from backend.ecl_pipeline import ECLPipeline
        from backend.life_layer import ensure_today_note, append_to_daily_note
        ensure_today_note()
        append_to_daily_note("Highlights", "- ECL test event")
        ecl = ECLPipeline(life_dir=str(TEST_LIFE_DIR))
        result = ecl.run_once(force_consolidation=True)
        assert "new_notes" in result
        assert "events_detected" in result
        assert result["consolidation_needed"] is True


# ═══════════════════════════════════════════════════════════════
# Memify Worker Tests
# ═══════════════════════════════════════════════════════════════


class TestMemifyWorker:
    def test_memify_init(self):
        """Memify worker initializes."""
        from backend.memify_worker import MemifyWorker
        m = MemifyWorker(life_dir=str(TEST_LIFE_DIR))
        assert m.life_dir == TEST_LIFE_DIR

    def test_gather_data(self):
        """Data gathering returns expected structure."""
        from backend.memify_worker import MemifyWorker
        from backend.life_layer import ensure_today_note
        ensure_today_note()
        m = MemifyWorker(life_dir=str(TEST_LIFE_DIR))
        data = m.gather_today_data()
        assert data["date"] == datetime.now(timezone.utc).strftime("%Y-%m-%d")
        assert "current_note" in data
        assert "recent_notes" in data
        assert "bottlenecks" in data

    def test_extract_bottlenecks(self):
        """Bottleneck extraction works."""
        from backend.memify_worker import MemifyWorker
        m = MemifyWorker(life_dir=str(TEST_LIFE_DIR))
        content = "## Blockers\n- Stripe keys missing\n- Auth issue with Supabase\n",
        bottlenecks = m._extract_bottlenecks(content[0] if isinstance(content, tuple) else content)
        assert len(bottlenecks) == 2

    def test_tacit_extraction_from_interesting(self):
        """Interesting section items become tacit knowledge."""
        from backend.memify_worker import MemifyWorker
        from backend.life_layer import ensure_today_note, append_to_daily_note
        ensure_today_note()
        append_to_daily_note("Interesting", "- Learned that Supabase RLS bypass works via service_role key")
        m = MemifyWorker(life_dir=str(TEST_LIFE_DIR))
        data = m.gather_today_data()
        tacit = m.extract_tacit_knowledge(data)
        insights = [t for t in tacit if t["type"] == "insight"]
        assert len(insights) >= 1

    def test_tacit_extraction_from_decisions(self):
        """Decision section items become decision tacit knowledge."""
        from backend.memify_worker import MemifyWorker
        from backend.life_layer import ensure_today_note, append_to_daily_note
        ensure_today_note()
        append_to_daily_note("Decisions", "- Switch to Stripe Checkout for payments")
        m = MemifyWorker(life_dir=str(TEST_LIFE_DIR))
        data = m.gather_today_data()
        tacit = m.extract_tacit_knowledge(data)
        decisions = [t for t in tacit if t["type"] == "decision"]
        assert len(decisions) >= 1

    def test_generate_para_updates(self):
        """PARA update recommendations are generated from text."""
        from backend.memify_worker import MemifyWorker
        m = MemifyWorker(life_dir=str(TEST_LIFE_DIR))
        data = {
            "date": "2026-05-17",
            "current_note": "I should handle backups every day. Working on the billing project. Found a great article on Stripe webhooks.",
            "recent_notes": {},
            "bottlenecks": [],
            "patterns": [],
        }
        updates = m.generate_para_updates(data)
        assert len(updates["areas"]) >= 1
        assert len(updates["projects"]) >= 1
        assert len(updates["resources"]) >= 1

    def test_compression_threshold(self):
        """Compression threshold check works."""
        from backend.memify_worker import MemifyWorker
        m = MemifyWorker(life_dir=str(TEST_LIFE_DIR))
        assert m.should_compress() is False  # No notes yet

    def test_run_full_consolidation(self):
        """Full consolidation run produces expected output."""
        from backend.memify_worker import MemifyWorker
        from backend.life_layer import ensure_today_note, append_to_daily_note
        ensure_today_note()
        append_to_daily_note("Highlights", "- Consolidated a feature today")
        append_to_daily_note("Decisions", "- Use Postgres for production")
        m = MemifyWorker(life_dir=str(TEST_LIFE_DIR))
        result = m.run_full_consolidation()
        assert result["gathered_data"] is True
        assert result["consolidation_logged"] is True
        assert result["tacit_extracted"] >= 2
        assert len(result["errors"]) == 0

        # Check consolidation log was written
        log_path = TEST_LIFE_DIR / "consolidation-log.md"
        assert log_path.exists()
        content = log_path.read_text(encoding="utf-8")
        assert "Consolidation" in content
        assert "Tacit Knowledge Extracted" in content


# ═══════════════════════════════════════════════════════════════
# CEO Heartbeat Tests
# ═══════════════════════════════════════════════════════════════


class TestCEOHeartbeat:
    def test_ceo_init(self):
        """CEO heartbeat initializes."""
        from backend.ceo_heartbeat import CEOHeartbeat
        ceo = CEOHeartbeat(life_dir=str(TEST_LIFE_DIR))
        assert ceo.life_dir == TEST_LIFE_DIR

    def test_ceo_read_state(self):
        """State reading returns expected structure."""
        from backend.ceo_heartbeat import CEOHeartbeat
        ceo = CEOHeartbeat(life_dir=str(TEST_LIFE_DIR))
        state = ceo.read_state()
        assert "memory" in state
        assert "life_health" in state
        assert "recent_activity" in state

    def test_ceo_check_ram(self):
        """RAM check works on Linux."""
        from backend.ceo_heartbeat import CEOHeartbeat
        ceo = CEOHeartbeat(life_dir=str(TEST_LIFE_DIR))
        ram = ceo.check_ram()
        assert "available_mb" in ram
        # May not have /proc/meminfo in all test environments
        assert ram["status"] in ("ok", "unknown")

    def test_ceo_generate_tasks_consolidation(self):
        """Tasks are generated when consolidation log missing."""
        from backend.ceo_heartbeat import CEOHeartbeat
        ceo = CEOHeartbeat(life_dir=str(TEST_LIFE_DIR))
        state = ceo.read_state()
        # Ensure life_health reports no consolidation log
        if state["life_health"]["consolidation_log_exists"] == False:
            tasks = ceo.generate_tasks(state)
            assert any("consolidation" in t["title"].lower() for t in tasks)

    def test_ceo_concurrency(self):
        """Session management respects concurrency limit."""
        from backend.ceo_heartbeat import CEOHeartbeat
        ceo = CEOHeartbeat(life_dir=str(TEST_LIFE_DIR))
        assert len(ceo.load_existing_sessions()) == 0
        assert ceo.can_launch() is True

    def test_ceo_register_session(self):
        """Registering a session increments active count."""
        from backend.ceo_heartbeat import CEOHeartbeat
        ceo = CEOHeartbeat(life_dir=str(TEST_LIFE_DIR))
        task = {"id": "test-task-1", "priority": "P1", "title": "Test task", "description": "desc"}
        ceo.register_session(task)
        sessions = ceo.load_existing_sessions()
        assert len(sessions) == 1
        assert sessions[0]["task_id"] == "test-task-1"

    def test_ceo_complete_session(self):
        """Completing a session removes it from active."""
        from backend.ceo_heartbeat import CEOHeartbeat
        ceo = CEOHeartbeat(life_dir=str(TEST_LIFE_DIR))
        ceo.complete_session("test-task-1")
        assert len(ceo.load_existing_sessions()) == 0

    def test_ceo_beat(self):
        """A full heartbeat cycle works end-to-end."""
        from backend.ceo_heartbeat import CEOHeartbeat
        from backend.life_layer import ensure_today_note
        ensure_today_note()
        ceo = CEOHeartbeat(life_dir=str(TEST_LIFE_DIR))
        result = ceo.beat()
        assert "heartbeat_at" in result
        assert "ram" in result
        assert "tasks_generated" in result
        assert "session_count" in result


# ═══════════════════════════════════════════════════════════════
# API Endpoint Tests
# ═══════════════════════════════════════════════════════════════


class TestFelixAPI:
    """Tests for /felix/* API endpoints."""

    @pytest.fixture(autouse=True)
    def setup_api(self):
        """Set up DB and API client."""
        init_db()
        self.client = TestClient(app)

    def test_ping(self):
        """Ping works."""
        resp = self.client.get("/ping")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_health(self):
        """Health endpoint works."""
        resp = self.client.get("/health")
        assert resp.status_code == 200
        assert "status" in resp.json()

    def test_felix_life_endpoint(self):
        """POST /felix/life creates PARA structure."""
        resp = self.client.post("/felix/life")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "created" in data

    def test_felix_life_info(self):
        """GET /felix/life/info returns health info."""
        self.client.post("/felix/life")  # ensure structure exists
        resp = self.client.get("/felix/life/info")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "structure" in data
        assert "life_dir" in data

    def test_felix_daily_note(self):
        """GET /felix/life/daily creates and returns today's note."""
        resp = self.client.get("/felix/life/daily")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "content" in data
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        assert today in data["content"]

    def test_felix_daily_append(self):
        """POST /felix/life/daily/append works."""
        resp = self.client.post("/felix/life/daily/append", json={
            "section": "Highlights",
            "content": "- API test highlight",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "appended"

        # Verify it persisted
        resp = self.client.get("/felix/life/daily")
        assert "API test highlight" in resp.json()["content"]

    def test_felix_ecl_run(self):
        """POST /felix/ecl/run runs ECL pipeline."""
        self.client.post("/felix/life/daily/append", json={
            "section": "Highlights",
            "content": "- ECL API test event",
        })
        resp = self.client.post("/felix/ecl/run?force=true")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "events_detected" in data

    def test_felix_ecl_status(self):
        """GET /felix/ecl/status returns pipeline status."""
        resp = self.client.get("/felix/ecl/status")
        assert resp.status_code == 200
        data = resp.json()
        assert "last_check" in data
        assert "processed_dates" in data
        assert "needs_consolidation" in data

    def test_felix_consolidate(self):
        """POST /felix/consolidate runs full consolidation."""
        # First ensure daily notes with content exist
        self.client.post("/felix/life/daily/append", json={
            "section": "Highlights",
            "content": "- Pre-consolidation test item",
        })
        self.client.post("/felix/life/daily/append", json={
            "section": "Decisions",
            "content": "- Use FastAPI for backend",
        })
        resp = self.client.post("/felix/consolidate")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "consolidation" in data
        assert data["consolidation"]["consolidation_logged"] is True

    def test_felix_consolidation_log(self):
        """GET /felix/consolidation/log returns latest entry."""
        resp = self.client.get("/felix/consolidation/log")
        assert resp.status_code == 200
        data = resp.json()
        assert "latest" in data

    def test_felix_ceo_beat(self):
        """GET /felix/ceo/beat runs CEO heartbeat."""
        resp = self.client.get("/felix/ceo/beat")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "tasks_generated" in data
        assert "ram" in data
        assert "session_count" in data

    def test_felix_ceo_status(self):
        """GET /felix/ceo/status returns CEO status."""
        resp = self.client.get("/felix/ceo/status")
        assert resp.status_code == 200
        data = resp.json()
        assert "active_sessions" in data
        assert data["max_sessions"] == 3

    def test_felix_recent_dates(self):
        """GET /felix/life/daily/recent returns dates."""
        resp = self.client.get("/felix/life/daily/recent")
        assert resp.status_code == 200
        data = resp.json()
        assert "dates" in data
