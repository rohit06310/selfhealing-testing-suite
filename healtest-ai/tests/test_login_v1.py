"""Baseline login test against demo app v1 (learns and stores fingerprints)."""

from __future__ import annotations

from healtest.config import get_app_url
from healtest.smart_page import SmartPage


def test_login_flow_v1(smart_page: SmartPage) -> None:
    """Run login flow on v1 using original locators and store fingerprints."""
    smart_page.goto(get_app_url())
    smart_page.fill("#username-input", "alice", name="login_username")
    smart_page.fill("#password-input", "secret123", name="login_password")
    smart_page.click("#login-btn", name="login_submit")

    welcome_text = smart_page.get_text("#welcome-msg", name="welcome_message")
    assert "Welcome, alice!" in welcome_text
