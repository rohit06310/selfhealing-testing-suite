"""Validation checks for healed locators (uniqueness, visibility, enabled state)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from playwright.sync_api import Frame, Page

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Outcome of validating a candidate locator on the live page."""

    is_valid: bool
    reason: str


def _get_frame(page: Page, frame_url: str) -> Frame | None:
    """Resolve a frame by URL.  Returns the main frame when frame_url is empty."""
    if not frame_url:
        return page.main_frame
    for f in page.frames:
        if f.url == frame_url or f.name == frame_url:
            return f
    return None


def validate_candidate(
    page: Page, locator_str: str, frame_url: str = ""
) -> ValidationResult:
    """Verify that locator_str matches exactly one visible, enabled element.

    When *frame_url* is non-empty the locator is resolved inside that iframe
    instead of the main frame.
    """
    if not locator_str.strip():
        return ValidationResult(is_valid=False, reason="Empty locator string")

    frame = _get_frame(page, frame_url)
    if frame is None:
        return ValidationResult(
            is_valid=False,
            reason=f"Frame '{frame_url}' not found on page",
        )

    locator = frame.locator(locator_str)
    count = locator.count()
    if count != 1:
        reason = f"Expected exactly 1 match for '{locator_str}', found {count}"
        logger.debug("Validation failed: %s", reason)
        return ValidationResult(is_valid=False, reason=reason)

    if not locator.is_visible():
        reason = f"Matched element '{locator_str}' is not visible"
        logger.debug("Validation failed: %s", reason)
        return ValidationResult(is_valid=False, reason=reason)

    if not locator.is_enabled():
        reason = f"Matched element '{locator_str}' is not enabled"
        logger.debug("Validation failed: %s", reason)
        return ValidationResult(is_valid=False, reason=reason)

    return ValidationResult(is_valid=True, reason="OK")
