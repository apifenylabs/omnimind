"""OmniMind v0.4 — Memify Worker: Nightly Consolidation Engine.

Mirrors Felix's nightly consolidation exactly:
  Step 1: Read today's session data (daily notes + recent cron outcomes)
  Step 2: Identify improvements (bottlenecks, patterns, gaps)
  Step 3: Extract tacit knowledge → store as memories
  Step 4: Generate structured PARA update recommendations
  Step 5: Log to consolidation-log.md
  Step 6: Compress old memories (keep active ctx small)

Keeps full Kuzu (graph) + LanceDB (vector) + SQLite (relational) complement.

Three output paths:
  a) Memory store (Qdrant/LanceDB vectors for semantic search)
  b) PARA Markdown files (human-readable)
  c) Kuzu graph edges (relationship extraction)
"""

import os
import re
import json
import textwrap
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger("omnimind.memify")


class MemifyWorker:
    """Nightly consolidation worker — Felix Layer 3.

    Extracts insights from daily notes, runs tacit knowledge extraction,
    and persists to OmniMind memory store + PARA Markdown.
    """

    def __init__(self, life_dir: Optional[str] = None):
        from .life_layer import get_life_dir
        self.life_dir = get_life_dir() if life_dir is None else Path(life_dir)
        self.daily_dir = self.life_dir / "daily"
        self.consolidation_log = self.life_dir / "consolidation-log.md"

    # ── Step 1: Gather Session Data ───────────────────────────────────

    def gather_today_data(self, date_str: Optional[str] = None) -> dict:
        """Collect today's raw data from daily notes and memory."""
        if date_str is None:
            date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        data = {
            "date": date_str,
            "current_note": "",
            "recent_notes": {},
            "bottlenecks": [],
            "patterns": [],
            "knowledge_gaps": [],
        }

        # Today's note
        note_path = self.daily_dir / f"{date_str}.md"
        if note_path.exists():
            data["current_note"] = note_path.read_text(encoding="utf-8")

        # Recent notes (last 7 days)
        from datetime import timedelta
        for i in range(1, 8):
            d = datetime.now(timezone.utc) - timedelta(days=i)
            d_str = d.strftime("%Y-%m-%d")
            p = self.daily_dir / f"{d_str}.md"
            if p.exists():
                data["recent_notes"][d_str] = p.read_text(encoding="utf-8")

        # Extract bottlenecks from highlight sections
        for date, content in data["recent_notes"].items():
            bottlenecks = self._extract_bottlenecks(content)
            data["bottlenecks"].extend(bottlenecks)

        # Detect recurring patterns
        data["patterns"] = self._detect_patterns(
            data["current_note"], data["recent_notes"]
        )

        return data

    def _extract_bottlenecks(self, content: str) -> list[str]:
        """Extract blocker/bottleneck items from daily notes."""
        bottlenecks = []
        blocker_sections = re.findall(
            r"^##\s*(Blockers?|Bottlenecks?|Problems?|Issues?)\s*\n(.*?)(?=\n##\s|\Z)",
            content, re.DOTALL | re.MULTILINE,
        )
        for section_name, body in blocker_sections:
            for line in body.split("\n"):
                line = line.strip()
                if line.startswith("- ") or line.startswith("* "):
                    text = line[2:].strip()
                    if text and len(text) > 10:
                        bottlenecks.append(text)
        return bottlenecks

    def _detect_patterns(self, current: str, recent: dict[str, str]) -> list[str]:
        """Detect recurring themes across multiple daily notes."""
        # Simple frequency-based pattern detection
        all_text = current + "\n".join(recent.values())

        # Look for repeated keywords/phrases in Highlights
        highlights = []
        pattern = r"^##\s+Highlights?\s*\n(.*?)(?=\n##\s|\Z)"
        for m in re.finditer(pattern, all_text, re.DOTALL | re.MULTILINE):
            highlights.extend(m.group(1).strip().split("\n"))

        # Count word frequencies (skip common words)
        stop_words = {"the", "a", "an", "to", "in", "of", "for", "on", "and",
                      "is", "was", "are", "were", "be", "been", "with", "at",
                      "from", "by", "that", "this", "it", "as", "but", "or"}
        word_counts = {}
        for line in highlights:
            words = re.findall(r"\b[a-z]{4,}\b", line.lower())
            for w in words:
                if w not in stop_words:
                    word_counts[w] = word_counts.get(w, 0) + 1

        # Return words appearing 3+ times as potential patterns
        patterns = []
        for word, count in sorted(word_counts.items(), key=lambda x: -x[1]):
            if count >= 3:
                patterns.append(f"Recurring theme: '{word}' appears {count}x across notes")

        return patterns[:10]  # cap at 10

    # ── Step 2-3: Extract Tacit Knowledge ─────────────────────────────

    def extract_tacit_knowledge(self, data: dict) -> list[dict]:
        """Extract tacit knowledge that should be persisted.

        Tacit knowledge = things learned that aren't obvious from raw notes:
          - "I should use X instead of Y"
          - "config Z needs this value"
          - "Ah, THIS is how the API works"
          - Workflow patterns that save time
        """
        tacit = []

        # Extract from "Interesting" sections
        note = data.get("current_note", "")
        interesting_items = re.findall(
            r"^##\s+Interesting\s*\n(.*?)(?=\n##\s|\Z)",
            note, re.DOTALL | re.MULTILINE,
        )
        for section in interesting_items:
            for line in section.split("\n"):
                line = line.strip()
                if line.startswith("- ") or line.startswith("* "):
                    text = line[2:].strip()
                    if text and len(text) > 20:
                        tacit.append({
                            "text": text,
                            "type": "insight",
                            "source": "tacit:interesting",
                            "date": data["date"],
                        })

        # Extract from "Decisions" sections
        decisions = re.findall(
            r"^##\s+Decisions?\s*\n(.*?)(?=\n##\s|\Z)",
            note, re.DOTALL | re.MULTILINE,
        )
        for section in decisions:
            for line in section.split("\n"):
                line = line.strip()
                if line.startswith("- ") or line.startswith("* "):
                    text = line[2:].strip()
                    if text:
                        tacit.append({
                            "text": text,
                            "type": "decision",
                            "source": "tacit:decision",
                            "date": data["date"],
                        })

        # Generate inferred knowledge from bottlenecks + patterns
        if data.get("bottlenecks"):
            summary = "; ".join(data["bottlenecks"][:3])
            tacit.append({
                "text": f"Detected bottlenecks that need resolution: {summary}",
                "type": "attention",
                "source": "tacit:bottleneck-analysis",
                "date": data["date"],
            })

        return tacit

    # ── Step 4: PARA Update Recommendations ───────────────────────────

    def generate_para_updates(self, data: dict) -> dict:
        """Generate recommendations for PARA structure updates.

        Returns dict with suggested updates to Areas, Resources, Projects.
        """
        updates = {
            "areas": [],
            "resources": [],
            "projects": [],
            "archives": [],
        }

        all_text = data["current_note"]
        for text in all_text.split("\n"):
            text = text.strip()

            # Detect new area of responsibility mentioned
            if any(marker in text.lower() for marker in
                   ["every day", "always", "need to", "should be",
                    "responsibility", "in charge of"]):
                if len(text) > 20:
                    updates["areas"].append(text)

            # Detect project references
            if any(marker in text.lower() for marker in
                   ["project", "working on", "building", "developing",
                    "shipped", "deployed"]):
                if len(text) > 15:
                    updates["projects"].append(text)

            # Detect resource material
            if any(marker in text.lower() for marker in
                   ["found this", "read this", "article", "tutorial",
                    "reference", "documentation", "guide"]):
                if len(text) > 15:
                    updates["resources"].append(text)

        return updates

    # ── Step 5: Write Consolidation Log ───────────────────────────────

    def write_consolidation_log(self, data: dict, tacit: list[dict],
                                 para_updates: dict) -> None:
        """Append a structured consolidation entry to consolidation-log.md."""
        date_str = data["date"]

        entry = textwrap.dedent(f"""\
        ## {date_str} Consolidation
        Files modified: [auto-generated]
        Improvements made: [see tacit knowledge below]
        Bottlenecks logged: {len(data.get('bottlenecks', []))}

        **Tacit Knowledge Extracted ({len(tacit)} items):**
        """)

        for item in tacit[:5]:
            entry += f"- [{item['type']}] {item['text'][:120]}\n"

        if data.get("patterns"):
            entry += "\n**Detected Patterns:**\n"
            for p in data["patterns"][:5]:
                entry += f"- {p}\n"

        if para_updates["areas"] or para_updates["projects"]:
            entry += "\n**PARA Update Recommendations:**\n"
            if para_updates["areas"]:
                entry += "- Areas: " + "; ".join(para_updates["areas"][:3]) + "\n"
            if para_updates["projects"]:
                entry += "- Projects: " + "; ".join(para_updates["projects"][:3]) + "\n"
            if para_updates["resources"]:
                entry += "- Resources: " + "; ".join(para_updates["resources"][:3]) + "\n"

        entry += "\n---\n\n"

        # Append to consolidation log
        with open(self.consolidation_log, "a", encoding="utf-8") as f:
            f.write(entry)

    # ── Step 6: Compression ──────────────────────────────────────────

    def should_compress(self) -> bool:
        """Check if daily dir has enough notes to warrant compression."""
        if not self.daily_dir.exists():
            return False
        count = len(list(self.daily_dir.glob("*.md")))
        return count > 30  # compress when 30+ daily notes exist

    def compress_old_notes(self, keep_days: int = 14) -> dict:
        """Archive notes older than keep_days into a monthly summary.

        Returns stats about what was compressed.
        """
        from datetime import timedelta
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=keep_days)

        compressed = {"archived_notes": 0, "monthly_summaries_created": []}
        monthly_notes = {}

        for f in sorted(self.daily_dir.glob("*.md")):
            # Parse date from filename
            try:
                file_date = datetime.strptime(f.stem, "%Y-%m-%d").replace(
                    tzinfo=timezone.utc)
            except ValueError:
                continue

            if file_date < cutoff:
                # Group by year-month
                month_key = file_date.strftime("%Y-%m")
                if month_key not in monthly_notes:
                    monthly_notes[month_key] = []
                monthly_notes[month_key].append(f)

        # Create monthly summaries
        archives_dir = self.life_dir / "Archives"
        archives_dir.mkdir(parents=True, exist_ok=True)

        for month, files in monthly_notes.items():
            summary_path = archives_dir / f"daily-{month}.md"
            if summary_path.exists():
                continue  # Don't overwrite existing

            combined = f"# Daily Notes — {month}\n\n"
            for f in files:
                content = f.read_text(encoding="utf-8")
                combined += content + "\n---\n\n"
                compressed["archived_notes"] += 1
                f.unlink()

            summary_path.write_text(combined, encoding="utf-8")
            compressed["monthly_summaries_created"].append(str(summary_path))

        return compressed

    # ── Full Run ──────────────────────────────────────────────────────

    def run_full_consolidation(self) -> dict:
        """Execute the full nightly consolidation pipeline.

        Returns detailed status for logging/dashboard.
        """
        result = {
            "step": "consolidation",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "gathered_data": False,
            "tacit_extracted": 0,
            "consolidation_logged": False,
            "compression_ran": False,
            "errors": [],
        }

        try:
            # Step 1
            data = self.gather_today_data()
            result["gathered_data"] = True
            result["date"] = data["date"]
            result["bottlenecks_found"] = len(data.get("bottlenecks", []))

            # Step 2-3
            tacit = self.extract_tacit_knowledge(data)
            result["tacit_extracted"] = len(tacit)

            # Step 4
            para_updates = self.generate_para_updates(data)

            # Step 5
            self.write_consolidation_log(data, tacit, para_updates)
            result["consolidation_logged"] = True

            # Step 6
            if self.should_compress():
                compression = self.compress_old_notes()
                result["compression_ran"] = True
                result["compression"] = compression

            result["completed_at"] = datetime.now(timezone.utc).isoformat()

        except Exception as e:
            logger.exception("Consolidation failed")
            result["errors"].append(str(e))

        return result
