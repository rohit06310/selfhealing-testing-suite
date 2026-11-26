"""Configuration constants, thresholds, weights, and file paths for HealTest AI."""

import os
from pathlib import Path


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        parsed = float(value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    if not 0.0 <= parsed <= 1.0:
        raise RuntimeError(f"{name} must be between 0.0 and 1.0")
    return parsed


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc
    if parsed < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}")
    return parsed


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in ("1", "true", "yes", "on"):
        return True
    if normalized in ("0", "false", "no", "off"):
        return False
    raise RuntimeError(f"{name} must be a boolean")

# Base paths
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = Path(os.environ.get("HEALTEST_DATA_DIR", str(PROJECT_ROOT / "data"))).resolve()
REPORTS_DIR: Path = Path(os.environ.get("HEALTEST_REPORTS_DIR", str(PROJECT_ROOT / "reports"))).resolve()
DEMO_APP_DIR: Path = PROJECT_ROOT / "demo_app"

FINGERPRINTS_FILE: Path = DATA_DIR / "fingerprints.json"
HEAL_HISTORY_FILE: Path = DATA_DIR / "heal_history.json"
HEAL_REPORT_HTML_FILE: Path = REPORTS_DIR / "heal_report.html"
HEAL_SUMMARY_MD_FILE: Path = REPORTS_DIR / "heal_summary.md"

# Healing decision thresholds
HEAL_THRESHOLD: float = _env_float("HEALTEST_THRESHOLD", 0.75)
HEAL_MARGIN: float = _env_float("HEALTEST_MARGIN", 0.10)

# LLM fallback (uncertain band)
UNCERTAIN_BAND_LOW: float = _env_float("HEALTEST_UNCERTAIN_LOW", 0.55)
UNCERTAIN_BAND_HIGH: float = _env_float("HEALTEST_UNCERTAIN_HIGH", 0.74)
LLM_MIN_CONFIDENCE: float = _env_float("HEALTEST_LLM_MIN_CONFIDENCE", 0.7)
ENABLE_LLM_FALLBACK: bool = _env_bool(
    "ENABLE_LLM_FALLBACK",
    _env_bool("HEALTEST_ENABLE_LLM", True),
)
OLLAMA_BASE_URL: str = os.environ.get("HEALTEST_OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL: str = os.environ.get("HEALTEST_OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_TIMEOUT_S: int = _env_int("HEALTEST_OLLAMA_TIMEOUT", 30)

# Default Playwright locator timeout in milliseconds
DEFAULT_TIMEOUT_MS: int = _env_int("HEALTEST_TIMEOUT_MS", 2000)

# Similarity scoring weights (must be positive; normalized over active features)
SCORING_WEIGHTS: dict[str, float] = {
    "text": 0.18,
    "id": 0.14,
    "role": 0.09,
    "tag": 0.18,
    "label": 0.13,       # name / placeholder / aria-label
    "type": 0.09,
    "classes": 0.05,
    "parent_path": 0.04,
    "spatial": 0.10,
}

# Compatible tag groups for candidate collection
INTERACTIVE_TAGS: tuple[str, ...] = ("button", "a", "input", "select", "textarea")
TEXT_DISPLAY_TAGS: tuple[str, ...] = ("h1", "h2", "h3", "h4", "p", "span", "div", "label")

# Baseline management
UPDATE_BASELINE: bool = _env_bool(
    "UPDATE_BASELINE",
    _env_bool("HEALTEST_UPDATE_BASELINE", False),
)
RESET_HISTORY_ON_RUN: bool = _env_bool("HEALTEST_RESET_HISTORY", False)


def get_app_version() -> str:
    """Return the configured demo app version ('v1', 'v2', or 'v3') from APP_VERSION."""
    version = os.environ.get("APP_VERSION", "v1").strip().lower()
    if version not in ("v1", "v2", "v3"):
        return "v1"
    return version


def get_app_url(version: str | None = None) -> str:
    """Return the file:// URL for the requested demo app version."""
    ver = version or get_app_version()
    index_path = (DEMO_APP_DIR / ver / "index.html").resolve()
    return index_path.as_uri()


def get_base_url() -> str:
    """Return a configured application URL or the default demo URL."""
    return os.environ.get("HEALTEST_BASE_URL", "").strip() or get_app_url()
