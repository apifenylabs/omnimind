"""OmniMind v0.4 — CEO Heartbeat & Reverse-Prompt Task Generator.

Proactive agent that:
  - Runs on a heartbeat (every ~30 min, non-blocking)
  - Reads current state from PARA + daily notes + memory stats
  - Generates reverse-prompt tasks (things that need building/fixing)
  - Enforces max-3-session concurrency
  - Reports RAM/memory pressure
  - Aligns tasks with strategic goals (VISION-2026 style)

Felix CEO mode: autonomous task discovery and prioritization.
"""

import os
import json
import logging
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger("omnimind.ceo")

# Max concurrent CEO-generated task sessions
MAX_SESSIONS = 3


class CEOHeartbeat:
    """Proactive heartbeat worker — reverse-prompt task generation.

    On each tick:
      1. Read system state (memory stats, life health, ECL cursor)
      2. Evaluate if new tasks should be generated
      3. If yes, generate task cards (reverse-prompt)
      4. Check concurrency — never exceed MAX_SESSIONS
      5. Log heartbeat outcome
    """

    def __init__(self, life_dir: Optional[str] = None):
        from .life_layer import get_life_dir
        self.life_dir = get_life_dir() if life_dir is None else Path(life_dir)
        self._heartbeat_file = os.path.join(
            str(self.life_dir.parent),
            f".omnimind_ceo_heartbeat_{self.life_dir.name}.json"
        )

    # ── State Reading ─────────────────────────────────────────────────

    def read_state(self) -> dict:
        """Read system state for heartbeat evaluation."""
        state = {
            "memory": {},
            "life_health": {},
            "recent_activity": {},
            "last_heartbeat": None,
        }

        # Memory stats from cursor (check life-dir-local first, fallback to legacy)
        cursor_path = os.path.join(
            str(self.life_dir.parent),
            f".omnimind_ecl_cursor_{self.life_dir.name}"
        )
        if not os.path.exists(cursor_path):
            cursor_path = os.path.expanduser("~/.omnimind_ecl_cursor")
        if os.path.exists(cursor_path):
            try:
                with open(cursor_path) as f:
                    cursor = json.load(f)
                    state["last_heartbeat"] = cursor.get("last_check")
                    state["processed_dates"] = len(cursor.get("processed_dates", []))
            except (json.JSONDecodeError, OSError):
                pass

        # Life health
        state["life_health"] = self._check_life_health()

        # Recent notes count
        daily_dir = self.life_dir / "daily"
        if daily_dir.exists():
            state["recent_activity"]["daily_notes_count"] = len(
                list(daily_dir.glob("*.md"))
            )

        return state

    def _check_life_health(self) -> dict:
        """Check that PARA structure is intact."""
        health = {
            "life_root_exists": self.life_dir.exists(),
            "daily_dir_exists": (self.life_dir / "daily").exists(),
            "consolidation_log_exists": (self.life_dir / "consolidation-log.md").exists(),
            "folders_present": [],
            "folders_missing": [],
        }

        for folder in ["Archives", "Areas", "Resources", "Projects"]:
            if (self.life_dir / folder).exists():
                health["folders_present"].append(folder)
            else:
                health["folders_missing"].append(folder)

        return health

    # ── Reverse-Prompt Task Generation ────────────────────────────────

    def generate_tasks(self, state: dict) -> list[dict]:
        """Generate task cards from current state.

        Reverse-prompt means: instead of waiting for a human to say
        "build X", we look at the system state and decide "we should
        build X because the data shows Y".
        """
        tasks = []
        now_str = datetime.now(timezone.utc).isoformat()

        # Rule 1: If consolidation never ran, suggest initializing it
        health = state.get("life_health", {})
        if health.get("consolidation_log_exists") == False:
            tasks.append({
                "id": f"ceo-{now_str}-init-life",
                "priority": "P1",
                "title": "Initialize Felix PARA life structure",
                "description": "Life OS structure is missing. Run life_layer.ensure_life_structure() to create ~/life/.",
                "category": "infrastructure",
                "generated_at": now_str,
            })

        # Rule 2: If daily notes exist but last heartbeat > 12h ago, suggest process check
        last_hb = state.get("last_heartbeat")
        if last_hb:
            try:
                last_time = datetime.fromisoformat(last_hb)
                hours_since = (datetime.now(timezone.utc) - last_time).total_seconds() / 3600
                if hours_since > 12:
                    tasks.append({
                        "id": f"ceo-{now_str}-hb-stale",
                        "priority": "P2",
                        "title": "Heartbeat stale — check ECL pipeline",
                        "description": f"Last heartbeat was {hours_since:.0f}h ago. Pipeline may be stuck.",
                        "category": "process",
                        "generated_at": now_str,
                    })
            except (ValueError, TypeError):
                pass

        # Rule 3: If less than 3 daily notes in recent dirs, suggest higher activity
        note_count = state.get("recent_activity", {}).get("daily_notes_count", 0)
        if note_count < 3:
            tasks.append({
                "id": f"ceo-{now_str}-low-activity",
                "priority": "P3",
                "title": "Low daily note volume — consider more logging",
                "description": f"Only {note_count} daily notes found. More notes → better consolidation.",
                "category": "improvement",
                "generated_at": now_str,
            })

        # Rule 4: If missing PARA folders, suggest creating them
        for missing in health.get("folders_missing", []):
            tasks.append({
                "id": f"ceo-{now_str}-missing-{missing.lower()}",
                "priority": "P2",
                "title": f"Create missing PARA folder: {missing}",
                "description": f"~/life/{missing}/ does not exist. Run ensure_life_structure().",
                "category": "infrastructure",
                "generated_at": now_str,
            })

        return tasks

    # ── Concurrency Management ────────────────────────────────────────

    def load_existing_sessions(self) -> list[dict]:
        """Load existing CEO task sessions from state file."""
        try:
            if os.path.exists(self._heartbeat_file):
                with open(self._heartbeat_file) as f:
                    data = json.load(f)
                    return data.get("active_sessions", [])
        except (json.JSONDecodeError, OSError):
            pass
        return []

    def can_launch(self) -> bool:
        """Check if we're under the session limit."""
        active = self.load_existing_sessions()
        return len(active) < MAX_SESSIONS

    def register_session(self, task: dict):
        """Register a new CEO session."""
        active = self.load_existing_sessions()
        active.append({
            "task_id": task["id"],
            "title": task["title"],
            "started_at": datetime.now(timezone.utc).isoformat(),
            "status": "running",
        })
        # Keep only last MAX_SESSIONS
        active = active[-MAX_SESSIONS:]

        data = self._load_heartbeat_data()
        data["active_sessions"] = active
        self._save_heartbeat_data(data)

    def complete_session(self, task_id: str):
        """Mark a CEO session as complete."""
        data = self._load_heartbeat_data()
        active = data.get("active_sessions", [])
        data["active_sessions"] = [
            s for s in active if s["task_id"] != task_id
        ]
        completed = data.get("completed", [])
        completed.append({
            "task_id": task_id,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        data["completed"] = completed[-20:]  # keep last 20
        self._save_heartbeat_data(data)

    # ── RAM Check ─────────────────────────────────────────────────────

    def check_ram(self) -> dict:
        """Check system RAM usage. Returns dict with available/total."""
        result = {
            "available_mb": None,
            "total_mb": None,
            "percent_free": None,
            "status": "unknown",
        }

        try:
            with open("/proc/meminfo") as f:
                meminfo = f.read()

            def get_val(key):
                m = re.search(rf"^{key}:\s+(\d+)", meminfo, re.MULTILINE)
                return int(m.group(1)) // 1024 if m else None

            import re  # noqa: F811
            result["total_mb"] = get_val("MemTotal")
            result["available_mb"] = get_val("MemAvailable")

            if result["total_mb"] and result["available_mb"]:
                result["percent_free"] = round(
                    (result["available_mb"] / result["total_mb"]) * 100, 1
                )
                result["status"] = (
                    "ok" if result["percent_free"] > 20
                    else "warning" if result["percent_free"] > 10
                    else "critical"
                )
        except (FileNotFoundError, OSError, AttributeError):
            pass

        return result

    # ── Persistence ──────────────────────────────────────────────────

    def _load_heartbeat_data(self) -> dict:
        try:
            if os.path.exists(self._heartbeat_file):
                with open(self._heartbeat_file) as f:
                    return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
        return {"active_sessions": [], "completed": [], "history": []}

    def _save_heartbeat_data(self, data: dict):
        os.makedirs(os.path.dirname(self._heartbeat_file) or ".", exist_ok=True)
        with open(self._heartbeat_file, "w") as f:
            json.dump(data, f, indent=2)

    # ── Heartbeat Run ─────────────────────────────────────────────────

    def beat(self) -> dict:
        """Run one CEO heartbeat cycle.

        Returns status dict with generated tasks, RAM info, concurrency status.
        """
        result = {
            "heartbeat_at": datetime.now(timezone.utc).isoformat(),
            "state": {},
            "tasks_generated": [],
            "can_launch": False,
            "ram": {},
            "session_count": 0,
        }

        try:
            # 1. Read state
            state = self.read_state()
            result["state"] = state

            # 2. RAM check
            ram = self.check_ram()
            result["ram"] = ram

            # 3. Generate tasks
            tasks = self.generate_tasks(state)
            result["tasks_generated"] = tasks

            # 4. Concurrency check
            active = self.load_existing_sessions()
            result["session_count"] = len(active)
            result["can_launch"] = len(active) < MAX_SESSIONS

            # 5. If can launch and tasks exist, register the highest priority
            if result["can_launch"] and tasks:
                high_pri = sorted(tasks, key=lambda t: t["priority"])[0]
                self.register_session(high_pri)
                result["launched"] = high_pri["title"]

            # 6. Log heartbeat
            self._log_heartbeat(result)

        except Exception as e:
            logger.exception("CEO heartbeat failed")
            result["error"] = str(e)

        return result

    def _log_heartbeat(self, result: dict):
        """Append this heartbeat to the history log."""
        data = self._load_heartbeat_data()
        history = data.get("history", [])
        history.append({
            "at": result["heartbeat_at"],
            "tasks_count": len(result.get("tasks_generated", [])),
            "ram_pct": result.get("ram", {}).get("percent_free"),
            "session_count": result.get("session_count", 0),
        })
        data["history"] = history[-100:]  # keep last 100
        self._save_heartbeat_data(data)
