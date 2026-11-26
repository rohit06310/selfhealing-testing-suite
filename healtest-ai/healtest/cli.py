"""Command-line utilities for HealTest AI."""

from __future__ import annotations

import argparse
from pathlib import Path

from healtest.config import (
    HEAL_HISTORY_FILE,
    HEAL_REPORT_HTML_FILE,
    HEAL_SUMMARY_MD_FILE,
)
from healtest.reporter import generate_html_report, generate_markdown_summary


def main() -> None:
    parser = argparse.ArgumentParser(prog="healtest-report")
    parser.add_argument(
        "--history",
        type=Path,
        default=HEAL_HISTORY_FILE,
        help="Path to the heal history JSON file",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=HEAL_REPORT_HTML_FILE,
        help="Path for the generated HTML report",
    )
    parser.add_argument(
        "--markdown",
        type=Path,
        default=HEAL_SUMMARY_MD_FILE,
        help="Path for the generated Markdown summary",
    )
    args = parser.parse_args()
    summary = generate_html_report(args.history, args.output)
    generate_markdown_summary(args.history, args.markdown)
    print(
        f"{summary.total_events} events, "
        f"{summary.healed_count} healed "
        f"(scoring={summary.heals_by_scoring}, llm={summary.heals_by_llm}), "
        f"{summary.rejected_count} rejected"
    )
