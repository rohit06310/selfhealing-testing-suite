"""Unit tests for LLM fallback response parsing, mocked HTTP calls, and uncertain-band routing."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from healtest.candidates import CandidateElement
from healtest.fingerprint import ElementFingerprint, save_fingerprint
from healtest.healer import Healer, HealingFailedError
from healtest.llm_fallback import parse_llm_response, query_llm
from healtest.validator import ValidationResult


def test_parse_llm_response_accepts_strict_json() -> None:
    """Strict JSON with valid choice, confidence, and reason should parse cleanly."""
    parsed = parse_llm_response(
        '{"choice": 1, "confidence": 0.82, "reason": "Attributes match"}'
    )
    assert parsed == {
        "choice": 1,
        "confidence": 0.82,
        "reason": "Attributes match",
    }


def test_parse_llm_response_accepts_surrounding_text() -> None:
    """JSON embedded inside prose or markdown fences should still be extracted."""
    parsed = parse_llm_response(
        'Result: {"choice": -1, "confidence": 0.95, "reason": "No match"}'
    )
    assert parsed is not None
    assert parsed["choice"] == -1
    assert parsed["confidence"] == 0.95


def test_parse_llm_response_rejects_invalid_json_and_bad_fields() -> None:
    """Malformed JSON, empty responses, and non-numeric fields should return None."""
    assert parse_llm_response("") is None
    assert parse_llm_response("not json") is None
    assert parse_llm_response('{"choice": "first", "confidence": "high"}') is None
    assert parse_llm_response('{"reason": "missing keys"}') is None


def test_query_llm_handles_valid_json_mock() -> None:
    """Mocked Ollama HTTP call returning valid JSON should return parsed dict."""
    stored = ElementFingerprint(tag="button", text="Buy Now", id="buy-btn")
    cand = CandidateElement(
        fingerprint=ElementFingerprint(tag="button", text="Checkout", id="pay-cta"),
        locator_str="#pay-cta",
        index=0,
    )
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "response": '{"choice": 0, "confidence": 0.88, "reason": "Buy Now evolved to Checkout"}'
    }
    mock_resp.raise_for_status.return_value = None

    with patch("requests.post", return_value=mock_resp) as post_mock:
        res = query_llm(stored, [(0.62, cand)])

    assert post_mock.called
    assert res == {
        "choice": 0,
        "confidence": 0.88,
        "reason": "Buy Now evolved to Checkout",
    }


def test_query_llm_handles_timeout_and_connection_error() -> None:
    """Timeouts and connection errors must never crash and must return None."""
    stored = ElementFingerprint(tag="button", text="Buy Now")
    cand = CandidateElement(
        fingerprint=ElementFingerprint(tag="button", text="Checkout"),
        locator_str="#pay-cta",
        index=0,
    )

    with patch("requests.post", side_effect=requests.exceptions.Timeout("timed out")):
        assert query_llm(stored, [(0.62, cand)]) is None

    with patch("requests.post", side_effect=requests.exceptions.ConnectionError("offline")):
        assert query_llm(stored, [(0.62, cand)]) is None


def test_query_llm_handles_invalid_json_response() -> None:
    """Invalid JSON returned by Ollama must safely return None."""
    stored = ElementFingerprint(tag="button", text="Buy Now")
    cand = CandidateElement(
        fingerprint=ElementFingerprint(tag="button", text="Checkout"),
        locator_str="#pay-cta",
        index=0,
    )
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"response": "Sorry, I cannot help with that."}
    mock_resp.raise_for_status.return_value = None

    with patch("requests.post", return_value=mock_resp):
        assert query_llm(stored, [(0.62, cand)]) is None


def _make_healer(tmp_path: Path, enable_llm: bool = True) -> tuple[Healer, Path, Path]:
    fp_path = tmp_path / "fingerprints.json"
    hist_path = tmp_path / "heal_history.json"
    save_fingerprint(
        "cta_btn",
        ElementFingerprint(tag="button", id="buy-btn", text="Buy Now", type="button"),
        path=fp_path,
    )
    healer = Healer(
        fingerprints_path=fp_path,
        history_path=hist_path,
        enable_llm_fallback=enable_llm,
    )
    return healer, fp_path, hist_path


def test_uncertain_band_routes_to_llm_and_heals(tmp_path: Path) -> None:
    """Scores in [0.55, 0.74] should invoke LLM and heal when valid + confident."""
    healer, _, _ = _make_healer(tmp_path, enable_llm=True)
    cand = CandidateElement(
        fingerprint=ElementFingerprint(tag="button", id="checkout-cta", text="Checkout", type="button"),
        locator_str="#checkout-cta",
        index=0,
    )
    fake_page = MagicMock()

    with (
        patch("healtest.healer.collect_candidates", return_value=[cand]),
        patch("healtest.healer.score_candidate", return_value=0.64),
        patch(
            "healtest.llm_fallback.query_llm",
            return_value={"choice": 0, "confidence": 0.90, "reason": "Same CTA button"},
        ) as llm_mock,
        patch(
            "healtest.healer.validate_candidate",
            return_value=ValidationResult(is_valid=True, reason="OK"),
        ),
    ):
        result = healer.heal(fake_page, "#buy-btn", "cta_btn", test_name="test_llm")

    assert llm_mock.called
    assert result.healed is True
    assert result.method == "llm"
    assert result.new_locator == "#checkout-cta"
    assert result.llm_reason == "Same CTA button"


def test_uncertain_band_disabled_does_not_call_llm(tmp_path: Path) -> None:
    """When enable_llm_fallback=False, uncertain-band scores must reject without calling LLM."""
    healer, _, _ = _make_healer(tmp_path, enable_llm=False)
    cand = CandidateElement(
        fingerprint=ElementFingerprint(tag="button", id="checkout-cta", text="Checkout"),
        locator_str="#checkout-cta",
        index=0,
    )
    fake_page = MagicMock()

    with (
        patch("healtest.healer.collect_candidates", return_value=[cand]),
        patch("healtest.healer.score_candidate", return_value=0.64),
        patch("healtest.llm_fallback.query_llm") as llm_mock,
        pytest.raises(HealingFailedError),
    ):
        healer.heal(fake_page, "#buy-btn", "cta_btn", test_name="test_llm_disabled")

    assert not llm_mock.called


def test_uncertain_band_rejects_wrong_index_and_low_confidence(tmp_path: Path) -> None:
    """Out-of-range index, -1 choice, or low confidence from LLM must reject safely."""
    healer, _, _ = _make_healer(tmp_path, enable_llm=True)
    cand = CandidateElement(
        fingerprint=ElementFingerprint(tag="button", id="checkout-cta", text="Checkout"),
        locator_str="#checkout-cta",
        index=0,
    )
    fake_page = MagicMock()

    # Out-of-range index
    with (
        patch("healtest.healer.collect_candidates", return_value=[cand]),
        patch("healtest.healer.score_candidate", return_value=0.64),
        patch(
            "healtest.llm_fallback.query_llm",
            return_value={"choice": 99, "confidence": 0.95, "reason": "Wrong index"},
        ),
        pytest.raises(HealingFailedError, match="out of range"),
    ):
        healer.heal(fake_page, "#buy-btn", "cta_btn")

    # Low confidence
    with (
        patch("healtest.healer.collect_candidates", return_value=[cand]),
        patch("healtest.healer.score_candidate", return_value=0.64),
        patch(
            "healtest.llm_fallback.query_llm",
            return_value={"choice": 0, "confidence": 0.45, "reason": "Unsure"},
        ),
        pytest.raises(HealingFailedError, match="LLM confidence"),
    ):
        healer.heal(fake_page, "#buy-btn", "cta_btn")

    # Choice == -1
    with (
        patch("healtest.healer.collect_candidates", return_value=[cand]),
        patch("healtest.healer.score_candidate", return_value=0.64),
        patch(
            "healtest.llm_fallback.query_llm",
            return_value={"choice": -1, "confidence": 0.92, "reason": "None match"},
        ),
        pytest.raises(HealingFailedError, match="no candidate is a match"),
    ):
        healer.heal(fake_page, "#buy-btn", "cta_btn")


def test_above_threshold_skips_llm_and_below_band_skips_llm(tmp_path: Path) -> None:
    """Scores >= 0.75 heal via scoring without LLM; scores < 0.55 reject without LLM."""
    healer, _, _ = _make_healer(tmp_path, enable_llm=True)
    cand = CandidateElement(
        fingerprint=ElementFingerprint(tag="button", id="buy-btn", text="Buy Now"),
        locator_str="#buy-btn",
        index=0,
    )
    fake_page = MagicMock()

    # Above threshold -> scoring only
    with (
        patch("healtest.healer.collect_candidates", return_value=[cand]),
        patch("healtest.healer.score_candidate", return_value=0.85),
        patch("healtest.llm_fallback.query_llm") as llm_mock,
        patch(
            "healtest.healer.validate_candidate",
            return_value=ValidationResult(is_valid=True, reason="OK"),
        ),
    ):
        res = healer.heal(fake_page, "#old", "cta_btn")
        assert res.method == "scoring"
        assert not llm_mock.called

    # Below uncertain band -> reject without calling LLM
    with (
        patch("healtest.healer.collect_candidates", return_value=[cand]),
        patch("healtest.healer.score_candidate", return_value=0.35),
        patch("healtest.llm_fallback.query_llm") as llm_mock,
        pytest.raises(HealingFailedError),
    ):
        healer.heal(fake_page, "#old", "cta_btn")
    assert not llm_mock.called
