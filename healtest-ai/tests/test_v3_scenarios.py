"""End-to-end tests for demo_app/v3 hard healing scenarios."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from healtest.config import get_app_url
from healtest.fingerprint import BoundingBox, ElementFingerprint, save_fingerprint
from healtest.healer import Healer, HealingFailedError
from healtest.smart_page import SmartPage


def _seed_v3_baselines(fp_path: Path) -> None:
    """Seed baseline fingerprints representing pre-refactor v3 elements."""
    save_fingerprint(
        "v3_buy_button",
        ElementFingerprint(
            tag="button",
            id="buy-now-btn",
            classes=["btn", "purchase-btn"],
            text="Buy Now",
            role="button",
            type="button",
            parent_path="html > body > main > div > section > div",
            bbox=BoundingBox(x=56, y=156, width=110, height=38, rel_x=0.04, rel_y=0.22),
        ),
        path=fp_path,
    )
    save_fingerprint(
        "v3_support_link",
        ElementFingerprint(
            tag="a",
            id="support-link",
            classes=["nav-link", "help-link"],
            text="Customer Support",
            role="link",
            aria_label="Customer Support",
            parent_path="html > body > header > nav",
            bbox=BoundingBox(x=40, y=20, width=140, height=24, rel_x=0.03, rel_y=0.03),
        ),
        path=fp_path,
    )
    save_fingerprint(
        "v3_save_button",
        ElementFingerprint(
            tag="button",
            id="save-btn",
            classes=["secondary-btn"],
            text="Save",
            role="button",
            name="action",
            type="button",
            parent_path="html > body > main > div > section > div",
            bbox=BoundingBox(x=400, y=160, width=100, height=36, rel_x=0.35, rel_y=0.22),
        ),
        path=fp_path,
    )


def test_v3_buy_now_to_checkout_resolved_by_llm(
    smart_page: SmartPage, tmp_path: Path
) -> None:
    """'Buy Now' -> 'Checkout' lands in the uncertain band and heals via LLM."""
    fp_path = tmp_path / "fp.json"
    _seed_v3_baselines(fp_path)
    smart_page.healer = Healer(
        fingerprints_path=fp_path,
        history_path=smart_page.healer.history_path,
        enable_llm_fallback=True,
    )

    smart_page.goto(get_app_url("v3"))
    smart_page.page.wait_for_timeout(300)

    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "response": '{"choice": 0, "confidence": 0.91, "reason": "Buy Now evolved to Checkout CTA"}'
    }
    mock_resp.raise_for_status.return_value = None

    with patch("requests.post", return_value=mock_resp):
        smart_page.click("#buy-now-btn", name="v3_buy_button")

    assert "Proceeding to checkout!" in smart_page.page.locator("#cart-status").inner_text()


def test_v3_buy_now_to_checkout_rejected_when_llm_disabled(
    smart_page: SmartPage, tmp_path: Path
) -> None:
    """Without LLM fallback, uncertain-band 'Buy Now' -> 'Checkout' does not auto-heal."""
    fp_path = tmp_path / "fp.json"
    _seed_v3_baselines(fp_path)
    smart_page.healer = Healer(
        fingerprints_path=fp_path,
        history_path=smart_page.healer.history_path,
        enable_llm_fallback=False,
    )

    smart_page.goto(get_app_url("v3"))
    smart_page.page.wait_for_timeout(300)

    with pytest.raises(HealingFailedError):
        smart_page.click("#buy-now-btn", name="v3_buy_button")


def test_v3_moved_element_heals_via_scoring(
    smart_page: SmartPage, tmp_path: Path
) -> None:
    """An element moved from header to footer should still heal via scoring."""
    fp_path = tmp_path / "fp.json"
    _seed_v3_baselines(fp_path)
    smart_page.healer = Healer(
        fingerprints_path=fp_path,
        history_path=smart_page.healer.history_path,
        enable_llm_fallback=False,
    )

    smart_page.goto(get_app_url("v3"))
    smart_page.page.wait_for_timeout(300)

    smart_page.click("#support-link", name="v3_support_link")
    assert "Support opened" in smart_page.page.locator("#support-status").inner_text()


def test_v3_iframe_form_heals_from_baseline(smart_page: SmartPage) -> None:
    """Iframe form inside v3 heals using committed baseline iframe fingerprints."""
    smart_page.goto(get_app_url("v3"))
    smart_page.page.wait_for_timeout(400)

    smart_page.fill("#iframe-user", "carol", name="iframe_username")
    smart_page.fill("#iframe-pass", "secret99", name="iframe_password")
    smart_page.click("#iframe-submit", name="iframe_submit")

    welcome = (
        smart_page.page.frame_locator("#v3-auth-frame")
        .locator("#v3-frame-welcome")
        .inner_text()
    )
    assert "Iframe Welcome, carol!" in welcome


def test_v3_ambiguous_similar_buttons_rejected(
    smart_page: SmartPage, tmp_path: Path
) -> None:
    """Two nearly identical buttons ('Save Draft' vs 'Save Final') must NOT wrong-heal."""
    fp_path = tmp_path / "fp.json"
    _seed_v3_baselines(fp_path)
    smart_page.healer = Healer(
        fingerprints_path=fp_path,
        history_path=smart_page.healer.history_path,
        enable_llm_fallback=True,
    )

    smart_page.goto(get_app_url("v3"))
    smart_page.page.wait_for_timeout(300)

    # Even if LLM is consulted, returning -1 rejects ambiguity cleanly;
    # if score >= threshold, margin check rejects without calling LLM.
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "response": '{"choice": -1, "confidence": 0.90, "reason": "Ambiguous between Save Draft and Save Final"}'
    }
    mock_resp.raise_for_status.return_value = None

    with patch("requests.post", return_value=mock_resp), pytest.raises(HealingFailedError):
        smart_page.click("#save-btn", name="v3_save_button")
