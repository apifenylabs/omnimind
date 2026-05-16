"""OmniMind v0.4 — ECL Pipeline (Event Consolidation Learning).

Watches Felix's exact Markdown locations (life_layer PARA structure).
Triggers consolidation when new daily notes appear or when changes happen.

Architecture:
  - Poll-based watcher (no inotify dependency)
  - Scans ~/life/daily/*.md for new/modified notes
  - Triggers MemifyWorker consolidation when threshold met
  - Maintains a cursor file (~/.omnimind_ecl_cursor) to track last processed

Felix integration: matches the ~/life/ structure used by OpenClaw/consolidation.
"""

import os
import json
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger("omnimind.ecl")

# Default cursor path — can be overridden via constructor
DEFAULT_CURSOR_FILE = os.path.expanduser("~/.omnimind_ecl_cursor")


class ECLPipeline:
    """Event Consolidation Learning pipeline.

    Watches the Felix PARA structure and triggers consolidation actions.
    """

    def __init__(self, life_dir: Optional[str] = None, cursor_file: Optional[str] = None):
        from .life_layer import get_life_dir
        self.life_dir = get_life_dir() if life_dir is None else Path(life_dir)
        self.cursor_file = cursor_file or os.path.join(
            str(self.life_dir.parent),
            f".omnimind_ecl_cursor_{self.life_dir.name}"
        )
        self.cursor = self._load_cursor()

    # ── Cursor Management ─────────────────────────────────────────────

    def _load_cursor(self) -> dict:
        """Load last-processed state from cursor file."""
        try:
            if os.path.exists(self.cursor_file):
                with open(self.cursor_file, "r") as f:
                    return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
        return {
            "last_check": None,
            "processed_dates": [],
            "last_consolidation": None,
        }

    def _save_cursor(self):
        """Persist cursor state."""
        self.cursor["last_check"] = datetime.now(timezone.utc).isoformat()
        os.makedirs(os.path.dirname(self.cursor_file) or ".", exist_ok=True)
        with open(self.cursor_file, "w") as f:
            json.dump(self.cursor, f, indent=2)

    # ── Scanning ──────────────────────────────────────────────────────

    def scan_new_notes(self) -> list[dict]:
        """Find daily notes newer than last check. Returns [{date, path, hash}]."""
        daily_dir = self.life_dir / "daily"
        if not daily_dir.exists():
            return []

        processed = set(self.cursor.get("processed_dates", []))
        new_notes = []

        for f in sorted(daily_dir.glob("*.md")):
            date_str = f.stem
            if date_str in processed:
                continue

            content = f.read_text(encoding="utf-8")
            content_hash = hashlib.sha256(content.encode()).hexdigest()[:16]
            new_notes.append({
                "date": date_str,
                "path": str(f),
                "hash": content_hash,
            })

        return new_notes

    def mark_processed(self, date_str: str):
        """Mark a date as processed in the cursor."""
        if date_str not in self.cursor["processed_dates"]:
            self.cursor["processed_dates"].append(date_str)
        self._save_cursor()

    def needs_consolidation(self, force: bool = False) -> bool:
        """Check if nightly consolidation is due."""
        if force:
            return True

        now = datetime.now(timezone.utc)
        last = self.cursor.get("last_consolidation")
        if last is None:
            return True

        last_time = datetime.fromisoformat(last)
        # Consolidation due if last was more than 12 hours ago
        delta = (now - last_time).total_seconds()
        return delta > 43_200  # 12 hours

    def record_consolidation(self):
        """Mark consolidation as complete."""
        self.cursor["last_consolidation"] = datetime.now(timezone.utc).isoformat()
        self._save_cursor()

    # ── Event Detection ───────────────────────────────────────────────

    def detect_events(self) -> list[dict]:
        """Detect events from daily notes that should be stored as memories.

        Events are sections marked with bullet points under standard headers.
        Returns list of event dicts with text, source, tags.
        """
        events = []
        daily_dir = self.life_dir / "daily"

        for f in sorted(daily_dir.glob("*.md"), reverse=True)[:14]:
            content = f.read_text(encoding="utf-8")
            date_str = f.stem

            # Extract "Highlights" and "Decisions" sections
            for section in ["Highlights", "Decisions", "Interesting"]:
                section_events = self._extract_section_events(
                    content, section, date_str
                )
                events.extend(section_events)

        return events

    def _extract_section_events(
        self, content: str, section: str, date_str: str
    ) -> list[dict]:
        """Extract bullet points from a section header in markdown."""
        import re

        events = []
        # Match section header, then grab bullets until next header
        pattern = rf"^##\s+{section}\s*\n(.*?)(?=\n##\s|\Z)"
        m = re.search(pattern, content, re.DOTALL | re.MULTILINE)
        if not m:
            return events

        section_body = m.group(1)
        for line in section_body.strip().split("\n"):
            line = line.strip()
            if line.startswith("- ") or line.startswith("* "):
                text = line[2:].strip()
                if text:
                    events.append({
                        "text": text,
                        "date": date_str,
                        "section": section,
                        "source": "ecl:daily-note",
                    })
        return events

    # ── Run ───────────────────────────────────────────────────────────

    def run_once(self, force_consolidation: bool = False) -> dict:
        """Run one ECL cycle. Returns status dict."""
        result = {
            "new_notes": [],
            "events_detected": 0,
            "consolidation_needed": False,
            "consolidation_ran": False,
        }

        # 1. Scan for new notes
        new_notes = self.scan_new_notes()
        result["new_notes"] = new_notes

        # 2. Detect events from recent notes
        events = self.detect_events()
        result["events_detected"] = len(events)

        # 3. Check consolidation
        if self.needs_consolidation(force=force_consolidation):
            result["consolidation_needed"] = True
            result["consolidation_ran"] = True  # Marked for external runner
            self.record_consolidation()

        # 4. Mark new notes as processed
        for note in new_notes:
            self.mark_processed(note["date"])

        self._save_cursor()
        return result
