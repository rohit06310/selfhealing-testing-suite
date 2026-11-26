"""Element fingerprint capture and JSON persistence."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Locator

from healtest.config import FINGERPRINTS_FILE

logger = logging.getLogger(__name__)

# JavaScript snippet executed in the browser to extract an element's attributes.
_EXTRACT_FINGERPRINT_JS = """
(el) => {
    const parentTags = [];
    let current = el.parentElement;
    while (current && current.tagName) {
        parentTags.unshift(current.tagName.toLowerCase());
        current = current.parentElement;
    }
    const text = (el.innerText || el.textContent || "").trim();
    const classes = el.className && typeof el.className === "string"
        ? el.className.trim().split(/\\s+/).filter(Boolean)
        : [];
    const rect = el.getBoundingClientRect();
    const vw = window.innerWidth || 1;
    const vh = window.innerHeight || 1;
    return {
        tag: el.tagName ? el.tagName.toLowerCase() : "",
        id: el.id || "",
        classes: classes,
        text: text.slice(0, 200),
        role: el.getAttribute("role") || "",
        name: el.getAttribute("name") || "",
        placeholder: el.getAttribute("placeholder") || "",
        aria_label: el.getAttribute("aria-label") || "",
        type: el.getAttribute("type") || "",
        parent_path: parentTags.join(" > "),
        bbox: {
            x: rect.x,
            y: rect.y,
            width: rect.width,
            height: rect.height,
            rel_x: rect.x / vw,
            rel_y: rect.y / vh
        }
    };
}
"""


@dataclass
class BoundingBox:
    """Absolute and viewport-relative bounding box of a DOM element."""

    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    rel_x: float = 0.0
    rel_y: float = 0.0

    def to_dict(self) -> dict[str, float]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> BoundingBox | None:
        """Return a BoundingBox from dict, or None if data is missing."""
        if not data or not isinstance(data, dict):
            return None
        return cls(
            x=float(data.get("x", 0.0)),
            y=float(data.get("y", 0.0)),
            width=float(data.get("width", 0.0)),
            height=float(data.get("height", 0.0)),
            rel_x=float(data.get("rel_x", 0.0)),
            rel_y=float(data.get("rel_y", 0.0)),
        )


@dataclass
class ElementFingerprint:
    """Serializable representation of a DOM element's identifying attributes."""

    tag: str = ""
    id: str = ""
    classes: list[str] = field(default_factory=list)
    text: str = ""
    role: str = ""
    name: str = ""
    placeholder: str = ""
    aria_label: str = ""
    type: str = ""
    parent_path: str = ""
    bbox: BoundingBox | None = None
    frame_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Convert fingerprint to a JSON-serializable dictionary."""
        d = asdict(self)
        # bbox may be None for legacy fingerprints
        if self.bbox is None:
            d.pop("bbox", None)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ElementFingerprint:
        """Create an ElementFingerprint from a dictionary."""
        bbox_raw = data.get("bbox")
        return cls(
            tag=str(data.get("tag", "")),
            id=str(data.get("id", "")),
            classes=list(data.get("classes", [])),
            text=str(data.get("text", "")),
            role=str(data.get("role", "")),
            name=str(data.get("name", "")),
            placeholder=str(data.get("placeholder", "")),
            aria_label=str(data.get("aria_label", "")),
            type=str(data.get("type", "")),
            parent_path=str(data.get("parent_path", "")),
            bbox=BoundingBox.from_dict(bbox_raw),
            frame_url=str(data.get("frame_url", "")),
        )


def capture_fingerprint(locator: Locator) -> ElementFingerprint:
    """Extract an ElementFingerprint from the first element matched by locator."""
    raw: dict[str, Any] = locator.first.evaluate(_EXTRACT_FINGERPRINT_JS)
    return ElementFingerprint.from_dict(raw)


def load_all_fingerprints(path: Path = FINGERPRINTS_FILE) -> dict[str, dict[str, Any]]:
    """Load all stored fingerprints from JSON file."""
    if not path.exists():
        return {}
    try:
        content = path.read_text(encoding="utf-8").strip()
        if not content:
            return {}
        data = json.loads(content)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to load fingerprints from %s: %s", path, exc)
        return {}


def load_fingerprint(
    logical_name: str, path: Path = FINGERPRINTS_FILE
) -> ElementFingerprint | None:
    """Load a single stored fingerprint by logical name, or None if missing."""
    data = load_all_fingerprints(path)
    entry = data.get(logical_name)
    if not isinstance(entry, dict):
        return None
    return ElementFingerprint.from_dict(entry)


def save_fingerprint(
    logical_name: str,
    fingerprint: ElementFingerprint,
    path: Path = FINGERPRINTS_FILE,
) -> None:
    """Persist or update a fingerprint under its logical name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = load_all_fingerprints(path)
    data[logical_name] = fingerprint.to_dict()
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
    logger.debug("Saved fingerprint for '%s' to %s", logical_name, path)
