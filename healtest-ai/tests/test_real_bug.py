"""Negative test ensuring truly missing elements are NOT healed and fail honestly."""

from __future__ import annotations

import pytest

from healtest.config import get_app_url
from healtest.healer import HealingFailedError
from healtest.smart_page import SmartPage


def test_removed_submit_button_does_not_heal(smart_page: SmartPage) -> None:
    """Remove the submit button from the DOM and assert healing is rejected."""
    smart_page.goto(get_app_url("v1"))
    smart_page.fill("#username-input", "alice", name="login_username")
    smart_page.fill("#password-input", "secret123", name="login_password")

    # Simulate a real regression where the submit button was deleted from the UI
    smart_page.page.evaluate("document.getElementById('login-btn')?.remove()")

    with pytest.raises(HealingFailedError):
        smart_page.click("#login-btn", name="login_submit")
