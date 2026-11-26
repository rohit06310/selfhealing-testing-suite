"""Reusable pytest fixtures and reporting hooks for installed HealTest projects."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Page, sync_playwright

import healtest.config as _cfg
from healtest.config import (
    HEAL_HISTORY_FILE,
    HEAL_REPORT_HTML_FILE,
    HEAL_SUMMARY_MD_FILE,
    RESET_HISTORY_ON_RUN,
    get_base_url,
)
from healtest.healer import HealResult
from healtest.history import clear_history
from healtest.reporter import generate_html_report, generate_markdown_summary
from healtest.smart_page import SmartPage


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register HealTest CLI options."""
    group = parser.getgroup("healtest")
    group.addoption(
        "--update-baseline",
        action="store_true",
        default=False,
        help="Refresh stored element fingerprints in data/fingerprints.json.",
    )


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Apply CLI baseline flag and optionally clear audit history at run start."""
    if config.getoption("--update-baseline", default=False):
        _cfg.UPDATE_BASELINE = True
    if RESET_HISTORY_ON_RUN:
        clear_history(HEAL_HISTORY_FILE)


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    """Launch the configured Playwright browser for the test session."""
    with sync_playwright() as pw:
        browser_name = os.environ.get("HEALTEST_BROWSER", "chromium").strip().lower()
        if browser_name not in ("chromium", "firefox", "webkit"):
            raise pytest.UsageError(
                f"Unsupported HEALTEST_BROWSER={browser_name!r}; "
                "choose chromium, firefox, or webkit."
            )
        browser_type = getattr(pw, browser_name)
        browser_instance = browser_type.launch(
            headless=os.environ.get("HEALTEST_HEADED", "").lower()
            not in ("1", "true", "yes"),
        )
        try:
            yield browser_instance
        finally:
            browser_instance.close()


@pytest.fixture()
def page(browser: Browser) -> Iterator[Page]:
    """Provide an isolated browser context and page for each test."""
    storage_state = os.environ.get("HEALTEST_STORAGE_STATE")
    context = browser.new_context(
        storage_state=storage_state if storage_state else None,
    )
    try:
        yield context.new_page()
    finally:
        context.close()


@pytest.fixture()
def smart_page(page: Page, request: pytest.FixtureRequest) -> SmartPage:
    """Provide a SmartPage wrapper bound to the current test name and JUnit tagging."""
    healed_names: list[str] = []

    def _on_heal(logical_name: str, heal_result: HealResult) -> None:
        if not healed_names:
            request.node.user_properties.append(("healtest_status", "healed"))
        healed_names.append(f"{logical_name}({heal_result.method}:{heal_result.score:.2f})")
        # Replace/update the detail property cleanly
        request.node.user_properties = [
            prop for prop in request.node.user_properties
            if prop[0] != "healtest_healed_elements"
        ]
        request.node.user_properties.append(
            ("healtest_healed_elements", ", ".join(healed_names))
        )

    return SmartPage(page=page, test_name=request.node.name, on_heal=_on_heal)


@pytest.fixture()
def app_url() -> str:
    """Return HEALTEST_BASE_URL or the configured demo app URL."""
    return get_base_url()


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """Refresh HTML and Markdown audit reports as each test finishes."""
    if report.when == "teardown":
        generate_html_report(
            history_path=HEAL_HISTORY_FILE,
            report_path=HEAL_REPORT_HTML_FILE,
        )
        generate_markdown_summary(
            history_path=HEAL_HISTORY_FILE,
            summary_path=HEAL_SUMMARY_MD_FILE,
        )


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Generate HTML + Markdown reports and print the HealTest summary."""
    summary = generate_html_report(
        history_path=HEAL_HISTORY_FILE,
        report_path=HEAL_REPORT_HTML_FILE,
    )
    generate_markdown_summary(
        history_path=HEAL_HISTORY_FILE,
        summary_path=HEAL_SUMMARY_MD_FILE,
    )
    terminalreporter.write_sep("=", "HealTest AI Summary")
    terminalreporter.write_line(f"Total heals      : {summary.healed_count}")
    terminalreporter.write_line(f"Heals by scoring : {summary.heals_by_scoring}")
    terminalreporter.write_line(f"Heals by LLM     : {summary.heals_by_llm}")
    terminalreporter.write_line(f"Rejected heals   : {summary.rejected_count}")
    terminalreporter.write_line(f"Average score    : {summary.average_score:.4f}")
    terminalreporter.write_line(f"HTML report      : {HEAL_REPORT_HTML_FILE}")
    terminalreporter.write_line(f"Markdown summary : {HEAL_SUMMARY_MD_FILE}")
    terminalreporter.write_line(f"History JSON     : {HEAL_HISTORY_FILE}")
