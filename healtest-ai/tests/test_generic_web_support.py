"""Smoke tests for reusable locator strategies and custom ARIA controls."""

from __future__ import annotations

from healtest.config import get_app_url
from healtest.smart_page import SmartPage


def test_accessible_locator_strategies(smart_page: SmartPage) -> None:
    smart_page.goto(get_app_url("v1"))
    smart_page.fill_by_label("Username", "alice", name="generic_username")
    smart_page.fill_by_placeholder(
        "Enter password", "secret123", name="generic_password"
    )
    smart_page.click_by_role("button", "Login", name="generic_submit")
    welcome = smart_page.get_text_by_role("status", None, name="generic_welcome")
    assert "Welcome, alice!" in welcome


def test_heals_to_custom_aria_button(smart_page: SmartPage) -> None:
    smart_page.goto(get_app_url("v1"))
    smart_page.click("#login-btn", name="custom_aria_button")
    smart_page.page.set_content(
        """
        <main>
          <form>
            <div id="login-btn" class="btn btn-primary" role="button"
                 name="login" type="submit">Login</div>
          </form>
        </main>
        """
    )

    smart_page.click("#renamed-button", name="custom_aria_button")
    assert smart_page.page.locator("#login-btn").count() == 1
