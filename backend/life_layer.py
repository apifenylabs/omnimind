"""OmniMind v0.4 — Felix Layer 1+2: PARA Life Management.

Auto-sets up ~/life/ PARA folder hierarchy + daily notes.
Mimics Felix's exact Markdown-based memory structure.

PARA Structure (all lowercase):
  ~/life/
    README.md          — Life OS overview
    Archives/          — Completed/inactive projects
    Areas/             — Ongoing responsibilities (health, finance, family)
    Resources/         — Reference material (skills, research, ideas)
    Projects/          — Active projects (each has subfolder)
    daily/             — YYYY-MM-DD.md daily notes
    consolidation-log.md — Nightly consolidation record

This layer runs on startup and checks/writes the folder structure.
"""

import os
import re
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger("omnimind.life")

# Default path — can be overridden by env var OMNIMIND_LIFE_DIR
# Use config LIFE_DIR if available, fallback to ~/life (resolved dynamically so tests can override)
def _resolve_life_dir():
    try:
        from .config import LIFE_DIR as _cfg_life_dir
        if _cfg_life_dir and _cfg_life_dir != "~/life":
            return _cfg_life_dir
    except (ImportError, AttributeError):
        pass
    return os.path.expanduser("~/life")

DEFAULT_LIFE_DIR = _resolve_life_dir()

# PARA folder names
PARA_FOLDERS = ["Archives", "Areas", "Resources", "Projects"]

# Template for daily notes
DAILY_NOTE_TEMPLATE = """# {date} — Daily Log

## Highlights
-

## Decisions
-

## Blockers
-

## Interesting
-

---
_auto-created by OmniMind Felix Layer_
"""


def get_life_dir() -> Path:
    """Return the ~/life/ root directory."""
    return Path(os.environ.get("OMNIMIND_LIFE_DIR", DEFAULT_LIFE_DIR))


def ensure_life_structure() -> dict:
    """Create ~/life/ PARA structure if missing. Returns status dict."""
    life = get_life_dir()
    result = {"created": [], "existing": [], "error": None}

    # Ensure ~/life/ itself
    if not life.exists():
        life.mkdir(parents=True, exist_ok=True)
        result["created"].append(str(life))

    # Ensure README.md
    readme_path = life / "README.md"
    if not readme_path.exists():
        readme_path.write_text(_readme_template())
        result["created"].append(str(readme_path))
    else:
        result["existing"].append(str(readme_path))

    # Ensure consolidation-log.md
    clog_path = life / "consolidation-log.md"
    if not clog_path.exists():
        clog_path.write_text("# Consolidation Log\n\n_First entry pending nightly run._\n")
        result["created"].append(str(clog_path))
    else:
        result["existing"].append(str(clog_path))

    # Ensure daily/ directory
    daily_dir = life / "daily"
    if not daily_dir.exists():
        daily_dir.mkdir(parents=True, exist_ok=True)
        result["created"].append(str(daily_dir))
    else:
        result["existing"].append(str(daily_dir))

    # Ensure PARA folders
    for folder in PARA_FOLDERS:
        path = life / folder
        if not path.exists():
            path.mkdir(parents=True, exist_ok=True)
            result["created"].append(str(path))
        else:
            result["existing"].append(str(path))

    return result


def get_today_note_path() -> Path:
    """Return path to today's daily note."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return get_life_dir() / "daily" / f"{today}.md"


def ensure_today_note() -> Path:
    """Create today's daily note if missing. Returns path."""
    path = get_today_note_path()
    if not path.exists():
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DAILY_NOTE_TEMPLATE.format(date=today_str))
        logger.info("Created daily note: %s", path)
    return path


def append_to_daily_note(section: str, content: str) -> bool:
    """Append content under a section in today's note."""
    path = get_today_note_path()
    if not path.exists():
        return False

    text = path.read_text(encoding="utf-8")

    # Find the section header and append after it
    marker = f"## {section}"
    if marker in text:
        lines = text.split("\n")
        new_lines = []
        found = False
        inserted = False
        for i, line in enumerate(lines):
            new_lines.append(line)
            if line.strip() == marker:
                found = True
                continue
            if found and not inserted:
                # Insert after the blank line after header, or after header
                if line.strip() == "":
                    content_lines = content.strip().split("\n")
                    for cl in content_lines:
                        new_lines.append(cl.strip())
                    new_lines.append("")
                    inserted = True
        text = "\n".join(new_lines)
    else:
        # No section found, append at end
        text += f"\n## {section}\n{content}\n"

    path.write_text(text, encoding="utf-8")
    return True


def read_daily_note(date_str: Optional[str] = None) -> str:
    """Read a specific daily note or today's."""
    if date_str:
        path = get_life_dir() / "daily" / f"{date_str}.md"
    else:
        path = get_today_note_path()
    if path.exists():
        return path.read_text(encoding="utf-8")
    return ""


def list_recent_dates(days: int = 7) -> list[str]:
    """Return list of date strings for which daily notes exist within N days."""
    life = get_life_dir()
    daily_dir = life / "daily"
    if not daily_dir.exists():
        return []

    from datetime import timedelta
    now = datetime.now(timezone.utc)
    results = []
    for i in range(days):
        d = (now - timedelta(days=i)).strftime("%Y-%m-%d")
        path = daily_dir / f"{d}.md"
        if path.exists():
            results.append(d)
    return results


def scan_project_folders() -> dict:
    """Scan ~/life/Projects/ for active project subfolders. Returns {name: path}."""
    life = get_life_dir()
    projects_dir = life / "Projects"
    if not projects_dir.exists():
        return {}

    projects = {}
    for item in projects_dir.iterdir():
        if item.is_dir() and not item.name.startswith("."):
            # Check for project marker
            marker = item / ".omnimind-project"
            if marker.exists():
                metadata = json.loads(marker.read_text(encoding="utf-8"))
                projects[item.name] = {
                    "path": str(item),
                    "status": metadata.get("status", "active"),
                    "created": metadata.get("created", ""),
                    "description": metadata.get("description", ""),
                }
            else:
                projects[item.name] = {
                    "path": str(item),
                    "status": "active",
                    "created": "",
                    "description": "",
                }
    return projects


def _readme_template() -> str:
    return """# Life OS — OmniMind Felix Layer

```
~/life/
├── Archives/     → Completed projects and inactive areas
├── Areas/        → Ongoing responsibilities
├── Resources/    → Reference material
├── Projects/     → Active projects (each has subfolder)
├── daily/        → YYYY-MM-DD.md daily logs
└── consolidation-log.md → Nightly consolidation records
```

Managed by OmniMind Felix Layer v0.4.
"""


def latest_consolidation_entry() -> Optional[dict]:
    """Parse the most recent consolidation entry from consolidation-log.md."""
    life = get_life_dir()
    path = life / "consolidation-log.md"
    if not path.exists():
        return None

    text = path.read_text(encoding="utf-8")
    # Extract the last ## date header
    matches = re.findall(r"^##\s+(\d{4}-\d{2}-\d{2})", text, re.MULTILINE)
    if not matches:
        return None
    latest_date = matches[-1]

    # Extract content after that header until next ## or EOF
    # Handles headers like '## 2026-05-16 Consolidation' or '## 2026-05-16'
    entry_pattern = re.compile(
        rf"^##\s+{latest_date}.*?\n(.*?)(?=\n##\s|\Z)",
        re.DOTALL | re.MULTILINE,
    )
    m = entry_pattern.search(text)
    if m:
        return {"date": latest_date, "body": m.group(1).strip()}
    return {"date": latest_date, "body": ""}
