"""Healing history persistence."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from healtest.config import HEAL_HISTORY_FILE

logger = logging.getLogger(__name__)


@dataclass
class HealEvent:
    """Record of a single healing attempt (healed or rejected)."""

    timestamp: str
    test_name: str
    logical_name: str
    old_locator: str
    new_locator: str
    score: float
    top_candidates: list[dict[str, Any]]
    result: str  # "healed" or "rejected"
    method: str = "scoring"  # "scoring" or "llm"
    llm_reason: str = ""

    @classmethod
    def create(
        cls,
        test_name: str,
        logical_name: str,
        old_locator: str,
        new_locator: str,
        score: float,
        top_candidates: list[dict[str, Any]],
        result: str,
        method: str = "scoring",
        llm_reason: str = "",
    ) -> HealEvent:
        """Build a HealEvent with the current UTC ISO-8601 timestamp."""
        return cls(
            timestamp=datetime.now(timezone.utc).isoformat(),
            test_name=test_name,
            logical_name=logical_name,
            old_locator=old_locator,
            new_locator=new_locator,
            score=score,
            top_candidates=top_candidates,
            result=result,
            method=method,
            llm_reason=llm_reason,
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert event to a JSON-serializable dictionary."""
        return asdict(self)


def load_history(path: Path = HEAL_HISTORY_FILE) -> list[dict[str, Any]]:
    """Load all healing events from JSON history file."""
    if not path.exists():
        return []
    try:
        content = path.read_text(encoding="utf-8").strip()
        if not content:
            return []
        data = json.loads(content)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to load heal history from %s: %s", path, exc)
        return []


def append_heal_event(event: HealEvent, path: Path = HEAL_HISTORY_FILE) -> None:
    """Append a HealEvent to the JSON history file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    history = load_history(path)
    history.append(event.to_dict())
    _atomic_write_json(path, history)
    logger.debug("Appended %s event for '%s' to %s", event.result, event.logical_name, path)


def _atomic_write_json(path: Path, data: Any) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def clear_history(path: Path = HEAL_HISTORY_FILE) -> None:
    """Reset the heal history JSON file to an empty list."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[]", encoding="utf-8")
