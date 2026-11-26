"""Orchestrates the self-healing pipeline when a Playwright locator fails."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Page

from healtest.candidates import CandidateElement, collect_candidates
from healtest.config import (
    FINGERPRINTS_FILE,
    HEAL_HISTORY_FILE,
    HEAL_MARGIN,
    HEAL_THRESHOLD,
)
from healtest.fingerprint import ElementFingerprint, load_fingerprint, save_fingerprint
from healtest.history import HealEvent, append_heal_event
from healtest.scorer import score_candidate
from healtest.validator import validate_candidate

logger = logging.getLogger(__name__)


class HealingFailedError(RuntimeError):
    """Raised when no candidate passes the healing threshold, margin, or validation."""


@dataclass
class HealResult:
    """Outcome of a healing attempt."""

    healed: bool
    new_locator: str
    score: float
    new_fingerprint: ElementFingerprint | None
    top_candidates: list[dict[str, Any]]
    reason: str
    method: str = "scoring"  # "scoring" or "llm"
    llm_reason: str = ""
    frame_url: str = ""  # non-empty when healed element lives in an iframe


class Healer:
    """Coordinates candidate collection, scoring, validation, and history logging."""

    def __init__(
        self,
        threshold: float = HEAL_THRESHOLD,
        margin: float = HEAL_MARGIN,
        fingerprints_path: Path = FINGERPRINTS_FILE,
        history_path: Path = HEAL_HISTORY_FILE,
        enable_llm_fallback: bool | None = None,
        uncertain_low: float | None = None,
        uncertain_high: float | None = None,
        llm_min_confidence: float | None = None,
    ) -> None:
        self.threshold = threshold
        self.margin = margin
        self.fingerprints_path = fingerprints_path
        self.history_path = history_path
        self.enable_llm_fallback = enable_llm_fallback
        self.uncertain_low = uncertain_low
        self.uncertain_high = uncertain_high
        self.llm_min_confidence = llm_min_confidence

    def heal(
        self,
        page: Page,
        old_locator: str,
        logical_name: str,
        test_name: str = "unknown",
    ) -> HealResult:
        """Attempt to heal a failed locator using the stored fingerprint for logical_name.

        Returns HealResult on success, or raises HealingFailedError if healing is
        rejected (or if no stored fingerprint exists).
        """
        stored = load_fingerprint(logical_name, path=self.fingerprints_path)
        if stored is None:
            raise HealingFailedError(
                f"No stored fingerprint found for '{logical_name}'. "
                f"Original locator '{old_locator}' failed."
            )

        candidates = collect_candidates(page, stored)
        if not candidates:
            event = HealEvent.create(
                test_name=test_name,
                logical_name=logical_name,
                old_locator=old_locator,
                new_locator="",
                score=0.0,
                top_candidates=[],
                result="rejected",
            )
            append_heal_event(event, path=self.history_path)
            raise HealingFailedError(
                f"Healing rejected for '{logical_name}' (old='{old_locator}'): "
                "no compatible candidates found in DOM."
            )

        scored: list[tuple[float, CandidateElement]] = [
            (score_candidate(stored, cand.fingerprint), cand) for cand in candidates
        ]
        scored.sort(key=lambda pair: pair[0], reverse=True)

        top_3: list[dict[str, Any]] = [
            {
                "locator": cand.locator_str,
                "score": sc,
                "tag": cand.fingerprint.tag,
                "text": cand.fingerprint.text[:60],
                "id": cand.fingerprint.id,
                "frame_url": cand.frame_url,
            }
            for sc, cand in scored[:3]
        ]

        best_score, best_cand = scored[0]
        second_score = scored[1][0] if len(scored) > 1 else 0.0
        score_gap = round(best_score - second_score, 4)

        # --- LLM fallback: check uncertain band ---
        import healtest.config as _cfg

        llm_enabled = (
            _cfg.ENABLE_LLM_FALLBACK
            if self.enable_llm_fallback is None
            else self.enable_llm_fallback
        )
        band_low = (
            _cfg.UNCERTAIN_BAND_LOW
            if self.uncertain_low is None
            else self.uncertain_low
        )
        band_high = (
            _cfg.UNCERTAIN_BAND_HIGH
            if self.uncertain_high is None
            else self.uncertain_high
        )

        if best_score < self.threshold:
            # Check if LLM fallback should be attempted (uncertain band)
            if llm_enabled and band_low <= best_score <= band_high:
                return self._try_llm_fallback(
                    page=page,
                    stored=stored,
                    scored=scored,
                    top_3=top_3,
                    old_locator=old_locator,
                    logical_name=logical_name,
                    test_name=test_name,
                )

            reason = (
                f"Best candidate '{best_cand.locator_str}' scored {best_score:.4f} "
                f"< threshold {self.threshold:.2f}."
            )
            self._record_rejected(
                test_name, logical_name, old_locator, best_cand.locator_str,
                best_score, top_3,
            )
            raise HealingFailedError(
                f"Healing rejected for '{logical_name}': {reason}"
            )

        if len(scored) > 1 and score_gap < self.margin:
            # Ambiguous: try LLM if enabled (let LLM disambiguate or reject)
            if llm_enabled and band_low <= best_score <= band_high:
                return self._try_llm_fallback(
                    page=page,
                    stored=stored,
                    scored=scored,
                    top_3=top_3,
                    old_locator=old_locator,
                    logical_name=logical_name,
                    test_name=test_name,
                )
            reason = (
                f"Ambiguous match for '{logical_name}': best '{best_cand.locator_str}' "
                f"({best_score:.4f}) only beats second-best ({second_score:.4f}) by "
                f"{score_gap:.4f} < margin {self.margin:.2f}."
            )
            self._record_rejected(
                test_name, logical_name, old_locator, best_cand.locator_str,
                best_score, top_3,
            )
            raise HealingFailedError(
                f"Healing rejected for '{logical_name}': {reason}"
            )

        validation = validate_candidate(
            page, best_cand.locator_str, frame_url=best_cand.frame_url,
        )
        if not validation.is_valid:
            self._record_rejected(
                test_name, logical_name, old_locator, best_cand.locator_str,
                best_score, top_3,
            )
            raise HealingFailedError(
                f"Healing rejected for '{logical_name}': "
                f"validation failed ({validation.reason})."
            )

        # Healing succeeded via scoring
        return self._accept_heal(
            page=page,
            best_cand=best_cand,
            best_score=best_score,
            top_3=top_3,
            old_locator=old_locator,
            logical_name=logical_name,
            test_name=test_name,
            method="scoring",
        )

    # ------------------------------------------------------------------
    # LLM fallback
    # ------------------------------------------------------------------
    def _try_llm_fallback(
        self,
        page: Page,
        stored: ElementFingerprint,
        scored: list[tuple[float, CandidateElement]],
        top_3: list[dict[str, Any]],
        old_locator: str,
        logical_name: str,
        test_name: str,
    ) -> HealResult:
        """Attempt to resolve the best candidate using a local LLM (Ollama)."""
        from healtest.llm_fallback import query_llm

        llm_result = query_llm(stored, scored[:3])
        if llm_result is None:
            # LLM unavailable or returned invalid response — reject
            self._record_rejected(
                test_name, logical_name, old_locator,
                scored[0][1].locator_str, scored[0][0], top_3,
            )
            raise HealingFailedError(
                f"Healing rejected for '{logical_name}': "
                "LLM fallback returned no valid choice."
            )

        chosen_idx = llm_result["choice"]
        confidence = llm_result["confidence"]
        llm_reason = llm_result.get("reason", "")

        import healtest.config as _cfg

        min_confidence = (
            _cfg.LLM_MIN_CONFIDENCE
            if self.llm_min_confidence is None
            else self.llm_min_confidence
        )

        if confidence < min_confidence:
            self._record_rejected(
                test_name, logical_name, old_locator,
                scored[0][1].locator_str, scored[0][0], top_3,
            )
            raise HealingFailedError(
                f"Healing rejected for '{logical_name}': LLM confidence "
                f"{confidence:.2f} < {min_confidence:.2f}."
            )

        if chosen_idx < 0 or chosen_idx >= len(scored[:3]):
            self._record_rejected(
                test_name, logical_name, old_locator,
                scored[0][1].locator_str, scored[0][0], top_3,
            )
            if chosen_idx == -1:
                raise HealingFailedError(
                    f"Healing rejected for '{logical_name}': "
                    "LLM determined that no candidate is a match."
                )
            raise HealingFailedError(
                f"Healing rejected for '{logical_name}': LLM chose index "
                f"{chosen_idx} which is out of range."
            )

        _, chosen_cand = scored[chosen_idx]
        validation = validate_candidate(
            page, chosen_cand.locator_str, frame_url=chosen_cand.frame_url,
        )
        if not validation.is_valid:
            self._record_rejected(
                test_name, logical_name, old_locator,
                chosen_cand.locator_str, scored[chosen_idx][0], top_3,
            )
            raise HealingFailedError(
                f"Healing rejected for '{logical_name}': LLM-chosen element "
                f"failed validation ({validation.reason})."
            )

        return self._accept_heal(
            page=page,
            best_cand=chosen_cand,
            best_score=scored[chosen_idx][0],
            top_3=top_3,
            old_locator=old_locator,
            logical_name=logical_name,
            test_name=test_name,
            method="llm",
            llm_reason=llm_reason,
        )

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------
    def _accept_heal(
        self,
        page: Page,
        best_cand: CandidateElement,
        best_score: float,
        top_3: list[dict[str, Any]],
        old_locator: str,
        logical_name: str,
        test_name: str,
        method: str = "scoring",
        llm_reason: str = "",
    ) -> HealResult:
        """Finalise a successful heal: optionally refresh baseline and log the event."""
        import healtest.config as _cfg

        if _cfg.UPDATE_BASELINE:
            save_fingerprint(
                logical_name, best_cand.fingerprint, path=self.fingerprints_path,
            )
        event = HealEvent.create(
            test_name=test_name,
            logical_name=logical_name,
            old_locator=old_locator,
            new_locator=best_cand.locator_str,
            score=best_score,
            top_candidates=top_3,
            result="healed",
            method=method,
            llm_reason=llm_reason,
        )
        append_heal_event(event, path=self.history_path)
        logger.info(
            "Healed '%s': '%s' -> '%s' (score=%.4f, method=%s)",
            logical_name, old_locator, best_cand.locator_str,
            best_score, method,
        )
        return HealResult(
            healed=True,
            new_locator=best_cand.locator_str,
            score=best_score,
            new_fingerprint=best_cand.fingerprint,
            top_candidates=top_3,
            reason="Healed successfully",
            method=method,
            llm_reason=llm_reason,
            frame_url=best_cand.frame_url,
        )

    def _record_rejected(
        self,
        test_name: str,
        logical_name: str,
        old_locator: str,
        best_locator: str,
        best_score: float,
        top_3: list[dict[str, Any]],
    ) -> None:
        event = HealEvent.create(
            test_name=test_name,
            logical_name=logical_name,
            old_locator=old_locator,
            new_locator=best_locator,
            score=best_score,
            top_candidates=top_3,
            result="rejected",
        )
        append_heal_event(event, path=self.history_path)
        logger.warning(
            "Rejected healing for '%s' (old='%s', best='%s', score=%.4f)",
            logical_name, old_locator, best_locator, best_score,
        )
