"""Local LLM fallback via Ollama REST API for uncertain-band healing decisions."""

from __future__ import annotations

import json
import logging
from typing import Any

from healtest.candidates import CandidateElement
from healtest.config import OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT_S
from healtest.fingerprint import ElementFingerprint

logger = logging.getLogger(__name__)


def _build_prompt(
    stored: ElementFingerprint,
    top_candidates: list[tuple[float, CandidateElement]],
) -> str:
    """Build a compact prompt for the LLM describing the stored element and candidates."""
    stored_desc = {
        "tag": stored.tag,
        "id": stored.id,
        "text": stored.text[:100],
        "role": stored.role,
        "classes": stored.classes[:5],
        "name": stored.name,
        "placeholder": stored.placeholder,
        "aria_label": stored.aria_label,
        "type": stored.type,
        "parent_path": stored.parent_path,
    }

    cands = []
    for idx, (score, cand) in enumerate(top_candidates):
        cands.append({
            "index": idx,
            "score": round(score, 4),
            "tag": cand.fingerprint.tag,
            "id": cand.fingerprint.id,
            "text": cand.fingerprint.text[:100],
            "role": cand.fingerprint.role,
            "classes": cand.fingerprint.classes[:5],
            "aria_label": cand.fingerprint.aria_label,
            "parent_path": cand.fingerprint.parent_path,
        })

    return (
        "You are an expert DOM element matcher for UI test self-healing.\n"
        "A test locator failed. Below is the STORED fingerprint of the original element "
        "and the top candidate elements found on the current page.\n\n"
        f"STORED ELEMENT:\n{json.dumps(stored_desc)}\n\n"
        f"CANDIDATES:\n{json.dumps(cands)}\n\n"
        "Which candidate (if any) is the same logical element as the stored one?\n"
        'Reply with STRICT JSON only: {"choice": <index 0-based or -1 if none>, '
        '"confidence": <0.0 to 1.0>, "reason": "<one sentence>"}\n'
        "Do not include any other text."
    )


def parse_llm_response(text: str) -> dict[str, Any] | None:
    """Safely parse the LLM response JSON.  Returns None on any failure."""
    if not text or not text.strip():
        return None

    # Try to find JSON in the response (may have surrounding text)
    cleaned = text.strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        logger.warning("LLM response has no JSON object: %s", cleaned[:200])
        return None

    json_str = cleaned[start : end + 1]
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as exc:
        logger.warning("LLM returned invalid JSON: %s (%s)", json_str[:200], exc)
        return None

    if not isinstance(data, dict):
        return None

    # Validate required fields
    choice = data.get("choice")
    confidence = data.get("confidence")
    if choice is None or confidence is None:
        logger.warning("LLM JSON missing 'choice' or 'confidence': %s", data)
        return None

    try:
        choice = int(choice)
        confidence = float(confidence)
    except (ValueError, TypeError):
        logger.warning("LLM JSON has non-numeric choice/confidence: %s", data)
        return None

    return {
        "choice": choice,
        "confidence": max(0.0, min(1.0, confidence)),
        "reason": str(data.get("reason", "")),
    }


def query_llm(
    stored: ElementFingerprint,
    top_candidates: list[tuple[float, CandidateElement]],
) -> dict[str, Any] | None:
    """Query Ollama and return parsed result, or None on any failure.

    This function never raises; all errors are caught and logged.
    """
    try:
        import requests  # noqa: WPS433 (dynamic import to keep it optional)
    except ImportError:
        logger.warning("'requests' package not installed; LLM fallback disabled.")
        return None

    prompt = _build_prompt(stored, top_candidates)
    url = f"{OLLAMA_BASE_URL}/api/generate"
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.1, "num_predict": 256},
    }

    try:
        resp = requests.post(url, json=payload, timeout=OLLAMA_TIMEOUT_S)
        resp.raise_for_status()
        body = resp.json()
        raw_text = body.get("response", "")
        logger.debug("LLM raw response: %s", raw_text[:500])
        return parse_llm_response(raw_text)
    except requests.exceptions.ConnectionError:
        logger.warning("Ollama is not running at %s; LLM fallback skipped.", url)
        return None
    except requests.exceptions.Timeout:
        logger.warning("Ollama request timed out after %ds.", OLLAMA_TIMEOUT_S)
        return None
    except Exception as exc:
        logger.warning("LLM fallback failed: %s", exc)
        return None
