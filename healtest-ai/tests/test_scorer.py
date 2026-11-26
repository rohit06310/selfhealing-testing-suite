"""Unit tests for healtest.scorer."""

from __future__ import annotations

from healtest.fingerprint import BoundingBox, ElementFingerprint
from healtest.scorer import score_candidate


def test_identical_fingerprints_score_one() -> None:
    """Identical fingerprints should produce a perfect 1.0 similarity score."""
    fp = ElementFingerprint(
        tag="button",
        id="login-btn",
        classes=["btn", "btn-primary"],
        text="Login",
        role="button",
        name="login",
        type="submit",
        parent_path="body > main > section > form",
    )
    assert score_candidate(fp, fp) == 1.0


def test_completely_different_elements_score_low() -> None:
    """Unrelated element types with different attributes should score well below threshold."""
    button_fp = ElementFingerprint(
        tag="button",
        id="login-btn",
        classes=["btn", "btn-primary"],
        text="Login",
        role="button",
        name="login",
        type="submit",
        parent_path="body > main > form",
    )
    input_fp = ElementFingerprint(
        tag="input",
        id="username-input",
        classes=["form-input"],
        text="",
        role="",
        name="username",
        placeholder="Enter username",
        type="text",
        parent_path="body > main > form > div",
    )
    score = score_candidate(button_fp, input_fp)
    assert score < 0.40


def test_slightly_changed_v2_element_scores_above_threshold() -> None:
    """A refactored element with changed id/classes/text and extra wrapper divs still scores >= 0.75."""
    v1_btn = ElementFingerprint(
        tag="button",
        id="login-btn",
        classes=["btn", "btn-primary"],
        text="Login",
        role="button",
        name="login",
        type="submit",
        parent_path="body > main > section > form",
    )
    v2_btn = ElementFingerprint(
        tag="button",
        id="signin-btn",
        classes=["action-btn", "primary-action"],
        text="Sign In",
        role="button",
        name="login",
        type="submit",
        parent_path="body > div > main > div > section > form > div",
    )
    score = score_candidate(v1_btn, v2_btn)
    assert score >= 0.75


def test_empty_fingerprints_return_zero() -> None:
    """Two empty fingerprints should return 0.0 without raising ZeroDivisionError."""
    empty = ElementFingerprint()
    assert score_candidate(empty, empty) == 0.0


def test_custom_weights_are_respected() -> None:
    """Custom weights should override default SCORING_WEIGHTS."""
    a = ElementFingerprint(tag="button", text="Submit")
    b = ElementFingerprint(tag="button", text="Cancel")

    tag_heavy = score_candidate(a, b, weights={"tag": 0.9, "text": 0.1})
    text_heavy = score_candidate(a, b, weights={"tag": 0.1, "text": 0.9})
    assert tag_heavy > text_heavy


def test_spatial_similarity_prefers_closer_and_similar_size() -> None:
    """Closer bounding box and similar dimensions should yield a higher score."""
    stored = ElementFingerprint(
        tag="button",
        text="Submit",
        bbox=BoundingBox(x=100, y=200, width=120, height=40, rel_x=0.1, rel_y=0.25),
    )
    near_match = ElementFingerprint(
        tag="button",
        text="Submit",
        bbox=BoundingBox(x=110, y=208, width=122, height=40, rel_x=0.11, rel_y=0.26),
    )
    far_resized = ElementFingerprint(
        tag="button",
        text="Submit",
        bbox=BoundingBox(x=900, y=700, width=400, height=120, rel_x=0.85, rel_y=0.90),
    )
    assert score_candidate(stored, near_match) > score_candidate(stored, far_resized)


def test_legacy_fingerprint_without_bbox_remains_neutral() -> None:
    """Fingerprints without bbox should omit spatial from normalization cleanly."""
    legacy = ElementFingerprint(tag="button", id="login-btn", text="Login")
    with_bbox = ElementFingerprint(
        tag="button",
        id="login-btn",
        text="Login",
        bbox=BoundingBox(x=50, y=50, width=100, height=36, rel_x=0.05, rel_y=0.07),
    )
    assert score_candidate(legacy, with_bbox) == 1.0
