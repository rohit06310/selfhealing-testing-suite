"""Test self-healing inside an iframe: learn on iframe/index.html, heal on iframe_v2."""

from __future__ import annotations

from pathlib import Path

from healtest.config import DEMO_APP_DIR
from healtest.smart_page import SmartPage


def _iframe_url(version: str) -> str:
    """Return file:// URL for the iframe demo page."""
    return (DEMO_APP_DIR / version / "index.html").resolve().as_uri()


def test_iframe_login_learn(smart_page: SmartPage) -> None:
    """Learn fingerprints from the iframe login form (baseline)."""
    smart_page.goto(_iframe_url("iframe"))
    # Wait for iframe to load
    smart_page.page.wait_for_timeout(500)

    # The iframe locators target the inner document elements via iframes
    iframe = smart_page.page.frame_locator("#login-frame")
    iframe.locator("#iframe-user").fill("bob", timeout=2000)
    iframe.locator("#iframe-pass").fill("pass123", timeout=2000)
    iframe.locator("#iframe-submit").click(timeout=2000)

    # Manually capture fingerprints from within the iframe
    from healtest.fingerprint import capture_fingerprint, save_fingerprint

    smart_page.page.goto(_iframe_url("iframe"), wait_until="domcontentloaded")
    smart_page.page.wait_for_timeout(500)

    frame_ref = smart_page.page.frame_locator("#login-frame")
    for locator_sel, name in [
        ("#iframe-user", "iframe_username"),
        ("#iframe-pass", "iframe_password"),
        ("#iframe-submit", "iframe_submit"),
    ]:
        loc = frame_ref.locator(locator_sel)
        fp = capture_fingerprint(loc)
        save_fingerprint(name, fp, path=smart_page.healer.fingerprints_path)


def test_iframe_login_heals(smart_page: SmartPage) -> None:
    """Use v1 iframe locators against the v2 iframe page and expect healing."""
    smart_page.goto(_iframe_url("iframe_v2"))
    smart_page.page.wait_for_timeout(500)

    # These locators (#iframe-user, etc.) don't exist in iframe_v2;
    # the healer should find #user-input etc. in the iframe and heal.
    smart_page.fill("#iframe-user", "bob", name="iframe_username")
    smart_page.fill("#iframe-pass", "pass123", name="iframe_password")
    smart_page.click("#iframe-submit", name="iframe_submit")

    welcome = smart_page.page.frame_locator("#auth-frame").locator("#auth-welcome").inner_text()
    assert "Welcome, bob!" in welcome
