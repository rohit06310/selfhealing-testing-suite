"""SmartPage wrapper around Playwright's synchronous Page with self-healing actions."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TypeVar

from playwright.sync_api import (
    Error as PlaywrightError,
    Frame,
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)

from healtest.config import DEFAULT_TIMEOUT_MS
from healtest.fingerprint import capture_fingerprint, load_fingerprint, save_fingerprint
from healtest.healer import Healer, HealResult, HealingFailedError

logger = logging.getLogger(__name__)
T = TypeVar("T")


def _resolve_frame(page: Page, frame_url: str) -> Frame:
    """Return the Frame matching *frame_url*, or the main frame if empty."""
    if not frame_url:
        return page.main_frame
    for f in page.frames:
        if f.url == frame_url or f.name == frame_url:
            return f
    return page.main_frame


class SmartPage:
    """Wraps a Playwright Page to provide self-healing click, fill, and get_text."""

    def __init__(
        self,
        page: Page,
        test_name: str = "unknown",
        healer: Healer | None = None,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
        on_heal: Callable[[str, HealResult], None] | None = None,
    ) -> None:
        self.page = page
        self.test_name = test_name
        self.healer = healer or Healer()
        self.timeout_ms = timeout_ms
        self.on_heal = on_heal
        self.healed_elements: list[str] = []

    def goto(self, url: str) -> None:
        """Navigate to the specified URL."""
        self.page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)

    def click(self, locator: str, name: str) -> None:
        """Click the element identified by locator, healing via logical name on failure."""
        self._execute_with_healing(
            locator=self.page.locator(locator),
            locator_description=locator,
            logical_name=name,
            action=lambda loc: loc.click(timeout=self.timeout_ms),
        )

    def fill(self, locator: str, value: str, name: str) -> None:
        """Fill an input element identified by locator, healing via logical name on failure."""
        self._execute_with_healing(
            locator=self.page.locator(locator),
            locator_description=locator,
            logical_name=name,
            action=lambda loc: loc.fill(value, timeout=self.timeout_ms),
        )

    def get_text(self, locator: str, name: str) -> str:
        """Return the inner text of the element, healing via logical name on failure."""
        return self._execute_with_healing(
            locator=self.page.locator(locator),
            locator_description=locator,
            logical_name=name,
            action=lambda loc: loc.inner_text(timeout=self.timeout_ms),
        )

    def click_by_role(
        self, role: str, accessible_name: str | None, name: str
    ) -> None:
        """Click by accessible role and name, with the same healing behavior as click()."""
        self._execute_with_healing(
            locator=self.page.get_by_role(role, name=accessible_name),
            locator_description=f"role={role}[name={accessible_name!r}]",
            logical_name=name,
            action=lambda loc: loc.click(timeout=self.timeout_ms),
        )

    def click_text(self, text: str, name: str) -> None:
        """Click an element by visible text."""
        self._execute_with_healing(
            locator=self.page.get_by_text(text),
            locator_description=f"text={text!r}",
            logical_name=name,
            action=lambda loc: loc.click(timeout=self.timeout_ms),
        )

    def fill_by_label(self, label: str, value: str, name: str) -> None:
        """Fill a form control by its associated accessible label."""
        self._execute_with_healing(
            locator=self.page.get_by_label(label),
            locator_description=f"label={label!r}",
            logical_name=name,
            action=lambda loc: loc.fill(value, timeout=self.timeout_ms),
        )

    def fill_by_placeholder(self, placeholder: str, value: str, name: str) -> None:
        """Fill a form control by placeholder text."""
        self._execute_with_healing(
            locator=self.page.get_by_placeholder(placeholder),
            locator_description=f"placeholder={placeholder!r}",
            logical_name=name,
            action=lambda loc: loc.fill(value, timeout=self.timeout_ms),
        )

    def fill_by_test_id(self, test_id: str, value: str, name: str) -> None:
        """Fill a form control by its configured test-id attribute."""
        self._execute_with_healing(
            locator=self.page.get_by_test_id(test_id),
            locator_description=f"test_id={test_id!r}",
            logical_name=name,
            action=lambda loc: loc.fill(value, timeout=self.timeout_ms),
        )

    def get_text_by_role(
        self, role: str, accessible_name: str | None, name: str
    ) -> str:
        """Read text from an element identified by accessible role and name."""
        return self._execute_with_healing(
            locator=self.page.get_by_role(role, name=accessible_name),
            locator_description=f"role={role}[name={accessible_name!r}]",
            logical_name=name,
            action=lambda loc: loc.inner_text(timeout=self.timeout_ms),
        )

    def _execute_with_healing(
        self,
        locator: Locator,
        locator_description: str,
        logical_name: str,
        action: Callable[[Locator], T],
    ) -> T:
        try:
            locator.first.wait_for(state="visible", timeout=self.timeout_ms)
            fp = capture_fingerprint(locator)
        except (PlaywrightTimeoutError, PlaywrightError) as original_exc:
            logger.warning(
                "Locator '%s' failed for '%s' in test '%s': %s",
                locator_description, logical_name, self.test_name, original_exc,
            )
            stored = load_fingerprint(
                logical_name, path=self.healer.fingerprints_path
            )
            if stored is None:
                raise original_exc

            heal_result = self.healer.heal(
                page=self.page,
                old_locator=locator_description,
                logical_name=logical_name,
                test_name=self.test_name,
            )
            if not heal_result.healed:
                raise HealingFailedError(heal_result.reason) from original_exc

            self.healed_elements.append(logical_name)
            if self.on_heal is not None:
                self.on_heal(logical_name, heal_result)

            # Retry in the correct frame (may be an iframe)
            frame = _resolve_frame(self.page, heal_result.frame_url)
            healed_loc = frame.locator(heal_result.new_locator)
            return action(healed_loc)

        # Do not reinterpret a failed action (for example, filling a non-input
        # or clicking an obstructed element) as a locator failure.
        result = action(locator)
        import healtest.config as _cfg

        if _cfg.UPDATE_BASELINE or load_fingerprint(
            logical_name, path=self.healer.fingerprints_path
        ) is None:
            save_fingerprint(logical_name, fp, path=self.healer.fingerprints_path)
        return result
