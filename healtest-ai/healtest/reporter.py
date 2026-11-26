"""Generate HTML, Markdown, and JSON healing reports and terminal summaries."""

from __future__ import annotations

import html
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from healtest.config import (
    HEAL_HISTORY_FILE,
    HEAL_REPORT_HTML_FILE,
    HEAL_SUMMARY_MD_FILE,
)
from healtest.history import load_history

logger = logging.getLogger(__name__)


@dataclass
class HealSummary:
    """Aggregated statistics across healing events."""

    total_events: int
    healed_count: int
    heals_by_scoring: int
    heals_by_llm: int
    rejected_count: int
    average_score: float


def compute_summary(events: list[dict[str, Any]]) -> HealSummary:
    """Compute heal counts (including scoring vs LLM breakdown) and average score."""
    total = len(events)
    healed_events = [e for e in events if e.get("result") == "healed"]
    healed = len(healed_events)
    heals_by_llm = sum(1 for e in healed_events if e.get("method") == "llm")
    heals_by_scoring = healed - heals_by_llm
    rejected = sum(1 for e in events if e.get("result") == "rejected")
    scores = [float(e.get("score", 0.0)) for e in events if e.get("score") is not None]
    avg_score = round(sum(scores) / len(scores), 4) if scores else 0.0
    return HealSummary(
        total_events=total,
        healed_count=healed,
        heals_by_scoring=heals_by_scoring,
        heals_by_llm=heals_by_llm,
        rejected_count=rejected,
        average_score=avg_score,
    )


def generate_markdown_summary(
    history_path: Path = HEAL_HISTORY_FILE,
    summary_path: Path = HEAL_SUMMARY_MD_FILE,
) -> HealSummary:
    """Write reports/heal_summary.md with a markdown table of all heals."""
    events = load_history(history_path)
    summary = compute_summary(events)
    summary_path.parent.mkdir(parents=True, exist_ok=True)

    healed_events = [e for e in events if e.get("result") == "healed"]

    lines: list[str] = [
        "# HealTest AI — Healing Summary",
        "",
        f"- **Total events:** {summary.total_events}",
        f"- **Healed by scoring:** {summary.heals_by_scoring}",
        f"- **Healed by LLM:** {summary.heals_by_llm}",
        f"- **Rejected heals:** {summary.rejected_count}",
        f"- **Average score:** {summary.average_score:.4f}",
        "",
    ]

    if healed_events:
        lines.extend([
            "> **Note:** Please update these selectors in code.",
            "",
            "| Test | Logical Name | Old Locator | New Locator | Score | Method |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        for event in healed_events:
            test_name = str(event.get("test_name", "")).replace("|", "\\|")
            logical_name = str(event.get("logical_name", "")).replace("|", "\\|")
            old_loc = str(event.get("old_locator", "")).replace("|", "\\|")
            new_loc = str(event.get("new_locator", "")).replace("|", "\\|")
            score = float(event.get("score", 0.0))
            method = str(event.get("method", "scoring"))
            lines.append(
                f"| {test_name} | {logical_name} | `{old_loc}` | `{new_loc}` | {score:.4f} | {method} |"
            )
    else:
        lines.append("No healed selectors recorded in this run.")

    lines.append("")
    summary_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info("Generated Markdown heal summary at %s", summary_path)
    return summary


def generate_html_report(
    history_path: Path = HEAL_HISTORY_FILE,
    report_path: Path = HEAL_REPORT_HTML_FILE,
) -> HealSummary:
    """Write a standalone HTML table report from heal_history.json and return HealSummary."""
    events = load_history(history_path)
    summary = compute_summary(events)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    rows_html: list[str] = []
    for event in events:
        result = str(event.get("result", ""))
        method = str(event.get("method", "scoring"))
        llm_reason = str(event.get("llm_reason", ""))
        badge_cls = "badge-healed" if result == "healed" else "badge-rejected"
        method_cls = "badge-llm" if method == "llm" else "badge-scoring"
        top_cands = event.get("top_candidates", [])
        top_str = "; ".join(
            f"{c.get('locator', '')} ({float(c.get('score', 0.0)):.2f})"
            for c in top_cands
        )
        rows_html.append(
            "<tr>"
            f"<td>{html.escape(str(event.get('timestamp', '')))}</td>"
            f"<td>{html.escape(str(event.get('test_name', '')))}</td>"
            f"<td>{html.escape(str(event.get('logical_name', '')))}</td>"
            f"<td><code>{html.escape(str(event.get('old_locator', '')))}</code></td>"
            f"<td><code>{html.escape(str(event.get('new_locator', '')))}</code></td>"
            f"<td>{float(event.get('score', 0.0)):.4f}</td>"
            f"<td><span class='badge {method_cls}'>{html.escape(method)}</span></td>"
            f"<td>{html.escape(llm_reason) if llm_reason else '&mdash;'}</td>"
            f"<td>{html.escape(top_str)}</td>"
            f"<td><span class='badge {badge_cls}'>{html.escape(result)}</span></td>"
            "</tr>"
        )

    table_body = "\n".join(rows_html) if rows_html else (
        "<tr><td colspan='10' style='text-align:center;color:#64748b;'>"
        "No healing events recorded.</td></tr>"
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>HealTest AI - Healing Report</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 2rem; background: #f8fafc; color: #0f172a; }}
    h1 {{ margin-bottom: 0.25rem; }}
    .subtitle {{ color: #475569; margin-bottom: 1.5rem; }}
    .summary {{ display: flex; gap: 1rem; margin-bottom: 1.5rem; flex-wrap: wrap; }}
    .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 1rem 1.25rem; min-width: 145px; }}
    .card-label {{ font-size: 0.8rem; color: #64748b; text-transform: uppercase; }}
    .card-value {{ font-size: 1.5rem; font-weight: 700; margin-top: 0.25rem; }}
    .comparison {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 1rem 1.25rem; margin-bottom: 1.5rem; }}
    .comparison h2 {{ margin: 0 0 0.75rem 0; font-size: 1rem; color: #334155; }}
    .comparison ul {{ margin: 0; padding-left: 1.25rem; color: #334155; font-size: 0.92rem; }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; }}
    th, td {{ padding: 0.75rem 0.9rem; border-bottom: 1px solid #e2e8f0; text-align: left; font-size: 0.88rem; vertical-align: top; }}
    th {{ background: #f1f5f9; font-weight: 600; color: #334155; }}
    code {{ background: #f1f5f9; padding: 0.15rem 0.35rem; border-radius: 4px; font-size: 0.83rem; }}
    .badge {{ padding: 0.2rem 0.55rem; border-radius: 9999px; font-size: 0.76rem; font-weight: 600; text-transform: uppercase; display: inline-block; }}
    .badge-healed {{ background: #dcfce7; color: #166534; }}
    .badge-rejected {{ background: #fee2e2; color: #991b1b; }}
    .badge-scoring {{ background: #dbeafe; color: #1e40af; }}
    .badge-llm {{ background: #f3e8ff; color: #6b21a8; }}
  </style>
</head>
<body>
  <h1>HealTest AI &mdash; Self-Healing Report</h1>
  <p class="subtitle">Local DOM healing audit log (v2: spatial, iframe, and Ollama LLM fallback)</p>
  <div class="summary">
    <div class="card"><div class="card-label">Total Events</div><div class="card-value">{summary.total_events}</div></div>
    <div class="card"><div class="card-label">Total Heals</div><div class="card-value">{summary.healed_count}</div></div>
    <div class="card"><div class="card-label">Heals by Scoring</div><div class="card-value">{summary.heals_by_scoring}</div></div>
    <div class="card"><div class="card-label">Heals by LLM</div><div class="card-value">{summary.heals_by_llm}</div></div>
    <div class="card"><div class="card-label">Rejected Heals</div><div class="card-value">{summary.rejected_count}</div></div>
    <div class="card"><div class="card-label">Average Score</div><div class="card-value">{summary.average_score:.4f}</div></div>
  </div>
  <div class="comparison">
    <h2>Method Comparison Summary</h2>
    <ul>
      <li><strong>Healed by scoring (&ge; threshold):</strong> {summary.heals_by_scoring}</li>
      <li><strong>Healed by local LLM (uncertain band):</strong> {summary.heals_by_llm}</li>
      <li><strong>Rejected (real bugs / ambiguous / low confidence):</strong> {summary.rejected_count}</li>
    </ul>
  </div>
  <table>
    <thead>
      <tr>
        <th>Timestamp</th>
        <th>Test Name</th>
        <th>Logical Name</th>
        <th>Old Locator</th>
        <th>New Locator</th>
        <th>Score</th>
        <th>Method</th>
        <th>LLM Reason</th>
        <th>Top 3 Candidates</th>
        <th>Result</th>
      </tr>
    </thead>
    <tbody>
      {table_body}
    </tbody>
  </table>
</body>
</html>
"""
    report_path.write_text(html_doc, encoding="utf-8")
    logger.info("Generated HTML heal report at %s", report_path)
    return summary
