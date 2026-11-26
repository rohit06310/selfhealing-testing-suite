"""Self-healing login test against demo app v2 using v1 locators."""

from __future__ import annotations

import os

from healtest.config import get_app_url
from healtest.smart_page import SmartPage


def test_login_flow_v2_heals(smart_page: SmartPage) -> None:
    """Run the same v1 locators against v2 and verify HealTest AI heals them."""
    version = os.environ.get("APP_VERSION", "v2")
    smart_page.goto(get_app_url(version))
    smart_page.fill("#username-input", "alice", name="login_username")
    smart_page.fill("#password-input", "secret123", name="login_password")
    smart_page.click("#login-btn", name="login_submit")

    welcome_text = smart_page.get_text("#welcome-msg", name="welcome_message")
    assert "Welcome, alice!" in welcome_text
