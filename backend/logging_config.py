"""
OmniMind — Centralized structured logging.

Writes JSON logs for production observability (log aggregation, metrics).
Fallback to console in dev.
"""

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

LOG_LEVEL = logging.INFO
LOG_DIR = Path("/var/log/omnimind")

# ─── Structured JSON Formatter ───


class StructuredFormatter(logging.Formatter):
    """Outputs JSON-formatted log records for log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if hasattr(record, "user_id"):
            log_entry["user_id"] = record.user_id
        if hasattr(record, "request_id"):
            log_entry["request_id"] = record.request_id
        if record.exc_info and record.exc_info[0]:
            log_entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_entry, default=str)


def setup_logging(name: str = "omnimind") -> logging.Logger:
    """Configure and return a structured logger."""
    logger = logging.getLogger(name)
    logger.setLevel(LOG_LEVEL)

    # Console handler (dev default)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StructuredFormatter())
    logger.addHandler(handler)

    # File handler (if dir exists — that's our /var/log)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(LOG_DIR / f"{name}.log")
        file_handler.setFormatter(StructuredFormatter())
        logger.addHandler(file_handler)
    except (PermissionError, OSError):
        pass  # File logging is best-effort

    return logger


# Singleton
logger = setup_logging()


def get_logger() -> logging.Logger:
    return logger
