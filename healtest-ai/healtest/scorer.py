"""Similarity scoring between stored element fingerprints and DOM candidates."""

from __future__ import annotations

import math
from difflib import SequenceMatcher

from healtest.config import SCORING_WEIGHTS
from healtest.fingerprint import BoundingBox, ElementFingerprint


def _string_similarity(a: str, b: str) -> float:
    """Compute normalized difflib similarity between two strings (case-insensitive)."""
    a_clean = a.strip().lower()
    b_clean = b.strip().lower()
    if not a_clean and not b_clean:
        return 0.0
    if not a_clean or not b_clean:
        return 0.0
    if a_clean == b_clean:
        return 1.0
    return SequenceMatcher(None, a_clean, b_clean).ratio()


def _jaccard_similarity(list_a: list[str], list_b: list[str]) -> float:
    """Compute Jaccard similarity between two token lists."""
    set_a = {c.strip().lower() for c in list_a if c.strip()}
    set_b = {c.strip().lower() for c in list_b if c.strip()}
    if not set_a and not set_b:
        return 0.0
    if not set_a or not set_b:
        return 0.0
    intersection = len(set_a & set_b)
    union = len(set_a | set_b)
    return intersection / union if union > 0 else 0.0


def _label_similarity(stored: ElementFingerprint, candidate: ElementFingerprint) -> float:
    """Compute best similarity across name, placeholder, and aria-label attributes."""
    stored_vals = [v for v in (stored.name, stored.placeholder, stored.aria_label) if v.strip()]
    cand_vals = [v for v in (candidate.name, candidate.placeholder, candidate.aria_label) if v.strip()]
    if not stored_vals and not cand_vals:
        return 0.0
    if not stored_vals or not cand_vals:
        return 0.0

    # Compare matching attribute pairs first, plus cross-attribute fallback
    pair_scores = [
        _string_similarity(stored.name, candidate.name),
        _string_similarity(stored.placeholder, candidate.placeholder),
        _string_similarity(stored.aria_label, candidate.aria_label),
    ]
    cross_scores = [
        _string_similarity(s, c) for s in stored_vals for c in cand_vals
    ]
    return max(pair_scores + cross_scores, default=0.0)


def _spatial_similarity(a: BoundingBox | None, b: BoundingBox | None) -> float:
    """Compute spatial similarity from relative viewport position and size.

    Returns 0.0 when either bounding box is missing (backward-compatible
    with legacy fingerprints that lack bbox data).  Uses Euclidean distance
    of relative (x, y) positions and a size-ratio penalty.
    """
    if a is None or b is None:
        return 0.0

    # Position similarity: Euclidean distance of relative coords, max sqrt(2) ≈ 1.414
    pos_dist = math.sqrt((a.rel_x - b.rel_x) ** 2 + (a.rel_y - b.rel_y) ** 2)
    max_dist = math.sqrt(2.0)
    pos_sim = max(0.0, 1.0 - pos_dist / max_dist)

    # Size similarity: ratio of smaller / larger area (1.0 when identical)
    area_a = max(a.width * a.height, 1.0)
    area_b = max(b.width * b.height, 1.0)
    size_sim = min(area_a, area_b) / max(area_a, area_b)

    # Weighted blend: position matters more than size
    return 0.7 * pos_sim + 0.3 * size_sim


def score_candidate(
    stored: ElementFingerprint,
    candidate: ElementFingerprint,
    weights: dict[str, float] | None = None,
) -> float:
    """Score a candidate fingerprint against a stored fingerprint in [0.0, 1.0].

    Only features that are present in at least one of the two fingerprints
    contribute to the normalization denominator, preventing empty optional
    attributes (such as role or placeholder) from artificially inflating or
    deflating scores.
    """
    active_weights = weights or SCORING_WEIGHTS

    # Spatial is "present" only when both fingerprints carry a bounding box
    has_spatial = stored.bbox is not None and candidate.bbox is not None

    feature_values: dict[str, tuple[float, bool]] = {
        "text": (
            _string_similarity(stored.text, candidate.text),
            bool(stored.text.strip() or candidate.text.strip()),
        ),
        "id": (
            _string_similarity(stored.id, candidate.id),
            bool(stored.id.strip() or candidate.id.strip()),
        ),
        "role": (
            1.0 if stored.role.strip().lower() == candidate.role.strip().lower() else 0.0,
            bool(stored.role.strip() or candidate.role.strip()),
        ),
        "tag": (
            1.0 if stored.tag.strip().lower() == candidate.tag.strip().lower() else 0.0,
            bool(stored.tag.strip() or candidate.tag.strip()),
        ),
        "label": (
            _label_similarity(stored, candidate),
            bool(
                stored.name.strip()
                or stored.placeholder.strip()
                or stored.aria_label.strip()
                or candidate.name.strip()
                or candidate.placeholder.strip()
                or candidate.aria_label.strip()
            ),
        ),
        "type": (
            1.0 if stored.type.strip().lower() == candidate.type.strip().lower() else 0.0,
            bool(stored.type.strip() or candidate.type.strip()),
        ),
        "classes": (
            _jaccard_similarity(stored.classes, candidate.classes),
            bool(stored.classes or candidate.classes),
        ),
        "parent_path": (
            _string_similarity(stored.parent_path, candidate.parent_path),
            bool(stored.parent_path.strip() or candidate.parent_path.strip()),
        ),
        "spatial": (
            _spatial_similarity(stored.bbox, candidate.bbox),
            has_spatial,
        ),
    }

    weighted_sum = 0.0
    total_weight = 0.0
    for feature, (sim, is_present) in feature_values.items():
        if not is_present:
            continue
        w = active_weights.get(feature, 0.0)
        weighted_sum += sim * w
        total_weight += w

    if total_weight <= 0.0:
        return 0.0
    return round(min(max(weighted_sum / total_weight, 0.0), 1.0), 4)
