"""Timestamp parsing helpers for JSONL event streams."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

# Values >= 1e11 in absolute magnitude are treated as Unix milliseconds (post-1973).
_MILLIS_THRESHOLD = 1e11
# Values >= 1e14 are treated as Unix microseconds.
_MICROS_THRESHOLD = 1e14


def parse_timestamp(value: Any) -> float | None:
    """Parse an ISO-8601 string or Unix epoch number into UTC epoch seconds.

    Returns None when the value cannot be interpreted as a finite timestamp.
    Booleans are explicitly rejected because bool is a subclass of int in Python.
    """
    if value is None or isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        numeric = float(value)
        if not math.isfinite(numeric):
            return None
        abs_val = abs(numeric)
        if abs_val >= _MICROS_THRESHOLD:
            return numeric / 1_000_000.0
        if abs_val >= _MILLIS_THRESHOLD:
            return numeric / 1_000.0
        return numeric

    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        # Support numeric strings representing Unix timestamps.
        try:
            numeric = float(raw)
        except ValueError:
            numeric = math.nan
        if math.isfinite(numeric):
            return parse_timestamp(numeric)

        # Support ISO-8601 timestamps including trailing 'Z' on Python 3.10+.
        iso_candidate = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
        try:
            dt = datetime.fromisoformat(iso_candidate)
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()

    return None
