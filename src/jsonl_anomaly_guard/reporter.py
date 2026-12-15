"""Formatting and streaming output helpers for jsonl-anomaly-guard."""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import TextIO

from jsonl_anomaly_guard.models import EventResult, RunSummary


def write_annotated_jsonl(
    results: Iterable[EventResult],
    stream: TextIO,
    *,
    alerts_only: bool = True,
) -> int:
    """Write annotated EventResult records to a JSONL text stream.

    Returns the number of records written.
    """
    written = 0
    for result in results:
        if alerts_only and not result.is_anomalous:
            continue
        stream.write(json.dumps(result.to_annotated_dict(), separators=(",", ":")) + "\n")
        written += 1
    return written


def format_summary_json(summary: RunSummary, *, indent: int = 2) -> str:
    """Format a RunSummary as indented JSON."""
    return json.dumps(summary.to_dict(), indent=indent) + "\n"


def format_summary_text(summary: RunSummary) -> str:
    """Format a RunSummary as a readable plain-text terminal report."""
    lines: list[str] = [
        "jsonl-anomaly-guard Summary",
        "===========================",
        f"Lines processed  : {summary.total_lines}",
        f"Parsed events    : {summary.parsed_events}",
        f"Malformed lines  : {summary.malformed_lines}",
        f"Anomalous events : {summary.anomalous_events}",
        f"Total anomalies  : {summary.total_anomalies}",
    ]

    if summary.counts_by_kind:
        lines.append("")
        lines.append("Anomalies by Kind:")
        width = max(len(k) for k in summary.counts_by_kind)
        for kind, count in sorted(summary.counts_by_kind.items()):
            lines.append(f"  {kind:<{width}}  {count}")

    if summary.counts_by_severity:
        lines.append("")
        lines.append("Anomalies by Severity:")
        order = ("critical", "high", "medium", "low")
        for sev in order:
            if sev in summary.counts_by_severity:
                lines.append(f"  {sev:<8}  {summary.counts_by_severity[sev]}")

    if summary.top_entities_by_anomalies:
        lines.append("")
        lines.append("Top Entities by Anomalies:")
        width = max(len(str(item["entity"])) for item in summary.top_entities_by_anomalies)
        for item in summary.top_entities_by_anomalies:
            lines.append(f"  {str(item['entity']):<{width}}  {item['anomaly_count']}")

    if summary.numeric_field_stats:
        lines.append("")
        lines.append("Numeric Field Statistics:")
        for field_name, stats in sorted(summary.numeric_field_stats.items()):
            if stats.get("count", 0) == 0:
                continue
            row = (
                f"  {field_name}: n={stats['count']} "
                f"mean={stats['mean']} sd={stats['stddev']} "
                f"min={stats['min']} max={stats['max']}"
            )
            if "median" in stats:
                row += f" q1={stats['q1']} med={stats['median']} q3={stats['q3']}"
            lines.append(row)

    return "\n".join(lines) + "\n"
