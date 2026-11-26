"""Collect candidate DOM elements with compatible tags for self-healing."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from playwright.sync_api import Frame, Page

from healtest.config import INTERACTIVE_TAGS, TEXT_DISPLAY_TAGS
from healtest.fingerprint import ElementFingerprint

logger = logging.getLogger(__name__)


@dataclass
class CandidateElement:
    """A DOM element candidate with its fingerprint and a unique CSS/Playwright locator."""

    fingerprint: ElementFingerprint
    locator_str: str
    index: int
    frame_url: str = ""  # empty = main frame


_COLLECT_CANDIDATES_JS = """
(allowedTags) => {
    const tagSet = new Set(allowedTags.map(t => t.toLowerCase()));
    const roleSet = new Set([
        "button", "link", "textbox", "searchbox", "checkbox", "radio",
        "combobox", "option", "menuitem", "tab", "switch", "slider",
        "spinbutton", "listbox"
    ]);
    const allElements = Array.from(document.querySelectorAll("*"));
    const results = [];

    function isVisible(el) {
        const style = window.getComputedStyle(el);
        if (!style || style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
            return false;
        }
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    }

    function buildUniqueSelector(el) {
        if (el.id) {
            const idSel = "#" + CSS.escape(el.id);
            if (document.querySelectorAll(idSel).length === 1) {
                return idSel;
            }
        }
        const tag = el.tagName.toLowerCase();
        const nameAttr = el.getAttribute("name");
        if (nameAttr) {
            const nameSel = `${tag}[name="${CSS.escape(nameAttr)}"]`;
            if (document.querySelectorAll(nameSel).length === 1) {
                return nameSel;
            }
        }
        const ariaAttr = el.getAttribute("aria-label");
        if (ariaAttr) {
            const ariaSel = `${tag}[aria-label="${CSS.escape(ariaAttr)}"]`;
            if (document.querySelectorAll(ariaSel).length === 1) {
                return ariaSel;
            }
        }
        const placeholderAttr = el.getAttribute("placeholder");
        if (placeholderAttr) {
            const phSel = `${tag}[placeholder="${CSS.escape(placeholderAttr)}"]`;
            if (document.querySelectorAll(phSel).length === 1) {
                return phSel;
            }
        }
        // Build a path with nth-of-type fallback for guaranteed uniqueness
        const parts = [];
        let curr = el;
        while (curr && curr.tagName && curr.tagName.toLowerCase() !== "html") {
            let part = curr.tagName.toLowerCase();
            if (curr.id) {
                part = "#" + CSS.escape(curr.id);
                parts.unshift(part);
                const candidate = parts.join(" > ");
                if (document.querySelectorAll(candidate).length === 1) {
                    return candidate;
                }
                break;
            }
            const parent = curr.parentElement;
            if (parent) {
                const siblings = Array.from(parent.children).filter(
                    c => c.tagName === curr.tagName
                );
                if (siblings.length > 1) {
                    const idx = siblings.indexOf(curr) + 1;
                    part += `:nth-of-type(${idx})`;
                }
            }
            parts.unshift(part);
            const candidate = parts.join(" > ");
            if (document.querySelectorAll(candidate).length === 1) {
                return candidate;
            }
            curr = parent;
        }
        return parts.join(" > ");
    }

    for (let i = 0; i < allElements.length; i++) {
        const el = allElements[i];
        const tag = el.tagName ? el.tagName.toLowerCase() : "";
        const role = (el.getAttribute("role") || "").trim().toLowerCase();
        if (!tagSet.has(tag) && !roleSet.has(role) && !el.isContentEditable) continue;
        if (!isVisible(el)) continue;

        const parentTags = [];
        let current = el.parentElement;
        while (current && current.tagName) {
            parentTags.unshift(current.tagName.toLowerCase());
            current = current.parentElement;
        }
        const text = (el.innerText || el.textContent || "").trim();
        const classes = el.className && typeof el.className === "string"
            ? el.className.trim().split(/\\s+/).filter(Boolean)
            : [];

        const rect = el.getBoundingClientRect();
        const vw = window.innerWidth || 1;
        const vh = window.innerHeight || 1;
        results.push({
            index: results.length,
            locator_str: buildUniqueSelector(el),
            fingerprint: {
                tag: tag,
                id: el.id || "",
                classes: classes,
                text: text.slice(0, 200),
                role: role,
                name: el.getAttribute("name") || "",
                placeholder: el.getAttribute("placeholder") || "",
                aria_label: el.getAttribute("aria-label") || "",
                type: el.getAttribute("type") || "",
                parent_path: parentTags.join(" > "),
                bbox: {
                    x: rect.x,
                    y: rect.y,
                    width: rect.width,
                    height: rect.height,
                    rel_x: rect.x / vw,
                    rel_y: rect.y / vh
                }
            }
        });
    }
    return results;
}
"""


def get_compatible_tags(stored_tag: str) -> list[str]:
    """Return a list of DOM tag names compatible with the stored element's tag."""
    normalized = stored_tag.strip().lower()
    if normalized in INTERACTIVE_TAGS:
        return list(INTERACTIVE_TAGS)
    if normalized in TEXT_DISPLAY_TAGS:
        return list(TEXT_DISPLAY_TAGS)
    if normalized:
        return [normalized, *INTERACTIVE_TAGS]
    return list(INTERACTIVE_TAGS)


def collect_candidates(
    page: Page, stored_fingerprint: ElementFingerprint
) -> list[CandidateElement]:
    """Collect visible candidate elements of compatible tags from main frame and all child iframes."""
    allowed_tags = get_compatible_tags(stored_fingerprint.tag)
    candidates: list[CandidateElement] = []

    def _collect_from_frame(frame: Frame, frame_url: str) -> None:
        """Evaluate the JS collector inside a single frame."""
        try:
            raw: list[dict[str, Any]] = frame.evaluate(
                _COLLECT_CANDIDATES_JS, allowed_tags
            )
        except Exception:
            logger.debug("Skipping frame '%s' (could not evaluate JS)", frame_url)
            return
        for item in raw:
            fp = ElementFingerprint.from_dict(item["fingerprint"])
            fp.frame_url = frame_url
            candidates.append(
                CandidateElement(
                    fingerprint=fp,
                    locator_str=str(item["locator_str"]),
                    index=int(item["index"]),
                    frame_url=frame_url,
                )
            )

    # Main frame
    _collect_from_frame(page.main_frame, "")

    # Child iframes (recursive)
    for child_frame in page.frames:
        if child_frame == page.main_frame:
            continue
        frame_url = child_frame.url or child_frame.name or ""
        _collect_from_frame(child_frame, frame_url)

    logger.debug(
        "Collected %d candidate elements for tag '%s' (allowed: %s, frames: %d)",
        len(candidates),
        stored_fingerprint.tag,
        allowed_tags,
        len(page.frames),
    )
    return candidates
